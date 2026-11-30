"""Read-only heatmap and stop detail view analytics."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from itertools import pairwise

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.core.line_names import canonical_line_name, line_group_key
from app.core.time import SHANGHAI_TZ, to_mysql_datetime
from app.geo.coord import gcj02_to_wgs84
from app.geo.geojson import feature_collection, point_feature
from app.geo.grid import BoundingBox, grid_center, grid_key, sample_segment
from app.models.account import (
    FavoriteLine,
    FavoriteStop,
    LineViewEvent,
    StopViewEvent,
    User,
)
from app.models.transit import BusLine, BusLinePathPoint, BusStop
from app.schemas.analytics import (
    ActorScope,
    DistributionBucket,
    DistributionItem,
    EntryPointDistributionResponse,
    EntryPointItem,
    FavoriteConversionDirectionItem,
    FavoriteConversionItem,
    FavoriteConversionResponse,
    HeatmapMetric,
    HeatmapResponse,
    LinePopularityDirectionItem,
    LinePopularityItem,
    LinePopularityResponse,
    LineViewDistributionResponse,
    StopPopularityItem,
    StopPopularityResponse,
    StopViewDistributionResponse,
    TargetType,
    WeekdayWeekendHourItem,
    WeekdayWeekendResponse,
)


def normalize_range(start_at: datetime, end_at: datetime) -> tuple[datetime, datetime]:
    """Interpret naive values as Shanghai time and return naive MySQL boundaries."""

    def localize(value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=SHANGHAI_TZ)
        return value.astimezone(SHANGHAI_TZ)

    start = localize(start_at)
    end = localize(end_at)
    if start >= end:
        raise ValueError("end_at 必须晚于 start_at")
    return to_mysql_datetime(start), to_mysql_datetime(end)


class AnalyticsService:
    def __init__(self, session: Session) -> None:
        self.session = session

    @staticmethod
    def _weighted_heatmap_response(
        weights: dict[tuple[int, int], int],
        *,
        bbox: BoundingBox,
        grid_size_m: int,
        metric: HeatmapMetric,
        extra_metadata: dict[str, object] | None = None,
    ) -> HeatmapResponse:
        features = []
        for key in sorted(weights):
            longitude, latitude = grid_center(key, grid_size_m, bbox.reference_latitude)
            longitude, latitude = gcj02_to_wgs84(longitude, latitude)
            features.append(
                point_feature(
                    longitude,
                    latitude,
                    properties={
                        "metric": metric,
                        "weight": weights[key],
                        "grid_size_m": grid_size_m,
                    },
                )
            )
        metadata: dict[str, object] = {
            "source_coordinate_system": "GCJ02",
            "coordinate_system": "WGS84",
            "converted": True,
            "bbox": [bbox.min_lon, bbox.min_lat, bbox.max_lon, bbox.max_lat],
        }
        if extra_metadata:
            metadata.update(extra_metadata)
        geojson = feature_collection(features, metadata=metadata)
        return HeatmapResponse(metric=metric, grid_size_m=grid_size_m, geojson=geojson)

    @classmethod
    def _heatmap_response(
        cls,
        counts: dict[tuple[int, int], set[int]],
        *,
        bbox: BoundingBox,
        grid_size_m: int,
        metric: HeatmapMetric,
    ) -> HeatmapResponse:
        return cls._weighted_heatmap_response(
            {key: len(items) for key, items in counts.items()},
            bbox=bbox,
            grid_size_m=grid_size_m,
            metric=metric,
        )

    def stop_heatmap(self, bbox: BoundingBox, grid_size_m: int) -> HeatmapResponse:
        rows = self.session.execute(
            select(BusStop.id, BusStop.longitude, BusStop.latitude).where(
                BusStop.is_active.is_(True),
                BusStop.longitude.between(bbox.min_lon, bbox.max_lon),
                BusStop.latitude.between(bbox.min_lat, bbox.max_lat),
            )
        )
        counts: dict[tuple[int, int], set[int]] = defaultdict(set)
        for stop_id, longitude, latitude in rows:
            key = grid_key(float(longitude), float(latitude), grid_size_m, bbox.reference_latitude)
            counts[key].add(stop_id)
        return self._heatmap_response(counts, bbox=bbox, grid_size_m=grid_size_m, metric="stop_density")

    def line_heatmap(self, bbox: BoundingBox, grid_size_m: int) -> HeatmapResponse:
        candidate_lines = (
            select(BusLinePathPoint.line_id)
            .join(BusLine, BusLine.id == BusLinePathPoint.line_id)
            .where(
                BusLine.is_active.is_(True),
                BusLinePathPoint.longitude.between(bbox.min_lon, bbox.max_lon),
                BusLinePathPoint.latitude.between(bbox.min_lat, bbox.max_lat),
            )
            .distinct()
        )
        rows = self.session.execute(
            select(
                BusLinePathPoint.line_id,
                BusLinePathPoint.sequence_no,
                BusLinePathPoint.longitude,
                BusLinePathPoint.latitude,
            )
            .where(BusLinePathPoint.line_id.in_(candidate_lines))
            .order_by(BusLinePathPoint.line_id, BusLinePathPoint.sequence_no)
        )
        paths: dict[int, list[tuple[float, float]]] = defaultdict(list)
        for line_id, _sequence_no, longitude, latitude in rows:
            paths[line_id].append((float(longitude), float(latitude)))

        counts: dict[tuple[int, int], set[int]] = defaultdict(set)
        for line_id, path in paths.items():
            samples: Iterable[tuple[float, float]]
            if len(path) == 1:
                samples = path
            else:
                samples = (
                    point
                    for start, end in pairwise(path)
                    for point in sample_segment(start, end, reference_latitude=bbox.reference_latitude)
                )
            for longitude, latitude in samples:
                if bbox.contains(longitude, latitude):
                    counts[grid_key(longitude, latitude, grid_size_m, bbox.reference_latitude)].add(line_id)
        return self._heatmap_response(counts, bbox=bbox, grid_size_m=grid_size_m, metric="line_density")

    def stop_popularity(
        self, start_at: datetime, end_at: datetime, limit: int, actor_scope: ActorScope = "all"
    ) -> StopPopularityResponse:
        start, end = normalize_range(start_at, end_at)
        conditions = [
            BusStop.is_active.is_(True),
            StopViewEvent.viewed_at >= start,
            StopViewEvent.viewed_at < end,
        ]
        if actor_scope == "passenger":
            conditions.append(StopViewEvent.actor_role == "passenger")
        rows = self.session.execute(
            select(BusStop.id, BusStop.stop_name, func.count(StopViewEvent.id), func.count(distinct(StopViewEvent.user_id)))
            .join(StopViewEvent, StopViewEvent.stop_id == BusStop.id)
            .where(*conditions)
            .group_by(BusStop.id, BusStop.stop_name)
            .order_by(func.count(StopViewEvent.id).desc(), BusStop.id)
            .limit(limit)
        )
        return StopPopularityResponse(
            items=[
                StopPopularityItem(
                    stop_id=stop_id,
                    stop_name=stop_name,
                    detail_view_count=view_count,
                    unique_user_count=unique_users,
                )
                for stop_id, stop_name, view_count, unique_users in rows
            ]
        )

    def stop_view_distribution(
        self,
        stop_id: int,
        start_at: datetime,
        end_at: datetime,
        bucket: DistributionBucket,
        actor_scope: ActorScope,
    ) -> StopViewDistributionResponse | None:
        stop = self.session.scalar(
            select(BusStop).where(BusStop.id == stop_id, BusStop.is_active.is_(True))
        )
        if stop is None:
            return None
        start, end = normalize_range(start_at, end_at)
        statement = select(StopViewEvent.viewed_at).where(
            StopViewEvent.stop_id == stop_id,
            StopViewEvent.viewed_at >= start,
            StopViewEvent.viewed_at < end,
        )
        if actor_scope == "passenger":
            statement = statement.where(StopViewEvent.actor_role == "passenger")
        viewed_times = list(self.session.scalars(statement))
        items = _distribution_items(viewed_times, start, end, bucket)
        return StopViewDistributionResponse(
            stop_id=stop.id,
            stop_name=stop.stop_name,
            bucket=bucket,
            actor_scope=actor_scope,
            items=items,
        )

    def _resolve_active_line_ids_by_name(self, name: str) -> tuple[list[int], str] | None:
        clean_name = name.strip()
        if not clean_name:
            return None
        exact_rows = list(
            self.session.execute(
                select(BusLine.id, BusLine.line_name)
                .where(BusLine.line_name == clean_name, BusLine.is_active.is_(True))
                .order_by(BusLine.id)
            )
        )
        if exact_rows:
            return [int(row[0]) for row in exact_rows], str(exact_rows[0][1])

        canon = canonical_line_name(clean_name)
        candidate_rows = list(
            self.session.execute(
                select(BusLine.id, BusLine.line_name)
                .where(BusLine.line_name.contains(canon), BusLine.is_active.is_(True))
                .order_by(BusLine.id)
            )
        )
        matched_ids = [
            int(row[0])
            for row in candidate_rows
            if canonical_line_name(str(row[1])) == canon
        ]
        if not matched_ids:
            return None
        return matched_ids, canon

    def line_popularity(
        self, start_at: datetime, end_at: datetime, limit: int, actor_scope: ActorScope = "all"
    ) -> LinePopularityResponse:
        start, end = normalize_range(start_at, end_at)
        join_cond = (
            (LineViewEvent.line_id == BusLine.id)
            & (LineViewEvent.viewed_at >= start)
            & (LineViewEvent.viewed_at < end)
        )
        if actor_scope == "passenger":
            join_cond = join_cond & (LineViewEvent.actor_role == "passenger")

        dir_rows = list(
            self.session.execute(
                select(
                    BusLine.id,
                    BusLine.city_code,
                    BusLine.line_name,
                    BusLine.amap_name,
                    BusLine.start_stop_name,
                    BusLine.end_stop_name,
                    func.count(LineViewEvent.id),
                    func.count(distinct(LineViewEvent.user_id)),
                )
                .outerjoin(LineViewEvent, join_cond)
                .where(BusLine.is_active.is_(True))
                .group_by(
                    BusLine.id,
                    BusLine.city_code,
                    BusLine.line_name,
                    BusLine.amap_name,
                    BusLine.start_stop_name,
                    BusLine.end_stop_name,
                )
            )
        )

        dirs_by_key: dict[str, list[LinePopularityDirectionItem]] = defaultdict(list)
        group_names: dict[str, str] = {}
        group_cities: dict[str, str | None] = {}
        for line_id, row_city, line_name, amap_name, start_stop, end_stop, view_cnt, uniq_cnt in dir_rows:
            key = line_group_key(row_city, str(line_name))
            group_names[key] = canonical_line_name(str(line_name))
            group_cities[key] = row_city
            dirs_by_key[key].append(
                LinePopularityDirectionItem(
                    line_id=int(line_id),
                    line_name=str(line_name),
                    amap_name=str(amap_name),
                    start_stop_name=start_stop,
                    end_stop_name=end_stop,
                    detail_view_count=int(view_cnt),
                    unique_user_count=int(uniq_cnt),
                )
            )

        ranked_groups: list[tuple[str, int, list[LinePopularityDirectionItem]]] = []
        for key, dirs in dirs_by_key.items():
            total_views = sum(d.detail_view_count for d in dirs)
            if total_views <= 0:
                continue
            dirs.sort(
                key=lambda d: (
                    -d.detail_view_count,
                    d.start_stop_name or "",
                    d.end_stop_name or "",
                    d.line_id,
                )
            )
            ranked_groups.append((key, total_views, dirs))

        ranked_groups.sort(key=lambda entry: (-entry[1], group_names[entry[0]]))
        top_groups = ranked_groups[:limit]
        if not top_groups:
            return LinePopularityResponse(items=[])

        line_to_group: dict[int, str] = {}
        for key, _views, dirs in top_groups:
            for d in dirs:
                line_to_group[d.line_id] = key

        viewer_conditions = [
            LineViewEvent.line_id.in_(list(line_to_group)),
            LineViewEvent.user_id.is_not(None),
            LineViewEvent.viewed_at >= start,
            LineViewEvent.viewed_at < end,
        ]
        if actor_scope == "passenger":
            viewer_conditions.append(LineViewEvent.actor_role == "passenger")

        viewer_rows = self.session.execute(
            select(LineViewEvent.line_id, LineViewEvent.user_id)
            .where(*viewer_conditions)
            .distinct()
        )
        uv_sets: dict[str, set[int]] = defaultdict(set)
        for lid, uid in viewer_rows:
            grp_key = line_to_group.get(int(lid))
            if grp_key:
                uv_sets[grp_key].add(int(uid))

        items = [
            LinePopularityItem(
                line_id=dirs[0].line_id,
                group_key=key,
                line_name=group_names[key],
                city_code=group_cities[key],
                direction_count=len(dirs),
                detail_view_count=total_views,
                unique_user_count=len(uv_sets.get(key, ())),
                directions=dirs,
            )
            for key, total_views, dirs in top_groups
        ]
        return LinePopularityResponse(items=items)

    def line_view_distribution(
        self,
        line_id: int,
        start_at: datetime,
        end_at: datetime,
        bucket: DistributionBucket,
        actor_scope: ActorScope,
    ) -> LineViewDistributionResponse | None:
        line = self.session.scalar(
            select(BusLine).where(BusLine.id == line_id, BusLine.is_active.is_(True))
        )
        if line is None:
            return None
        start, end = normalize_range(start_at, end_at)
        statement = select(LineViewEvent.viewed_at).where(
            LineViewEvent.line_id == line_id,
            LineViewEvent.viewed_at >= start,
            LineViewEvent.viewed_at < end,
        )
        if actor_scope == "passenger":
            statement = statement.where(LineViewEvent.actor_role == "passenger")
        viewed_times = list(self.session.scalars(statement))
        return LineViewDistributionResponse(
            line_id=line.id,
            line_name=line.line_name,
            direction_count=1,
            bucket=bucket,
            actor_scope=actor_scope,
            items=_distribution_items(viewed_times, start, end, bucket),
        )

    def line_view_distribution_by_name(
        self,
        name: str,
        start_at: datetime,
        end_at: datetime,
        bucket: DistributionBucket,
        actor_scope: ActorScope,
    ) -> LineViewDistributionResponse | None:
        resolved = self._resolve_active_line_ids_by_name(name)
        if resolved is None:
            return None
        line_ids, resolved_name = resolved
        start, end = normalize_range(start_at, end_at)
        statement = select(LineViewEvent.viewed_at).where(
            LineViewEvent.line_id.in_(line_ids),
            LineViewEvent.viewed_at >= start,
            LineViewEvent.viewed_at < end,
        )
        if actor_scope == "passenger":
            statement = statement.where(LineViewEvent.actor_role == "passenger")
        viewed_times = list(self.session.scalars(statement))
        return LineViewDistributionResponse(
            line_id=line_ids[0],
            line_name=resolved_name,
            direction_count=len(line_ids),
            bucket=bucket,
            actor_scope=actor_scope,
            items=_distribution_items(viewed_times, start, end, bucket),
        )

    def stop_view_heatmap(
        self,
        bbox: BoundingBox,
        grid_size_m: int,
        start_at: datetime,
        end_at: datetime,
        actor_scope: ActorScope = "all",
    ) -> HeatmapResponse:
        start, end = normalize_range(start_at, end_at)
        conditions = [
            BusStop.is_active.is_(True),
            BusStop.longitude.between(bbox.min_lon, bbox.max_lon),
            BusStop.latitude.between(bbox.min_lat, bbox.max_lat),
            StopViewEvent.viewed_at >= start,
            StopViewEvent.viewed_at < end,
        ]
        if actor_scope == "passenger":
            conditions.append(StopViewEvent.actor_role == "passenger")
        rows = self.session.execute(
            select(
                BusStop.id,
                BusStop.longitude,
                BusStop.latitude,
                func.count(StopViewEvent.id),
            )
            .join(StopViewEvent, StopViewEvent.stop_id == BusStop.id)
            .where(*conditions)
            .group_by(BusStop.id, BusStop.longitude, BusStop.latitude)
        )
        weights: dict[tuple[int, int], int] = defaultdict(int)
        for _stop_id, longitude, latitude, view_count in rows:
            key = grid_key(float(longitude), float(latitude), grid_size_m, bbox.reference_latitude)
            weights[key] += int(view_count)
        return self._weighted_heatmap_response(
            weights,
            bbox=bbox,
            grid_size_m=grid_size_m,
            metric="stop_view_heat",
            extra_metadata={
                "max_weight": max(weights.values(), default=0),
                "total_views": sum(weights.values()),
            },
        )

    def entry_point_distribution(
        self,
        target_type: TargetType,
        start_at: datetime,
        end_at: datetime,
        actor_scope: ActorScope = "all",
    ) -> EntryPointDistributionResponse:
        start, end = normalize_range(start_at, end_at)
        if target_type == "stop":
            target_model = BusStop
            event_model = StopViewEvent
            event_fk = StopViewEvent.stop_id
            canonical = ("search", "line_map", "favorite", "direct")
        else:
            target_model = BusLine
            event_model = LineViewEvent
            event_fk = LineViewEvent.line_id
            canonical = ("search", "favorite", "direct")

        conditions = [
            target_model.is_active.is_(True),
            event_model.viewed_at >= start,
            event_model.viewed_at < end,
        ]
        if actor_scope == "passenger":
            conditions.append(event_model.actor_role == "passenger")

        rows = self.session.execute(
            select(
                event_model.entry_point,
                func.count(event_model.id),
                func.count(distinct(event_model.user_id)),
            )
            .join(target_model, target_model.id == event_fk)
            .where(*conditions)
            .group_by(event_model.entry_point)
        )
        counts: dict[str, tuple[int, int]] = {name: (0, 0) for name in canonical}
        for entry_point, view_count, unique_users in rows:
            counts[str(entry_point)] = (int(view_count), int(unique_users))

        total_views = sum(v for v, _u in counts.values())
        canonical_order = {name: idx for idx, name in enumerate(canonical)}
        sorted_entries = sorted(
            counts.items(),
            key=lambda pair: (-pair[1][0], canonical_order.get(pair[0], len(canonical))),
        )
        items = [
            EntryPointItem(
                entry_point=name,
                detail_view_count=view_count,
                unique_user_count=unique_users,
                share=round(view_count / total_views, 4) if total_views else 0.0,
            )
            for name, (view_count, unique_users) in sorted_entries
        ]
        return EntryPointDistributionResponse(
            target_type=target_type,
            actor_scope=actor_scope,
            total_views=total_views,
            items=items,
        )

    def favorite_conversion(
        self,
        target_type: TargetType,
        start_at: datetime,
        end_at: datetime,
        limit: int = 20,
        min_views: int = 1,
        actor_scope: ActorScope = "all",
    ) -> FavoriteConversionResponse:
        start, end = normalize_range(start_at, end_at)
        if target_type == "line":
            return self._line_favorite_conversion(start, end, limit, min_views, actor_scope)

        target_model = BusStop
        target_name_col = BusStop.stop_name
        event_model = StopViewEvent
        event_fk = StopViewEvent.stop_id
        fav_model = FavoriteStop
        fav_fk = FavoriteStop.stop_id

        view_conditions = [
            target_model.is_active.is_(True),
            event_model.viewed_at >= start,
            event_model.viewed_at < end,
        ]
        if actor_scope == "passenger":
            view_conditions.append(event_model.actor_role == "passenger")

        view_rows = list(
            self.session.execute(
                select(
                    target_model.id,
                    target_name_col,
                    func.count(event_model.id),
                    func.count(distinct(event_model.user_id)),
                )
                .join(event_model, event_fk == target_model.id)
                .where(*view_conditions)
                .group_by(target_model.id, target_name_col)
            )
        )
        total_views = sum(int(row[2]) for row in view_rows)

        fav_stmt = (
            select(fav_fk, func.count(fav_model.user_id))
            .join(target_model, target_model.id == fav_fk)
            .where(target_model.is_active.is_(True))
        )
        if actor_scope == "passenger":
            fav_stmt = fav_stmt.join(User, User.id == fav_model.user_id).where(User.role == "passenger")
        fav_rows = list(self.session.execute(fav_stmt.group_by(fav_fk)))
        fav_counts: dict[int, int] = {int(tid): int(cnt) for tid, cnt in fav_rows}
        total_favorites = sum(fav_counts.values())

        fav_viewer_rows = list(
            self.session.execute(
                select(event_fk, func.count(distinct(event_model.user_id)))
                .join(target_model, target_model.id == event_fk)
                .join(
                    fav_model,
                    (fav_model.user_id == event_model.user_id) & (fav_fk == event_fk),
                )
                .where(*view_conditions, event_model.user_id.is_not(None))
                .group_by(event_fk)
            )
        )
        fav_viewer_counts: dict[int, int] = {int(tid): int(cnt) for tid, cnt in fav_viewer_rows}

        items: list[FavoriteConversionItem] = []
        for target_id, target_name, view_count, unique_viewers in view_rows:
            view_n = int(view_count)
            if view_n < min_views:
                continue
            tid = int(target_id)
            unique_n = int(unique_viewers)
            fav_n = fav_counts.get(tid, 0)
            fav_viewer_n = fav_viewer_counts.get(tid, 0)
            rate = round(fav_viewer_n / unique_n, 4) if unique_n > 0 else 0.0
            items.append(
                FavoriteConversionItem(
                    target_id=tid,
                    target_name=str(target_name),
                    detail_view_count=view_n,
                    unique_viewer_count=unique_n,
                    favorite_count=fav_n,
                    favorited_viewer_count=fav_viewer_n,
                    conversion_rate=rate,
                )
            )

        items.sort(
            key=lambda item: (
                -item.conversion_rate,
                -item.favorite_count,
                -item.detail_view_count,
                item.target_id,
            )
        )
        return FavoriteConversionResponse(
            target_type=target_type,
            actor_scope=actor_scope,
            total_views=total_views,
            total_favorites=total_favorites,
            items=items[:limit],
        )

    def _line_favorite_conversion(
        self,
        start: datetime,
        end: datetime,
        limit: int,
        min_views: int,
        actor_scope: ActorScope,
    ) -> FavoriteConversionResponse:
        join_cond = (
            (LineViewEvent.line_id == BusLine.id)
            & (LineViewEvent.viewed_at >= start)
            & (LineViewEvent.viewed_at < end)
        )
        if actor_scope == "passenger":
            join_cond = join_cond & (LineViewEvent.actor_role == "passenger")

        dir_rows = list(
            self.session.execute(
                select(
                    BusLine.id,
                    BusLine.city_code,
                    BusLine.line_name,
                    BusLine.amap_name,
                    BusLine.start_stop_name,
                    BusLine.end_stop_name,
                    func.count(LineViewEvent.id),
                    func.count(distinct(LineViewEvent.user_id)),
                )
                .outerjoin(LineViewEvent, join_cond)
                .where(BusLine.is_active.is_(True))
                .group_by(
                    BusLine.id,
                    BusLine.city_code,
                    BusLine.line_name,
                    BusLine.amap_name,
                    BusLine.start_stop_name,
                    BusLine.end_stop_name,
                )
            )
        )
        total_views = sum(int(row[6]) for row in dir_rows)

        viewer_conditions = [
            BusLine.is_active.is_(True),
            LineViewEvent.user_id.is_not(None),
            LineViewEvent.viewed_at >= start,
            LineViewEvent.viewed_at < end,
        ]
        if actor_scope == "passenger":
            viewer_conditions.append(LineViewEvent.actor_role == "passenger")

        viewer_rows = self.session.execute(
            select(BusLine.city_code, BusLine.line_name, LineViewEvent.user_id)
            .join(LineViewEvent, LineViewEvent.line_id == BusLine.id)
            .where(*viewer_conditions)
            .distinct()
        )
        viewer_users_by_group: dict[str, set[int]] = defaultdict(set)
        for row_city, line_name, user_id in viewer_rows:
            viewer_users_by_group[line_group_key(row_city, str(line_name))].add(int(user_id))

        fav_stmt = (
            select(BusLine.id, BusLine.city_code, BusLine.line_name, FavoriteLine.user_id)
            .join(FavoriteLine, FavoriteLine.line_id == BusLine.id)
            .where(BusLine.is_active.is_(True))
        )
        if actor_scope == "passenger":
            fav_stmt = fav_stmt.join(User, User.id == FavoriteLine.user_id).where(User.role == "passenger")
        fav_rows = list(self.session.execute(fav_stmt))
        total_favorites = len(fav_rows)

        fav_count_by_dir: dict[int, int] = defaultdict(int)
        fav_users_by_group: dict[str, set[int]] = defaultdict(set)
        for line_id, row_city, line_name, user_id in fav_rows:
            fav_count_by_dir[int(line_id)] += 1
            fav_users_by_group[line_group_key(row_city, str(line_name))].add(int(user_id))

        dir_fav_viewer_rows = self.session.execute(
            select(LineViewEvent.line_id, func.count(distinct(LineViewEvent.user_id)))
            .join(BusLine, BusLine.id == LineViewEvent.line_id)
            .join(
                FavoriteLine,
                (FavoriteLine.user_id == LineViewEvent.user_id)
                & (FavoriteLine.line_id == LineViewEvent.line_id),
            )
            .where(*viewer_conditions)
            .group_by(LineViewEvent.line_id)
        )
        dir_fav_viewers: dict[int, int] = {int(lid): int(cnt) for lid, cnt in dir_fav_viewer_rows}

        grouped_dirs: dict[str, list[FavoriteConversionDirectionItem]] = defaultdict(list)
        group_names: dict[str, str] = {}
        for line_id, row_city, line_name, amap_name, start_stop, end_stop, view_cnt, uniq_cnt in dir_rows:
            lid = int(line_id)
            v_n = int(view_cnt)
            u_n = int(uniq_cnt)
            f_n = fav_count_by_dir.get(lid, 0)
            fv_n = dir_fav_viewers.get(lid, 0)
            rate = round(fv_n / u_n, 4) if u_n > 0 else 0.0
            key = line_group_key(row_city, str(line_name))
            group_names[key] = canonical_line_name(str(line_name))
            grouped_dirs[key].append(
                FavoriteConversionDirectionItem(
                    line_id=lid,
                    line_name=str(line_name),
                    amap_name=str(amap_name),
                    start_stop_name=start_stop,
                    end_stop_name=end_stop,
                    detail_view_count=v_n,
                    unique_viewer_count=u_n,
                    favorite_count=f_n,
                    favorited_viewer_count=fv_n,
                    conversion_rate=rate,
                )
            )

        items: list[FavoriteConversionItem] = []
        for key, dirs in grouped_dirs.items():
            group_views = sum(d.detail_view_count for d in dirs)
            if group_views < min_views:
                continue
            dirs.sort(
                key=lambda d: (
                    -d.conversion_rate,
                    -d.detail_view_count,
                    d.start_stop_name or "",
                    d.line_id,
                )
            )
            viewers_set = viewer_users_by_group.get(key, set())
            favs_set = fav_users_by_group.get(key, set())
            unique_viewers = len(viewers_set)
            favorited_viewers = len(viewers_set & favs_set)
            group_fav_count = sum(d.favorite_count for d in dirs)
            rate = round(favorited_viewers / unique_viewers, 4) if unique_viewers > 0 else 0.0
            items.append(
                FavoriteConversionItem(
                    target_id=dirs[0].line_id,
                    group_key=key,
                    target_name=group_names[key],
                    direction_count=len(dirs),
                    detail_view_count=group_views,
                    unique_viewer_count=unique_viewers,
                    favorite_count=group_fav_count,
                    favorited_viewer_count=favorited_viewers,
                    conversion_rate=rate,
                    directions=dirs,
                )
            )

        items.sort(
            key=lambda item: (
                -item.conversion_rate,
                -item.favorite_count,
                -item.detail_view_count,
                item.target_name,
            )
        )
        return FavoriteConversionResponse(
            target_type="line",
            actor_scope=actor_scope,
            total_views=total_views,
            total_favorites=total_favorites,
            items=items[:limit],
        )

    def weekday_weekend_comparison(
        self,
        target_type: TargetType,
        start_at: datetime,
        end_at: datetime,
        actor_scope: ActorScope = "all",
        target_name: str | None = None,
    ) -> WeekdayWeekendResponse | None:
        start, end = normalize_range(start_at, end_at)
        if target_type == "stop":
            target_model = BusStop
            target_name_col = BusStop.stop_name
            event_model = StopViewEvent
            event_fk = StopViewEvent.stop_id
        else:
            target_model = BusLine
            target_name_col = BusLine.line_name
            event_model = LineViewEvent
            event_fk = LineViewEvent.line_id

        clean_name = target_name.strip() if target_name else ""
        matched_ids: list[int] | None = None
        resolved_name: str | None = None
        matched_count: int | None = None
        if clean_name:
            if target_type == "line":
                resolved = self._resolve_active_line_ids_by_name(clean_name)
                if resolved is None:
                    return None
                matched_ids, resolved_name = resolved
                matched_count = len(matched_ids)
            else:
                target_rows = list(
                    self.session.execute(
                        select(target_model.id, target_name_col).where(
                            target_name_col == clean_name,
                            target_model.is_active.is_(True),
                        )
                    )
                )
                if not target_rows:
                    return None
                matched_ids = [int(row[0]) for row in target_rows]
                resolved_name = str(target_rows[0][1])
                matched_count = len(matched_ids)

        conditions = [
            target_model.is_active.is_(True),
            event_model.viewed_at >= start,
            event_model.viewed_at < end,
        ]
        if matched_ids is not None:
            conditions.append(target_model.id.in_(matched_ids))
        if actor_scope == "passenger":
            conditions.append(event_model.actor_role == "passenger")

        viewed_times = list(
            self.session.scalars(
                select(event_model.viewed_at)
                .join(target_model, target_model.id == event_fk)
                .where(*conditions)
            )
        )

        first_day = start.date()
        last_day = (end - timedelta(microseconds=1)).date()
        weekday_days = 0
        weekend_days = 0
        current = first_day
        while current <= last_day:
            if current.weekday() < 5:
                weekday_days += 1
            else:
                weekend_days += 1
            current += timedelta(days=1)

        weekday_hours = [0] * 24
        weekend_hours = [0] * 24
        for viewed_at in viewed_times:
            if viewed_at.weekday() < 5:
                weekday_hours[viewed_at.hour] += 1
            else:
                weekend_hours[viewed_at.hour] += 1

        weekday_total = sum(weekday_hours)
        weekend_total = sum(weekend_hours)
        items = [
            WeekdayWeekendHourItem(
                hour=hour,
                weekday_views=weekday_hours[hour],
                weekend_views=weekend_hours[hour],
                weekday_avg=round(weekday_hours[hour] / weekday_days, 2) if weekday_days else 0.0,
                weekend_avg=round(weekend_hours[hour] / weekend_days, 2) if weekend_days else 0.0,
            )
            for hour in range(24)
        ]
        return WeekdayWeekendResponse(
            target_type=target_type,
            target_name=resolved_name,
            matched_count=matched_count,
            actor_scope=actor_scope,
            weekday_days=weekday_days,
            weekend_days=weekend_days,
            weekday_total_views=weekday_total,
            weekend_total_views=weekend_total,
            weekday_daily_avg=round(weekday_total / weekday_days, 2) if weekday_days else 0.0,
            weekend_daily_avg=round(weekend_total / weekend_days, 2) if weekend_days else 0.0,
            items=items,
        )


def _distribution_items(
    viewed_times: Iterable[datetime],
    start_at: datetime,
    end_at: datetime,
    bucket: DistributionBucket,
) -> list[DistributionItem]:
    values = list(viewed_times)
    if bucket == "hour":
        hour_counts = {hour: 0 for hour in range(24)}
        for viewed_at in values:
            hour_counts[viewed_at.hour] += 1
        return [
            DistributionItem(bucket=hour, detail_view_count=hour_counts[hour])
            for hour in range(24)
        ]
    if bucket == "weekday_hour":
        weekday_counts = {
            (weekday, hour): 0 for weekday in range(7) for hour in range(24)
        }
        for viewed_at in values:
            weekday_counts[(viewed_at.weekday(), viewed_at.hour)] += 1
        return [
            DistributionItem(
                bucket=f"{weekday}-{hour:02d}",
                detail_view_count=weekday_counts[(weekday, hour)],
            )
            for weekday in range(7)
            for hour in range(24)
        ]

    first_day = start_at.date()
    last_day = (end_at - timedelta(microseconds=1)).date()
    counts_by_day: dict[date, int] = defaultdict(int)
    for viewed_at in values:
        counts_by_day[viewed_at.date()] += 1
    result = []
    current = first_day
    while current <= last_day:
        result.append(DistributionItem(bucket=current, detail_view_count=counts_by_day[current]))
        current += timedelta(days=1)
    return result
