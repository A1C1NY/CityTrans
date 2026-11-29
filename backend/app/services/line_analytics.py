"""Read-only line quality, service coverage, and supply attribute analytics."""

from collections import defaultdict
from datetime import time
from decimal import Decimal
from itertools import pairwise
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.service_hours import is_operating_at_hour, is_overnight
from app.geo.distance import haversine_meters, polyline_length_km
from app.models.transit import BusLine, BusLinePathPoint, BusLineStop, BusStop
from app.schemas.analytics import (
    BucketCountItem,
    LineAttributesResponse,
    LineQualityItem,
    LineQualityResponse,
    LineQualitySortBy,
    ServiceCoverageHourItem,
    ServiceCoverageResponse,
    SortOrder,
)

HIGH_DETOUR_THRESHOLD = 1.4
MIN_STRAIGHT_DISTANCE_KM = 0.5
NIGHT_HOURS = frozenset({22, 23, 0, 1, 2, 3, 4})

RATIO_BUCKET_LABELS = ("< 1.2", "1.2 - 1.4", "1.4 - 1.8", "> 1.8")
SPACING_BUCKET_LABELS = ("< 400m", "400 - 600m", "600 - 1000m", "1000 - 2000m", "> 2000m")
FARE_MODE_LABELS = ("单一票价 ≤2元", "单一票价 >2元", "分段计价", "未标注/免费(0元)")
DISTANCE_BUCKET_LABELS = ("< 5km", "5 - 10km", "10 - 15km", "15 - 25km", "> 25km", "缺失")
LOOP_FLAG_LABELS = ("常规线路", "环线", "未标注")


