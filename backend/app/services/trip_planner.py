"""Read-only spatial nearby-stop lookup and transit trip planning services."""

import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from math import cos, pi, radians

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from app.core.line_names import line_group_key
from app.core.service_hours import OperatingStatus, line_operating_status
from app.core.time import now_shanghai
from app.geo.coord import gcj02_to_wgs84, wgs84_to_gcj02
from app.geo.distance import EARTH_RADIUS_M, haversine_meters
from app.geo.grid import grid_key
from app.integrations.amap.parser import normalize_name
from app.models.transit import BusLine, BusLinePathPoint, BusLineStop, BusStop
from app.schemas.transit import (
    CoordinateSystem,
    NearbyStopItem,
    NearbyStopLineBrief,
    NearbyStopsResponse,
    StopItem,
    TripPlanItem,
    TripPlanResponse,
    TripSegment,
    TripSortBy,
    TripStopBrief,
    TripTransfer,
)


def _clean_city(city_code: str | None) -> str | None:
    if city_code is None:
        return None
    stripped = city_code.strip()
    return stripped or None


_RING_SUFFIX_RE = re.compile(
    r"(?:[\s\-·]*[\(（]?(?:内圈|外圈|内环|外环|顺时针|逆时针)[\)）]?)+$"
)


def _is_ring_line(line: BusLine) -> bool:
    if line.loop_flag is True:
        return True
    name = (line.line_name or "").strip()
    return bool(_RING_SUFFIX_RE.search(name))


def _build_physical_line_groups(
    active_lines: list[BusLine],
) -> tuple[dict[int, str], dict[str, str | None]]:
    """Map directional line IDs to canonical physical line keys and shared UI colors."""
    if not active_lines:
        return {}, {}

    parent: dict[int, int] = {line.id: line.id for line in active_lines}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    first_by_group: dict[str, int] = {}
    by_amap_id: dict[str, BusLine] = {}
    for line in active_lines:
        gkey = line_group_key(line.city_code, line.line_name)
        first_id = first_by_group.get(gkey)
        if first_id is None:
            first_by_group[gkey] = line.id
        else:
            union(first_id, line.id)
        if line.amap_line_id:
            by_amap_id[line.amap_line_id] = line

    for line in active_lines:
        if not line.amap_reverse_line_id:
            continue
        rev = by_amap_id.get(line.amap_reverse_line_id)
        if (
            rev is not None
            and rev.id != line.id
            and (line.city_code or "").strip() == (rev.city_code or "").strip()
        ):
            union(line.id, rev.id)

    comp_keys: dict[int, str] = {}
    for line in active_lines:
        root = find(line.id)
        gkey = line_group_key(line.city_code, line.line_name)
        prev = comp_keys.get(root)
        if prev is None or gkey < prev:
            comp_keys[root] = gkey

    phys_by_line: dict[int, str] = {}
    phys_ui_color: dict[str, str | None] = {}
    for line in sorted(active_lines, key=lambda item: item.id):
        pkey = comp_keys[find(line.id)]
        phys_by_line[line.id] = pkey
        clean_color = (line.ui_color or "").strip() or None
        if pkey not in phys_ui_color or (clean_color and not phys_ui_color[pkey]):
            phys_ui_color[pkey] = clean_color
    return phys_by_line, phys_ui_color


@dataclass(frozen=True, slots=True)
class _DirectCandidate:
    line_id: int
    board_stop_id: int
    board_seq: int
    alight_stop_id: int
    alight_seq: int
    ride_stops: int


@dataclass(frozen=True, slots=True)
class _TransferCandidate:
    line1_id: int
    board1_stop_id: int
    board1_seq: int
    alight1_stop_id: int
    alight1_seq: int
    line2_id: int
    board2_stop_id: int
    board2_seq: int
    alight2_stop_id: int
    alight2_seq: int
    walk_distance_m: float
    same_stop: bool
    same_name: bool
    total_ride_stops: int


