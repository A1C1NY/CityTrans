"""Read-only line quality, service coverage, and supply attribute analytics grouped by physical line."""

from collections import defaultdict
from datetime import time
from decimal import Decimal
from itertools import pairwise
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.service_hours import is_operating_at_hour, is_overnight
from app.geo.distance import haversine_meters, polyline_length_km
from app.models.transit import BusLine, BusLinePathPoint, BusLineStop, BusStop
from app.schemas.analytics import (
    BucketCountItem,
    LineAttributesResponse,
    LineQualityGroupItem,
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
FARE_PRIORITY = {
    "分段计价": 3,
    "单一票价 >2元": 2,
    "单一票价 ≤2元": 1,
    "未标注/免费(0元)": 0,
}
DISTANCE_BUCKET_LABELS = ("< 5km", "5 - 10km", "10 - 15km", "15 - 25km", "> 25km", "缺失")
LOOP_FLAG_LABELS = ("常规线路", "环线", "未标注")


def _clean_filter(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _line_group_key(city_code: str | None, line_name: str) -> str:
    return f"{(city_code or '').strip()}::{line_name.strip()}"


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


def _classify_distance_bucket(distance_km: Decimal | float | None) -> str:
    if distance_km is None or float(distance_km) <= 0:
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
                    BusLine.city_code,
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
                total_directions=0,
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
            if row[8] is None or float(row[8]) <= 0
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

        grouped_dirs: dict[str, list[LineQualityItem]] = {}
        group_meta: dict[str, tuple[str, str | None, str | None]] = {}

        for (
            line_id_raw,
            line_name,
            amap_name,
            line_type,
            row_city_code,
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

                straight_m = haversine_meters(
                    stops[0][0], stops[0][1], stops[-1][0], stops[-1][1]
                )
                straight_km = round(straight_m / 1000.0, 3)

            if (
                loop_flag is not True
                and stop_count >= 2
                and distance_km > 0
                and straight_km is not None
                and straight_km >= MIN_STRAIGHT_DISTANCE_KM
            ):
                non_linear_ratio = round(distance_km / straight_km, 3)

            dir_item = LineQualityItem(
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
            key = _line_group_key(row_city_code, str(line_name))
            if key not in grouped_dirs:
                grouped_dirs[key] = []
                group_meta[key] = (str(line_name), line_type, row_city_code)
            else:
                prev_name, prev_type, prev_city = group_meta[key]
                if not prev_type and line_type:
                    group_meta[key] = (prev_name, line_type, prev_city)
            grouped_dirs[key].append(dir_item)

        group_items: list[LineQualityGroupItem] = []
        group_ratios: list[float] = []
        group_spacings: list[float] = []
        ratio_counts: dict[str, int] = defaultdict(int)
        spacing_counts: dict[str, int] = defaultdict(int)
        excluded_loop = 0
        excluded_short_or_incomplete = 0

        for key, dirs in grouped_dirs.items():
            dirs.sort(key=lambda d: (d.start_stop_name or "", d.end_stop_name or "", d.line_id))
            name, line_type, grp_city = group_meta[key]
            dir_count = len(dirs)

            avg_dist = round(sum(d.distance_km for d in dirs) / dir_count, 3)
            avg_stops = round(sum(d.stop_count for d in dirs) / dir_count, 1)

            valid_straight = [d.straight_distance_km for d in dirs if d.straight_distance_km is not None]
            avg_straight = round(sum(valid_straight) / len(valid_straight), 3) if valid_straight else None

            valid_ratios = [d.non_linear_ratio for d in dirs if d.non_linear_ratio is not None]
            if valid_ratios:
                grp_ratio: float | None = round(sum(valid_ratios) / len(valid_ratios), 3)
                max_ratio: float | None = max(valid_ratios)
            else:
                grp_ratio = None
                max_ratio = None

            valid_spacings = [d.avg_stop_spacing_m for d in dirs if d.avg_stop_spacing_m is not None]
            grp_spacing = round(sum(valid_spacings) / len(valid_spacings), 1) if valid_spacings else None

            min_spacings = [d.min_stop_spacing_m for d in dirs if d.min_stop_spacing_m is not None]
            max_spacings = [d.max_stop_spacing_m for d in dirs if d.max_stop_spacing_m is not None]
            grp_min_spacing = min(min_spacings) if min_spacings else None
            grp_max_spacing = max(max_spacings) if max_spacings else None

            loop_values = [d.loop_flag for d in dirs if d.loop_flag is not None]
            if not loop_values:
                grp_loop: bool | None = None
            elif all(v is True for v in loop_values):
                grp_loop = True
            else:
                grp_loop = False

            if grp_ratio is not None:
                group_ratios.append(grp_ratio)
                ratio_counts[_ratio_bucket(grp_ratio)] += 1
            elif grp_loop is True:
                excluded_loop += 1
            else:
                excluded_short_or_incomplete += 1

            if grp_spacing is not None:
                group_spacings.append(grp_spacing)
                spacing_counts[_spacing_bucket(grp_spacing)] += 1

            group_items.append(
                LineQualityGroupItem(
                    group_key=key,
                    line_name=name,
                    amap_type=line_type,
                    city_code=grp_city,
                    direction_count=dir_count,
                    loop_flag=grp_loop,
                    avg_distance_km=avg_dist,
                    avg_straight_distance_km=avg_straight,
                    non_linear_ratio=grp_ratio,
                    max_non_linear_ratio=max_ratio,
                    avg_stop_count=avg_stops,
                    avg_stop_spacing_m=grp_spacing,
                    min_stop_spacing_m=grp_min_spacing,
                    max_stop_spacing_m=grp_max_spacing,
                    directions=dirs,
                )
            )

        reverse = order == "desc"
        sort_attr_map = {
            "non_linear_ratio": "non_linear_ratio",
            "avg_stop_spacing_m": "avg_stop_spacing_m",
            "distance_km": "avg_distance_km",
            "stop_count": "avg_stop_count",
        }
        attr_name = sort_attr_map[sort_by]

        def sort_key(item: LineQualityGroupItem) -> tuple[int, float, str]:
            val = getattr(item, attr_name)
            if val is None:
                return (1, 0.0, item.line_name)
            numeric = float(val)
            return (0, -numeric if reverse else numeric, item.line_name)

        group_items.sort(key=sort_key)

        valid_ratio_n = len(group_ratios)
        high_detour_n = sum(1 for r in group_ratios if r > HIGH_DETOUR_THRESHOLD)
        valid_spacing_n = len(group_spacings)

        return LineQualityResponse(
            amap_type=clean_type,
            city_code=clean_city,
            total_lines=len(group_items),
            total_directions=len(line_rows),
            valid_ratio_lines=valid_ratio_n,
            excluded_loop_lines=excluded_loop,
            excluded_short_or_incomplete_lines=excluded_short_or_incomplete,
            avg_non_linear_ratio=round(sum(group_ratios) / valid_ratio_n, 3) if valid_ratio_n else None,
            high_detour_line_count=high_detour_n,
            high_detour_share=_share(high_detour_n, valid_ratio_n),
            valid_spacing_lines=valid_spacing_n,
            avg_stop_spacing_m=round(sum(group_spacings) / valid_spacing_n, 1) if valid_spacing_n else None,
            ratio_buckets=_bucket_items(ratio_counts, RATIO_BUCKET_LABELS, valid_ratio_n),
            spacing_buckets=_bucket_items(spacing_counts, SPACING_BUCKET_LABELS, valid_spacing_n),
            items=group_items[:limit],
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
                    BusLine.city_code,
                    BusLine.line_name,
                    BusLine.first_departure_time,
                    BusLine.last_departure_time,
                ).where(*conditions)
            )
        )
        groups: dict[str, list[tuple[int, time, time]]] = {}
        for line_id_raw, row_city, line_name, first_t, last_t in rows:
            key = _line_group_key(row_city, str(line_name))
            if key not in groups:
                groups[key] = []
            if first_t is not None and last_t is not None:
                groups[key].append((int(line_id_raw), first_t, last_t))

        valid_groups = {key: dirs for key, dirs in groups.items() if dirs}
        total_lines = len(groups)
        total_directions = len(rows)
        valid_n = len(valid_groups)
        missing_n = total_lines - valid_n
        overnight_n = sum(
            1
            for dirs in valid_groups.values()
            if any(is_overnight(first_t, last_t) for _lid, first_t, last_t in dirs)
        )

        stops_by_line: dict[int, set[int]] = defaultdict(set)
        valid_dir_ids = [lid for dirs in valid_groups.values() for lid, _f, _l in dirs]
        if valid_dir_ids:
            stop_pairs = self.session.execute(
                select(BusLineStop.line_id, BusLineStop.stop_id)
                .join(BusStop, BusStop.id == BusLineStop.stop_id)
                .where(BusLineStop.line_id.in_(valid_dir_ids), BusStop.is_active.is_(True))
                .distinct()
            )
            for line_id, stop_id in stop_pairs:
                stops_by_line[int(line_id)].add(int(stop_id))

        hour_items: list[ServiceCoverageHourItem] = []
        night_group_keys: set[str] = set()
        peak_hour: int | None = None
        peak_line_count = 0

        for hour in range(24):
            operating_line_count = 0
            covered_stops: set[int] = set()
            for key, dirs in valid_groups.items():
                active_dir_ids = [
                    lid
                    for lid, first_t, last_t in dirs
                    if is_operating_at_hour(first_t, last_t, hour)
                ]
                if active_dir_ids:
                    operating_line_count += 1
                    if hour in NIGHT_HOURS:
                        night_group_keys.add(key)
                    for lid in active_dir_ids:
                        covered_stops.update(stops_by_line.get(lid, ()))

            if operating_line_count > peak_line_count:
                peak_line_count = operating_line_count
                peak_hour = hour

            hour_items.append(
                ServiceCoverageHourItem(
                    hour=hour,
                    operating_line_count=operating_line_count,
                    covered_stop_count=len(covered_stops),
                    operating_ratio=_share(operating_line_count, valid_n),
                )
            )

        return ServiceCoverageResponse(
            amap_type=clean_type,
            city_code=clean_city,
            total_lines=total_lines,
            total_directions=total_directions,
            valid_time_lines=valid_n,
            missing_time_lines=missing_n,
            overnight_lines=overnight_n,
            peak_hour=peak_hour,
            peak_line_count=peak_line_count,
            night_covered_lines=len(night_group_keys),
            items=hour_items,
        )

    def line_attributes(
        self,
        amap_type: str | None = None,
        city_code: str | None = None,
    ) -> LineAttributesResponse:
        clean_type = _clean_filter(amap_type)
        clean_city = _clean_filter(city_code)

        # Preserve full list of available types ranked by physical line count.
        type_conditions = self._line_conditions(None, clean_city)
        type_rows = list(
            self.session.execute(
                select(BusLine.amap_type, BusLine.city_code, BusLine.line_name).where(
                    *type_conditions,
                    BusLine.amap_type.is_not(None),
                    BusLine.amap_type != "",
                )
            )
        )
        type_groups: dict[str, set[str]] = defaultdict(set)
        for t, row_city, line_name in type_rows:
            t_clean = str(t).strip()
            if t_clean:
                type_groups[t_clean].add(_line_group_key(row_city, str(line_name)))
        available_types = [
            t for t, _keys in sorted(type_groups.items(), key=lambda pair: (-len(pair[1]), pair[0]))
        ]

        conditions = self._line_conditions(clean_type, clean_city)
        rows = list(
            self.session.execute(
                select(
                    BusLine.city_code,
                    BusLine.line_name,
                    BusLine.amap_type,
                    BusLine.company_name,
                    BusLine.basic_price,
                    BusLine.total_price,
                    BusLine.distance_km,
                    BusLine.loop_flag,
                ).where(*conditions)
            )
        )
        grouped_rows: dict[str, list[tuple]] = defaultdict(list)
        for row in rows:
            grouped_rows[_line_group_key(row[0], str(row[1]))].append(row)

        total_directions = len(rows)
        total_lines = len(grouped_rows)

        type_counts: dict[str, int] = defaultdict(int)
        company_counts: dict[str, int] = defaultdict(int)
        unlabeled_company_count = 0
        fare_counts: dict[str, int] = defaultdict(int)
        distance_counts: dict[str, int] = defaultdict(int)
        loop_counts: dict[str, int] = defaultdict(int)

        for group in grouped_rows.values():
            type_label = next(
                (r[2].strip() for r in group if r[2] and r[2].strip()),
                "未标注",
            )
            type_counts[type_label] += 1

            company_label = next(
                (r[3].strip() for r in group if r[3] and r[3].strip()),
                None,
            )
            if company_label:
                company_counts[company_label] += 1
            else:
                unlabeled_company_count += 1

            fare_mode = max(
                (_classify_fare_mode(r[4], r[5]) for r in group),
                key=lambda label: FARE_PRIORITY.get(label, 0),
            )
            fare_counts[fare_mode] += 1

            pos_distances = [float(r[6]) for r in group if r[6] is not None and float(r[6]) > 0]
            avg_dist = sum(pos_distances) / len(pos_distances) if pos_distances else None
            distance_counts[_classify_distance_bucket(avg_dist)] += 1

            loop_flags = [r[7] for r in group if r[7] is not None]
            if any(v is True for v in loop_flags):
                loop_counts["环线"] += 1
            elif any(v is False for v in loop_flags):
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
            total_directions=total_directions,
            available_types=available_types,
            by_type=by_type,
            by_company=by_company,
            by_fare_mode=_bucket_items(fare_counts, FARE_MODE_LABELS, total_lines),
            by_distance_bucket=_bucket_items(distance_counts, DISTANCE_BUCKET_LABELS, total_lines),
            by_loop_flag=_bucket_items(loop_counts, LOOP_FLAG_LABELS, total_lines),
        )