def _clean_filter(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _share(count: int, total: int) -> float:
    return round(count / total, 4) if total > 0 else 0.0


def _bucket_items(
    counts: dict[str, int],
    ordered_labels: tuple[str, ...],
    total: int,
) -> list[BucketCountItem]:
    return [
        BucketCountItem(label=label, count=counts.get(label, 0), share=_share(counts.get(label, 0), total))
        for label in ordered_labels
    ]


def _ratio_bucket(ratio: float) -> str:
    if ratio < 1.2:
        return "< 1.2"
    if ratio <= 1.4:
        return "1.2 - 1.4"
    if ratio <= 1.8:
        return "1.4 - 1.8"
    return "> 1.8"


def _spacing_bucket(spacing_m: float) -> str:
    if spacing_m < 400:
        return "< 400m"
    if spacing_m < 600:
        return "400 - 600m"
    if spacing_m < 1000:
        return "600 - 1000m"
    if spacing_m <= 2000:
        return "1000 - 2000m"
    return "> 2000m"


def _classify_fare_mode(basic_price: Decimal | None, total_price: Decimal | None) -> str:
    if basic_price is None and total_price is None:
        return "未标注/免费(0元)"
    if (basic_price is None or basic_price == 0) and (total_price is None or total_price == 0):
        return "未标注/免费(0元)"
    if basic_price is not None and total_price is not None and total_price > basic_price:
        return "分段计价"
    effective = basic_price if basic_price is not None and basic_price > 0 else total_price
    if effective is None or effective <= 0:
        return "未标注/免费(0元)"
    return "单一票价 ≤2元" if effective <= 2 else "单一票价 >2元"


def _classify_distance_bucket(distance_km: Decimal | None) -> str:
    if distance_km is None or distance_km <= 0:
        return "缺失"
    val = float(distance_km)
    if val < 5:
        return "< 5km"
    if val < 10:
        return "5 - 10km"
    if val < 15:
        return "10 - 15km"
    if val <= 25:
        return "15 - 25km"
    return "> 25km"


class LineAnalyticsService:
    def __init__(self, session: Session) -> None:
        self.session = session

    @staticmethod
    def _line_conditions(amap_type: str | None, city_code: str | None) -> list:
        conditions = [BusLine.is_active.is_(True)]
        if amap_type is not None:
            conditions.append(BusLine.amap_type == amap_type)
        if city_code is not None:
            conditions.append(BusLine.city_code == city_code)
        return conditions

    def line_quality(
        self,
        amap_type: str | None = None,
        city_code: str | None = None,
        sort_by: LineQualitySortBy = "non_linear_ratio",
        order: SortOrder = "desc",
        limit: int = 30,
    ) -> LineQualityResponse:
        clean_type = _clean_filter(amap_type)
        clean_city = _clean_filter(city_code)
        conditions = self._line_conditions(clean_type, clean_city)

        line_rows = list(
            self.session.execute(
                select(
                    BusLine.id,
                    BusLine.line_name,
                    BusLine.amap_name,
                    BusLine.amap_type,
                    BusLine.start_stop_name,
                    BusLine.end_stop_name,
                    BusLine.loop_flag,
                    BusLine.distance_km,
                )
                .where(*conditions)
                .order_by(BusLine.id)
            )
        )
        if not line_rows:
            return LineQualityResponse(
                amap_type=clean_type,
                city_code=clean_city,
                total_lines=0,
                valid_ratio_lines=0,
                excluded_loop_lines=0,
                excluded_short_or_incomplete_lines=0,
                avg_non_linear_ratio=None,
                high_detour_line_count=0,
                high_detour_share=0.0,
                valid_spacing_lines=0,
                avg_stop_spacing_m=None,
                ratio_buckets=_bucket_items({}, RATIO_BUCKET_LABELS, 0),
                spacing_buckets=_bucket_items({}, SPACING_BUCKET_LABELS, 0),
                items=[],
            )

        line_ids = [int(row[0]) for row in line_rows]
        stop_rows = self.session.execute(
            select(
                BusLineStop.line_id,
                BusLineStop.sequence_no,
                BusStop.longitude,
                BusStop.latitude,
            )
            .join(BusStop, BusStop.id == BusLineStop.stop_id)
            .where(BusLineStop.line_id.in_(line_ids), BusStop.is_active.is_(True))
            .order_by(BusLineStop.line_id, BusLineStop.sequence_no)
        )
        stops_by_line: dict[int, list[tuple[float, float]]] = defaultdict(list)
        for line_id, _seq, lon, lat in stop_rows:
            stops_by_line[int(line_id)].append((float(lon), float(lat)))

        fallback_ids = [
            int(row[0])
            for row in line_rows
            if row[7] is None or float(row[7]) <= 0
        ]
        paths_by_line: dict[int, list[tuple[float, float]]] = defaultdict(list)
        if fallback_ids:
            path_rows = self.session.execute(
                select(
                    BusLinePathPoint.line_id,
                    BusLinePathPoint.sequence_no,
                    BusLinePathPoint.longitude,
                    BusLinePathPoint.latitude,
                )
                .where(BusLinePathPoint.line_id.in_(fallback_ids))
                .order_by(BusLinePathPoint.line_id, BusLinePathPoint.sequence_no)
            )
            for line_id, _seq, lon, lat in path_rows:
                paths_by_line[int(line_id)].append((float(lon), float(lat)))

        items: list[LineQualityItem] = []
        valid_ratios: list[float] = []
        valid_spacings: list[float] = []
        ratio_counts: dict[str, int] = defaultdict(int)
        spacing_counts: dict[str, int] = defaultdict(int)
        excluded_loop = 0
        excluded_short_or_incomplete = 0

        for (
            line_id_raw,
            line_name,
            amap_name,
            line_type,
            start_stop_name,
            end_stop_name,
            loop_flag,
            raw_distance_km,
        ) in line_rows:
            lid = int(line_id_raw)
            if raw_distance_km is not None and float(raw_distance_km) > 0:
                distance_km = round(float(raw_distance_km), 3)
                distance_source: Literal["amap", "polyline"] = "amap"
            else:
                distance_km = round(polyline_length_km(paths_by_line.get(lid, [])), 3)
                distance_source = "polyline"

            stops = stops_by_line.get(lid, [])
            stop_count = len(stops)
            straight_km: float | None = None
            avg_spacing: float | None = None
            min_spacing: float | None = None
            max_spacing: float | None = None
            non_linear_ratio: float | None = None

            if stop_count >= 2:
                adj_distances = [
                    haversine_meters(a[0], a[1], b[0], b[1]) for a, b in pairwise(stops)
                ]
                min_spacing = round(min(adj_distances), 1)
                max_spacing = round(max(adj_distances), 1)
                if distance_km > 0:
                    avg_spacing = round(distance_km * 1000.0 / (stop_count - 1), 1)
                else:
                    avg_spacing = round(sum(adj_distances) / len(adj_distances), 1)
                valid_spacings.append(avg_spacing)
                spacing_counts[_spacing_bucket(avg_spacing)] += 1

                straight_m = haversine_meters(
                    stops[0][0], stops[0][1], stops[-1][0], stops[-1][1]
                )
                straight_km = round(straight_m / 1000.0, 3)

            if loop_flag is True:
                excluded_loop += 1
            elif (
                stop_count < 2
                or distance_km <= 0
                or straight_km is None
                or straight_km < MIN_STRAIGHT_DISTANCE_KM
            ):
                excluded_short_or_incomplete += 1
            else:
                non_linear_ratio = round(distance_km / straight_km, 3)
                valid_ratios.append(non_linear_ratio)
                ratio_counts[_ratio_bucket(non_linear_ratio)] += 1

            items.append(
                LineQualityItem(
                    line_id=lid,
                    line_name=str(line_name),
                    amap_name=str(amap_name),
                    amap_type=line_type,
                    start_stop_name=start_stop_name,
                    end_stop_name=end_stop_name,
                    loop_flag=loop_flag,
                    distance_km=distance_km,
                    distance_source=distance_source,
                    straight_distance_km=straight_km,
                    non_linear_ratio=non_linear_ratio,
                    stop_count=stop_count,
                    avg_stop_spacing_m=avg_spacing,
                    min_stop_spacing_m=min_spacing,
                    max_stop_spacing_m=max_spacing,
                )
            )

        reverse = order == "desc"

        def sort_key(item: LineQualityItem) -> tuple[int, float, int]:
            val = getattr(item, sort_by)
            if val is None:
                return (1, 0.0, item.line_id)
            numeric = float(val)
            return (0, -numeric if reverse else numeric, item.line_id)

        items.sort(key=sort_key)

        valid_ratio_n = len(valid_ratios)
        high_detour_n = sum(1 for r in valid_ratios if r > HIGH_DETOUR_THRESHOLD)
        valid_spacing_n = len(valid_spacings)

        return LineQualityResponse(
            amap_type=clean_type,
            city_code=clean_city,
            total_lines=len(line_rows),
            valid_ratio_lines=valid_ratio_n,
            excluded_loop_lines=excluded_loop,
            excluded_short_or_incomplete_lines=excluded_short_or_incomplete,
            avg_non_linear_ratio=round(sum(valid_ratios) / valid_ratio_n, 3) if valid_ratio_n else None,
            high_detour_line_count=high_detour_n,
            high_detour_share=_share(high_detour_n, valid_ratio_n),
            valid_spacing_lines=valid_spacing_n,
            avg_stop_spacing_m=round(sum(valid_spacings) / valid_spacing_n, 1) if valid_spacing_n else None,
            ratio_buckets=_bucket_items(ratio_counts, RATIO_BUCKET_LABELS, valid_ratio_n),
            spacing_buckets=_bucket_items(spacing_counts, SPACING_BUCKET_LABELS, valid_spacing_n),
            items=items[:limit],
        )

    def service_coverage(
        self,
        amap_type: str | None = None,
        city_code: str | None = None,
    ) -> ServiceCoverageResponse:
        clean_type = _clean_filter(amap_type)
        clean_city = _clean_filter(city_code)
        conditions = self._line_conditions(clean_type, clean_city)

        rows = list(
            self.session.execute(
                select(
                    BusLine.id,
                    BusLine.first_departure_time,
                    BusLine.last_departure_time,
                ).where(*conditions)
            )
        )
        valid_lines: list[tuple[int, time, time]] = []
        for line_id_raw, first_t, last_t in rows:
            if first_t is not None and last_t is not None:
                valid_lines.append((int(line_id_raw), first_t, last_t))

        total_lines = len(rows)
        valid_n = len(valid_lines)
        missing_n = total_lines - valid_n
        overnight_n = sum(1 for _lid, first_t, last_t in valid_lines if is_overnight(first_t, last_t))

        stops_by_line: dict[int, set[int]] = defaultdict(set)
        if valid_lines:
            valid_ids = [lid for lid, _f, _l in valid_lines]
            stop_pairs = self.session.execute(
                select(BusLineStop.line_id, BusLineStop.stop_id)
                .join(BusStop, BusStop.id == BusLineStop.stop_id)
                .where(BusLineStop.line_id.in_(valid_ids), BusStop.is_active.is_(True))
                .distinct()
            )
            for line_id, stop_id in stop_pairs:
                stops_by_line[int(line_id)].add(int(stop_id))

        hour_items: list[ServiceCoverageHourItem] = []
        night_line_ids: set[int] = set()
        peak_hour: int | None = None
        peak_line_count = 0

        for hour in range(24):
            active_ids = [
                lid
                for lid, first_t, last_t in valid_lines
                if is_operating_at_hour(first_t, last_t, hour)
            ]
            if hour in NIGHT_HOURS:
                night_line_ids.update(active_ids)

            covered_stops: set[int] = set()
            for lid in active_ids:
                covered_stops.update(stops_by_line.get(lid, ()))

            op_count = len(active_ids)
            if op_count > peak_line_count:
                peak_line_count = op_count
                peak_hour = hour

            hour_items.append(
                ServiceCoverageHourItem(
                    hour=hour,
                    operating_line_count=op_count,
                    covered_stop_count=len(covered_stops),
                    operating_ratio=_share(op_count, valid_n),
                )
            )

        return ServiceCoverageResponse(
            amap_type=clean_type,
            city_code=clean_city,
            total_lines=total_lines,
            valid_time_lines=valid_n,
            missing_time_lines=missing_n,
            overnight_lines=overnight_n,
            peak_hour=peak_hour,
            peak_line_count=peak_line_count,
            night_covered_lines=len(night_line_ids),
            items=hour_items,
        )

    def line_attributes(
        self,
        amap_type: str | None = None,
        city_code: str | None = None,
    ) -> LineAttributesResponse:
        clean_type = _clean_filter(amap_type)
        clean_city = _clean_filter(city_code)

        # Preserve full list of available types in the selected city even when amap_type is filtered.
        type_conditions = self._line_conditions(None, clean_city)
        type_rows = list(
            self.session.execute(
                select(BusLine.amap_type, func.count(BusLine.id))
                .where(*type_conditions, BusLine.amap_type.is_not(None), BusLine.amap_type != "")
                .group_by(BusLine.amap_type)
                .order_by(func.count(BusLine.id).desc(), BusLine.amap_type)
            )
        )
        available_types = [str(t).strip() for t, _cnt in type_rows if str(t).strip()]

        conditions = self._line_conditions(clean_type, clean_city)
        rows = list(
            self.session.execute(
                select(
                    BusLine.amap_type,
                    BusLine.company_name,
                    BusLine.basic_price,
                    BusLine.total_price,
                    BusLine.distance_km,
                    BusLine.loop_flag,
                ).where(*conditions)
            )
        )
        total_lines = len(rows)

        type_counts: dict[str, int] = defaultdict(int)
        company_counts: dict[str, int] = defaultdict(int)
        unlabeled_company_count = 0
        fare_counts: dict[str, int] = defaultdict(int)
        distance_counts: dict[str, int] = defaultdict(int)
        loop_counts: dict[str, int] = defaultdict(int)

        for row_type, company_name, basic_price, total_price, distance_km, loop_flag in rows:
            type_label = row_type.strip() if row_type and row_type.strip() else "未标注"
            type_counts[type_label] += 1

            if company_name and company_name.strip():
                company_counts[company_name.strip()] += 1
            else:
                unlabeled_company_count += 1

            fare_counts[_classify_fare_mode(basic_price, total_price)] += 1
            distance_counts[_classify_distance_bucket(distance_km)] += 1

            if loop_flag is True:
                loop_counts["环线"] += 1
            elif loop_flag is False:
                loop_counts["常规线路"] += 1
            else:
                loop_counts["未标注"] += 1

        by_type = [
            BucketCountItem(label=label, count=count, share=_share(count, total_lines))
            for label, count in sorted(type_counts.items(), key=lambda pair: (-pair[1], pair[0]))
        ]

        sorted_companies = sorted(company_counts.items(), key=lambda pair: (-pair[1], pair[0]))
        top_companies = sorted_companies[:10]
        other_company_count = sum(cnt for _name, cnt in sorted_companies[10:])
        by_company = [
            BucketCountItem(label=name, count=count, share=_share(count, total_lines))
            for name, count in top_companies
        ]
        if other_company_count > 0:
            by_company.append(
                BucketCountItem(
                    label="其他公司",
                    count=other_company_count,
                    share=_share(other_company_count, total_lines),
                )
            )
        if unlabeled_company_count > 0:
            by_company.append(
                BucketCountItem(
                    label="未标注",
                    count=unlabeled_company_count,
                    share=_share(unlabeled_company_count, total_lines),
                )
            )

        return LineAttributesResponse(
            amap_type=clean_type,
            city_code=clean_city,
            total_lines=total_lines,
            available_types=available_types,
            by_type=by_type,
            by_company=by_company,
            by_fare_mode=_bucket_items(fare_counts, FARE_MODE_LABELS, total_lines),
            by_distance_bucket=_bucket_items(distance_counts, DISTANCE_BUCKET_LABELS, total_lines),
            by_loop_flag=_bucket_items(loop_counts, LOOP_FLAG_LABELS, total_lines),
        )