def _direct_score_key(
    cand: _DirectCandidate, *, is_operating: bool, sort_by: TripSortBy
) -> tuple:
    if sort_by == "min_transfers":
        return (0, 0 if is_operating else 1, cand.ride_stops, 0.0, cand.line_id)
    if sort_by == "min_stops":
        return (cand.ride_stops, 0, 0.0, 0 if is_operating else 1, cand.line_id)
    return (0 if is_operating else 1, 0, float(cand.ride_stops), 0.0, cand.line_id)


def _transfer_compare_key(
    cand: _TransferCandidate, *, all_op: bool, sort_by: TripSortBy
) -> tuple:
    if sort_by == "min_transfers":
        return (
            0 if all_op else 1,
            cand.total_ride_stops,
            cand.walk_distance_m,
            cand.alight1_seq,
            cand.line1_id,
            cand.line2_id,
        )
    if sort_by == "min_stops":
        return (
            cand.total_ride_stops,
            cand.walk_distance_m,
            0 if all_op else 1,
            cand.alight1_seq,
            cand.line1_id,
            cand.line2_id,
        )
    score = cand.total_ride_stops + cand.walk_distance_m / 200.0
    return (
        0 if all_op else 1,
        score,
        cand.walk_distance_m,
        cand.total_ride_stops,
        cand.alight1_seq,
        cand.line1_id,
        cand.line2_id,
    )


def _transfer_score_key(
    cand: _TransferCandidate, *, all_op: bool, sort_by: TripSortBy
) -> tuple:
    if sort_by == "min_transfers":
        return (
            1,
            0 if all_op else 1,
            cand.total_ride_stops,
            cand.walk_distance_m,
            cand.line1_id,
            cand.line2_id,
        )
    if sort_by == "min_stops":
        return (
            cand.total_ride_stops,
            1,
            cand.walk_distance_m,
            0 if all_op else 1,
            cand.line1_id,
            cand.line2_id,
        )
    score = cand.total_ride_stops + cand.walk_distance_m / 200.0
    return (
        0 if all_op else 1,
        1,
        score,
        cand.walk_distance_m,
        cand.line1_id,
        cand.line2_id,
    )


def _dedupe_direct_candidates(
    candidates: list[_DirectCandidate],
    *,
    lines_by_id: dict[int, BusLine],
    phys_by_line: dict[int, str],
    line_stops: dict[int, list[tuple[int, int]]],
    stops_by_id: dict[int, BusStop],
    status_by_line: dict[int, OperatingStatus],
    sort_by: TripSortBy,
) -> list[_DirectCandidate]:
    """Deduplicate identical directional/branch routes and keep opposite ring directions only when balanced."""
    if not candidates:
        return []

    def is_op(cand: _DirectCandidate) -> bool:
        return status_by_line[cand.line_id] != "closed"

    pass_norms_by_line: dict[int, tuple[str, ...]] = {}
    best_by_route: dict[tuple[str, tuple[str, ...]], _DirectCandidate] = {}
    for cand in candidates:
        norms = tuple(
            stops_by_id[sid].normalized_name
            for seq, sid in line_stops[cand.line_id]
            if cand.board_seq <= seq <= cand.alight_seq
        )
        pass_norms_by_line[cand.line_id] = norms
        route_key = (phys_by_line[cand.line_id], norms)
        existing = best_by_route.get(route_key)
        if existing is None or _direct_score_key(
            cand, is_operating=is_op(cand), sort_by=sort_by
        ) < _direct_score_key(
            existing, is_operating=is_op(existing), sort_by=sort_by
        ):
            best_by_route[route_key] = cand

    by_phys: dict[str, list[_DirectCandidate]] = defaultdict(list)
    for cand in best_by_route.values():
        by_phys[phys_by_line[cand.line_id]].append(cand)

    kept: list[_DirectCandidate] = []
    for group in by_phys.values():
        group.sort(
            key=lambda c: _direct_score_key(c, is_operating=is_op(c), sort_by=sort_by)
        )
        best = group[0]
        kept.append(best)
        if len(group) < 2 or not any(
            _is_ring_line(lines_by_id[c.line_id]) for c in group
        ):
            continue
        if best.ride_stops < 2:
            continue

        best_mid = set(pass_norms_by_line[best.line_id][1:-1])
        if not best_mid:
            continue
        max_diff = 0 if best.ride_stops <= 3 else min(4, best.ride_stops // 4)
        best_op = is_op(best)

        for other in group[1:]:
            if best_op and not is_op(other):
                continue
            if not (0 <= other.ride_stops - best.ride_stops <= max_diff):
                continue
            other_mid = set(pass_norms_by_line[other.line_id][1:-1])
            if not other_mid:
                continue
            if len(best_mid & other_mid) * 2 < min(len(best_mid), len(other_mid)):
                kept.append(other)
                break

    return kept


def _squared_dist(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    return (p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2


def _slice_segment_path_wgs84(
    path_points: list[tuple[float, float]],
    pass_stop_coords: list[tuple[float, float]],
    *,
    board_ratio: float = 0.0,
    alight_ratio: float = 1.0,
) -> list[tuple[float, float]]:
    """Slice ordered polyline points between board and alight stops and convert to WGS84."""
    if len(pass_stop_coords) < 2:
        return [gcj02_to_wgs84(lon, lat) for lon, lat in pass_stop_coords]

    board_coord = pass_stop_coords[0]
    alight_coord = pass_stop_coords[-1]
    n = len(path_points)
    if n < 2:
        raw_coords = pass_stop_coords
    else:
        denom = max(1, n - 1)
        idx_a = min(
            range(n),
            key=lambda i: _squared_dist(path_points[i], board_coord)
            + abs(i / denom - board_ratio) * 1e-7,
        )
        if idx_a < n - 1:
            idx_b = min(
                range(idx_a, n),
                key=lambda i: _squared_dist(path_points[i], alight_coord)
                + abs(i / denom - alight_ratio) * 1e-7,
            )
        else:
            idx_b = idx_a
        raw_coords = [board_coord, *path_points[idx_a : idx_b + 1], alight_coord]

    deduped: list[tuple[float, float]] = []
    for lon, lat in raw_coords:
        wgs = gcj02_to_wgs84(lon, lat)
        rounded = (round(wgs[0], 7), round(wgs[1], 7))
        if not deduped or deduped[-1] != rounded:
            deduped.append(rounded)
    return deduped


def _stop_brief(stop: BusStop) -> TripStopBrief:
    wgs_lon, wgs_lat = gcj02_to_wgs84(float(stop.longitude), float(stop.latitude))
    return TripStopBrief(
        id=stop.id,
        stop_name=stop.stop_name,
        longitude=stop.longitude,
        latitude=stop.latitude,
        wgs84=(round(wgs_lon, 7), round(wgs_lat, 7)),
    )


class TripPlannerService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def nearby_stops(
        self,
        longitude: float,
        latitude: float,
        *,
        radius_m: int = 500,
        coordinate_system: CoordinateSystem = "WGS84",
        city_code: str | None = None,
        limit: int = 30,
    ) -> NearbyStopsResponse:
        if coordinate_system == "WGS84":
            wgs_lon, wgs_lat = longitude, latitude
            gcj_lon, gcj_lat = wgs84_to_gcj02(longitude, latitude)
        else:
            gcj_lon, gcj_lat = longitude, latitude
            wgs_lon, wgs_lat = gcj02_to_wgs84(longitude, latitude)

        meters_per_deg_lat = pi * EARTH_RADIUS_M / 180.0
        cos_lat = max(0.1, cos(radians(gcj_lat)))
        lat_delta = (radius_m * 1.05) / meters_per_deg_lat
        lon_delta = (radius_m * 1.05) / (meters_per_deg_lat * cos_lat)

        min_lon = Decimal(f"{max(-180.0, gcj_lon - lon_delta):.7f}")
        max_lon = Decimal(f"{min(180.0, gcj_lon + lon_delta):.7f}")
        min_lat = Decimal(f"{max(-90.0, gcj_lat - lat_delta):.7f}")
        max_lat = Decimal(f"{min(90.0, gcj_lat + lat_delta):.7f}")

        conditions: list[ColumnElement[bool]] = [
            BusStop.is_active.is_(True),
            BusStop.longitude.between(min_lon, max_lon),
            BusStop.latitude.between(min_lat, max_lat),
        ]
        clean_city = _clean_city(city_code)
        if clean_city is not None:
            conditions.append(BusStop.city_code == clean_city)

        candidates = list(self.session.scalars(select(BusStop).where(*conditions)))
        matches: list[tuple[float, BusStop]] = []
        for stop in candidates:
            dist_m = haversine_meters(gcj_lon, gcj_lat, float(stop.longitude), float(stop.latitude))
            if dist_m <= radius_m:
                matches.append((round(dist_m, 1), stop))

        matches.sort(key=lambda pair: (pair[0], pair[1].id))
        total_stops = len(matches)
        center_wgs84 = (round(wgs_lon, 7), round(wgs_lat, 7))
        center_gcj02 = (round(gcj_lon, 7), round(gcj_lat, 7))

        if not matches:
            return NearbyStopsResponse(
                center_wgs84=center_wgs84,
                center_gcj02=center_gcj02,
                radius_m=radius_m,
                total_stops=0,
                distinct_line_count=0,
                items=[],
            )

        match_stop_ids = [stop.id for _dist, stop in matches]
        line_rows = self.session.execute(
            select(BusLineStop.stop_id, BusLine)
            .join(BusLine, BusLine.id == BusLineStop.line_id)
            .where(BusLineStop.stop_id.in_(match_stop_ids), BusLine.is_active.is_(True))
            .distinct()
            .order_by(BusLine.line_name, BusLine.id)
        )

        lines_by_stop: dict[int, list[BusLine]] = defaultdict(list)
        seen_by_stop: dict[int, set[int]] = defaultdict(set)
        all_physical_keys: set[str] = set()
        for stop_id, line in line_rows:
            sid = int(stop_id)
            all_physical_keys.add(line_group_key(line.city_code, line.line_name))
            if line.id not in seen_by_stop[sid]:
                seen_by_stop[sid].add(line.id)
                lines_by_stop[sid].append(line)

        items: list[NearbyStopItem] = []
        for dist_m, stop in matches[:limit]:
            stop_lines = lines_by_stop.get(stop.id, [])
            physical_keys = {
                line_group_key(line.city_code, line.line_name) for line in stop_lines
            }
            items.append(
                NearbyStopItem(
                    stop=StopItem.model_validate(stop),
                    distance_m=dist_m,
                    line_count=len(stop_lines),
                    physical_line_count=len(physical_keys),
                    lines=[
                        NearbyStopLineBrief(
                            id=line.id,
                            line_name=line.line_name,
                            amap_name=line.amap_name,
                            amap_type=line.amap_type,
                            start_stop_name=line.start_stop_name,
                            end_stop_name=line.end_stop_name,
                            ui_color=line.ui_color,
                        )
                        for line in stop_lines
                    ],
                )
            )

        return NearbyStopsResponse(
            center_wgs84=center_wgs84,
            center_gcj02=center_gcj02,
            radius_m=radius_m,
            total_stops=total_stops,
            distinct_line_count=len(all_physical_keys),
            items=items,
        )

    def plan_trip(
        self,
        origin: str,
        destination: str,
        *,
        city_code: str = "021",
        origin_stop_id: int | None = None,
        destination_stop_id: int | None = None,
        max_walk_m: int = 250,
        sort_by: TripSortBy = "recommended",
        limit: int = 15,
    ) -> TripPlanResponse:
        clean_city = _clean_city(city_code) or "021"
        active_lines = list(
            self.session.scalars(
                select(BusLine).where(
                    BusLine.is_active.is_(True),
                    BusLine.city_code == clean_city,
                )
            )
        )
        lines_by_id: dict[int, BusLine] = {line.id: line for line in active_lines}
        if not lines_by_id:
            return TripPlanResponse(
                origin_query=origin,
                destination_query=destination,
                city_code=clean_city,
                total_plans=0,
                items=[],
            )

        phys_by_line, phys_ui_color = _build_physical_line_groups(active_lines)
        current_time = now_shanghai().time()
        status_by_line: dict[int, OperatingStatus] = {
            lid: line_operating_status(
                line.first_departure_time, line.last_departure_time, current_time
            )
            for lid, line in lines_by_id.items()
        }

        ls_rows = self.session.execute(
            select(BusLineStop.line_id, BusLineStop.sequence_no, BusStop)
            .join(BusStop, BusStop.id == BusLineStop.stop_id)
            .where(
                BusLineStop.line_id.in_(list(lines_by_id)),
                BusStop.is_active.is_(True),
            )
            .order_by(BusLineStop.line_id, BusLineStop.sequence_no)
        )

        stops_by_id: dict[int, BusStop] = {}
        line_stops: dict[int, list[tuple[int, int]]] = defaultdict(list)
        stop_lines: dict[int, list[tuple[int, int]]] = defaultdict(list)
        stops_by_norm: dict[str, list[int]] = defaultdict(list)

        for line_id_raw, seq_no_raw, stop in ls_rows:
            lid = int(line_id_raw)
            seq = int(seq_no_raw)
            sid = stop.id
            if sid not in stops_by_id:
                stops_by_id[sid] = stop
                stops_by_norm[stop.normalized_name].append(sid)
            line_stops[lid].append((seq, sid))
            stop_lines[sid].append((lid, seq))

        def resolve_terminals(query: str, explicit_id: int | None) -> list[BusStop]:
            if explicit_id is not None:
                explicit_stop = stops_by_id.get(explicit_id)
                if explicit_stop is not None:
                    return [explicit_stop]
            norm_q = normalize_name(query)
            if not norm_q:
                return []
            tier1 = [
                stop
                for stop in stops_by_id.values()
                if stop.normalized_name == norm_q
                or stop.normalized_name.startswith(f"{norm_q}(")
            ]
            matched = tier1 if tier1 else [
                stop for stop in stops_by_id.values() if norm_q in stop.normalized_name
            ]
            matched.sort(
                key=lambda s: (0 if s.normalized_name == norm_q else 1, len(s.normalized_name), s.id)
            )
            return matched[:25]

        origin_stops = resolve_terminals(origin, origin_stop_id)
        dest_stops = resolve_terminals(destination, destination_stop_id)
        origin_briefs = [_stop_brief(s) for s in origin_stops]
        dest_briefs = [_stop_brief(s) for s in dest_stops]

        if not origin_stops or not dest_stops:
            return TripPlanResponse(
                origin_query=origin,
                destination_query=destination,
                city_code=clean_city,
                matched_origin_stops=origin_briefs,
                matched_destination_stops=dest_briefs,
                total_plans=0,
                items=[],
            )

        origin_ids = {s.id for s in origin_stops}
        dest_ids = {s.id for s in dest_stops}

        # 1) Direct connections: same line, seq_a < seq_b
        origin_pos_by_line: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for sid in origin_ids:
            for lid, seq in stop_lines.get(sid, ()):
                origin_pos_by_line[lid].append((seq, sid))

        dest_pos_by_line: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for sid in dest_ids:
            for lid, seq in stop_lines.get(sid, ()):
                dest_pos_by_line[lid].append((seq, sid))

        direct_by_line: dict[int, _DirectCandidate] = {}
        for lid, orig_list in origin_pos_by_line.items():
            dest_list = dest_pos_by_line.get(lid)
            if not dest_list:
                continue
            best: _DirectCandidate | None = None
            best_tie: tuple[int, int, int, int] | None = None
            for seq_a, stop_a in orig_list:
                for seq_b, stop_b in dest_list:
                    if seq_a < seq_b and stop_a != stop_b:
                        ride = seq_b - seq_a
                        tie = (ride, seq_a, stop_a, stop_b)
                        if best_tie is None or tie < best_tie:
                            best_tie = tie
                            best = _DirectCandidate(
                                line_id=lid,
                                board_stop_id=stop_a,
                                board_seq=seq_a,
                                alight_stop_id=stop_b,
                                alight_seq=seq_b,
                                ride_stops=ride,
                            )
            if best is not None:
                direct_by_line[lid] = best

        direct_candidates = _dedupe_direct_candidates(
            list(direct_by_line.values()),
            lines_by_id=lines_by_id,
            phys_by_line=phys_by_line,
            line_stops=line_stops,
            stops_by_id=stops_by_id,
            status_by_line=status_by_line,
            sort_by=sort_by,
        )
        min_direct_stops_by_phys: dict[str, int] = {}
        for dc in direct_candidates:
            pkey = phys_by_line[dc.line_id]
            prev = min_direct_stops_by_phys.get(pkey)
            if prev is None or dc.ride_stops < prev:
                min_direct_stops_by_phys[pkey] = dc.ride_stops

        # 2) Build spatial grid index for walking & same-name 1-transfer connections
        transfer_neighbors: dict[int, list[tuple[int, float, bool, bool]]] = {}
        if stops_by_id:
            ref_lat = sum(float(s.latitude) for s in stops_by_id.values()) / len(stops_by_id)
        else:
            ref_lat = 31.23
        cell_size_m = max(max_walk_m, 100)
        grid_buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
        stop_grid_coords: dict[int, tuple[float, float]] = {}
        for sid, stop in stops_by_id.items():
            lon_f, lat_f = float(stop.longitude), float(stop.latitude)
            stop_grid_coords[sid] = (lon_f, lat_f)
            gkey = grid_key(lon_f, lat_f, cell_size_m, ref_lat)
            grid_buckets[gkey].append(sid)

        def neighbors_for(stop_x_id: int) -> list[tuple[int, float, bool, bool]]:
            cached = transfer_neighbors.get(stop_x_id)
            if cached is not None:
                return cached
            stop_x = stops_by_id[stop_x_id]
            lon_x, lat_x = stop_grid_coords[stop_x_id]
            results: dict[int, tuple[float, bool, bool]] = {stop_x_id: (0.0, True, True)}

            same_name_limit = max(max_walk_m, 400)
            for sid_y in stops_by_norm.get(stop_x.normalized_name, ()):
                if sid_y == stop_x_id:
                    continue
                lon_y, lat_y = stop_grid_coords[sid_y]
                dist_m = round(haversine_meters(lon_x, lat_x, lon_y, lat_y), 1)
                if dist_m <= same_name_limit:
                    results[sid_y] = (dist_m, False, True)

            if max_walk_m > 0:
                gx, gy = grid_key(lon_x, lat_x, cell_size_m, ref_lat)
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        for sid_y in grid_buckets.get((gx + dx, gy + dy), ()):
                            if sid_y in results:
                                continue
                            lon_y, lat_y = stop_grid_coords[sid_y]
                            dist_m = round(haversine_meters(lon_x, lat_x, lon_y, lat_y), 1)
                            if dist_m <= max_walk_m:
                                is_same_name = (
                                    stops_by_id[sid_y].normalized_name == stop_x.normalized_name
                                )
                                results[sid_y] = (dist_m, False, is_same_name)

            packed = [(sid_y, vals[0], vals[1], vals[2]) for sid_y, vals in results.items()]
            transfer_neighbors[stop_x_id] = packed
            return packed

        best_transfer_by_phys_pair: dict[
            tuple[str, str], tuple[tuple, _TransferCandidate, bool]
        ] = {}
        for line1_id, orig_list in origin_pos_by_line.items():
            phys1 = phys_by_line[line1_id]
            stops_on_1 = line_stops[line1_id]
            for seq_x, stop_x in stops_on_1:
                if stop_x in dest_ids:
                    continue
                valid_origs = [
                    (seq_a, stop_a)
                    for seq_a, stop_a in orig_list
                    if seq_a < seq_x and stop_a != stop_x
                ]
                if not valid_origs:
                    continue
                board1_seq, board1_stop_id = max(
                    valid_origs, key=lambda pair: (pair[0], -pair[1])
                )
                ride1 = seq_x - board1_seq
                for stop_y, walk_m, same_stop, same_name in neighbors_for(stop_x):
                    if stop_y in dest_ids:
                        continue
                    for line2_id, board2_seq in stop_lines.get(stop_y, ()):
                        phys2 = phys_by_line[line2_id]
                        if phys2 == phys1:
                            continue
                        dest_list = dest_pos_by_line.get(line2_id)
                        if not dest_list:
                            continue
                        valid_dests = [
                            (seq_b, stop_b)
                            for seq_b, stop_b in dest_list
                            if seq_b > board2_seq and stop_b != stop_y
                        ]
                        if not valid_dests:
                            continue
                        alight2_seq, alight2_stop_id = min(
                            valid_dests, key=lambda pair: (pair[0], pair[1])
                        )
                        total_ride = ride1 + (alight2_seq - board2_seq)

                        # Suppress pointless transfer when either physical line goes direct with <= stops
                        direct1 = min_direct_stops_by_phys.get(phys1)
                        direct2 = min_direct_stops_by_phys.get(phys2)
                        if (direct1 is not None and direct1 <= total_ride) or (
                            direct2 is not None and direct2 <= total_ride
                        ):
                            continue

                        pair_key = (phys1, phys2)
                        all_op = (
                            status_by_line[line1_id] != "closed"
                            and status_by_line[line2_id] != "closed"
                        )
                        candidate = _TransferCandidate(
                            line1_id=line1_id,
                            board1_stop_id=board1_stop_id,
                            board1_seq=board1_seq,
                            alight1_stop_id=stop_x,
                            alight1_seq=seq_x,
                            line2_id=line2_id,
                            board2_stop_id=stop_y,
                            board2_seq=board2_seq,
                            alight2_stop_id=alight2_stop_id,
                            alight2_seq=alight2_seq,
                            walk_distance_m=walk_m,
                            same_stop=same_stop,
                            same_name=same_name,
                            total_ride_stops=total_ride,
                        )
                        cand_cmp = _transfer_compare_key(
                            candidate, all_op=all_op, sort_by=sort_by
                        )
                        existing = best_transfer_by_phys_pair.get(pair_key)
                        if existing is None or cand_cmp < existing[0]:
                            best_transfer_by_phys_pair[pair_key] = (
                                cand_cmp,
                                candidate,
                                all_op,
                            )

        # 3) Score & sort plans before hydrating heavy path points
        scored: list[tuple[tuple, _DirectCandidate | _TransferCandidate, bool]] = []
        for direct_cand in direct_candidates:
            all_op = status_by_line[direct_cand.line_id] != "closed"
            key = _direct_score_key(direct_cand, is_operating=all_op, sort_by=sort_by)
            scored.append((key, direct_cand, all_op))

        for _cmp, transfer_cand, all_op in best_transfer_by_phys_pair.values():
            key = _transfer_score_key(transfer_cand, all_op=all_op, sort_by=sort_by)
            scored.append((key, transfer_cand, all_op))

        scored.sort(key=lambda entry: entry[0])
        total_plans = len(scored)
        top_entries = scored[:limit]
        if not top_entries:
            return TripPlanResponse(
                origin_query=origin,
                destination_query=destination,
                city_code=clean_city,
                matched_origin_stops=origin_briefs,
                matched_destination_stops=dest_briefs,
                total_plans=0,
                items=[],
            )

        # 4) Hydrate polylines only for lines present in top returned plans
        used_line_ids: set[int] = set()
        for _k, plan_cand, _op in top_entries:
            if isinstance(plan_cand, _DirectCandidate):
                used_line_ids.add(plan_cand.line_id)
            else:
                used_line_ids.add(plan_cand.line1_id)
                used_line_ids.add(plan_cand.line2_id)

        paths_by_line: dict[int, list[tuple[float, float]]] = defaultdict(list)
        if used_line_ids:
            path_rows = self.session.execute(
                select(
                    BusLinePathPoint.line_id,
                    BusLinePathPoint.longitude,
                    BusLinePathPoint.latitude,
                )
                .where(BusLinePathPoint.line_id.in_(list(used_line_ids)))
                .order_by(BusLinePathPoint.line_id, BusLinePathPoint.sequence_no)
            )
            for lid, lon, lat in path_rows:
                paths_by_line[int(lid)].append((float(lon), float(lat)))

        brief_cache: dict[int, TripStopBrief] = {}

        def get_brief(stop_id: int) -> TripStopBrief:
            cached = brief_cache.get(stop_id)
            if cached is None:
                cached = _stop_brief(stops_by_id[stop_id])
                brief_cache[stop_id] = cached
            return cached

        def build_segment(
            line_id: int,
            board_stop_id: int,
            board_seq: int,
            alight_stop_id: int,
            alight_seq: int,
        ) -> TripSegment:
            line = lines_by_id[line_id]
            seg_stops = [
                sid for seq, sid in line_stops[line_id] if board_seq <= seq <= alight_seq
            ]
            pass_briefs = [get_brief(sid) for sid in seg_stops]
            pass_coords = [
                (float(stops_by_id[sid].longitude), float(stops_by_id[sid].latitude))
                for sid in seg_stops
            ]
            total_line_stops = max(1, len(line_stops[line_id]) - 1)
            path_wgs84 = _slice_segment_path_wgs84(
                paths_by_line.get(line_id, []),
                pass_coords,
                board_ratio=(board_seq - 1) / total_line_stops,
                alight_ratio=(alight_seq - 1) / total_line_stops,
            )
            ui_color = (line.ui_color or "").strip() or phys_ui_color.get(
                phys_by_line[line_id]
            )
            return TripSegment(
                line_id=line.id,
                line_name=line.line_name,
                amap_name=line.amap_name,
                amap_type=line.amap_type,
                ui_color=ui_color,
                operating_status=status_by_line[line_id],
                first_departure_time=line.first_departure_time,
                last_departure_time=line.last_departure_time,
                basic_price=line.basic_price,
                total_price=line.total_price,
                board_stop=get_brief(board_stop_id),
                alight_stop=get_brief(alight_stop_id),
                board_sequence_no=board_seq,
                alight_sequence_no=alight_seq,
                ride_stop_count=alight_seq - board_seq,
                pass_stops=pass_briefs,
                path_wgs84=path_wgs84,
            )

        plan_items: list[TripPlanItem] = []
        for _k, plan_cand, all_op in top_entries:
            if isinstance(plan_cand, _DirectCandidate):
                seg = build_segment(
                    plan_cand.line_id,
                    plan_cand.board_stop_id,
                    plan_cand.board_seq,
                    plan_cand.alight_stop_id,
                    plan_cand.alight_seq,
                )
                fare = seg.basic_price
                plan_items.append(
                    TripPlanItem(
                        plan_id=f"direct-{plan_cand.line_id}-{plan_cand.board_stop_id}-{plan_cand.alight_stop_id}",
                        transfer_count=0,
                        total_ride_stops=plan_cand.ride_stops,
                        total_walk_m=0.0,
                        estimated_fare=fare,
                        all_operating=all_op,
                        segments=[seg],
                        transfer=None,
                    )
                )
            else:
                seg1 = build_segment(
                    plan_cand.line1_id,
                    plan_cand.board1_stop_id,
                    plan_cand.board1_seq,
                    plan_cand.alight1_stop_id,
                    plan_cand.alight1_seq,
                )
                seg2 = build_segment(
                    plan_cand.line2_id,
                    plan_cand.board2_stop_id,
                    plan_cand.board2_seq,
                    plan_cand.alight2_stop_id,
                    plan_cand.alight2_seq,
                )
                if seg1.basic_price is not None and seg2.basic_price is not None:
                    fare = seg1.basic_price + seg2.basic_price
                else:
                    fare = None
                plan_items.append(
                    TripPlanItem(
                        plan_id=(
                            f"xfer-{plan_cand.line1_id}-{plan_cand.alight1_stop_id}"
                            f"-{plan_cand.line2_id}-{plan_cand.board2_stop_id}"
                        ),
                        transfer_count=1,
                        total_ride_stops=plan_cand.total_ride_stops,
                        total_walk_m=plan_cand.walk_distance_m,
                        estimated_fare=fare,
                        all_operating=all_op,
                        segments=[seg1, seg2],
                        transfer=TripTransfer(
                            from_stop=get_brief(plan_cand.alight1_stop_id),
                            to_stop=get_brief(plan_cand.board2_stop_id),
                            walk_distance_m=plan_cand.walk_distance_m,
                            same_stop=plan_cand.same_stop,
                            same_name=plan_cand.same_name,
                        ),
                    )
                )

        return TripPlanResponse(
            origin_query=origin,
            destination_query=destination,
            city_code=clean_city,
            matched_origin_stops=origin_briefs,
            matched_destination_stops=dest_briefs,
            total_plans=total_plans,
            items=plan_items,
        )
