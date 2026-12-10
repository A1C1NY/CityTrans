"""Station-to-station direct and 1-transfer trip planning endpoints."""

from fastapi import APIRouter, HTTPException, Query

from app.api.dependencies import SessionDep
from app.schemas.transit import TripPlanResponse, TripSortBy
from app.services.trip_planner import TripPlannerService

router = APIRouter(prefix="/trip", tags=["trip"])


@router.get("/plan", response_model=TripPlanResponse)
def plan_trip(
    session: SessionDep,
    origin: str = Query(min_length=1, max_length=150),
    destination: str = Query(min_length=1, max_length=150),
    city_code: str = Query(default="021", pattern=r"^[0-9]{3,6}$"),
    origin_stop_id: int | None = Query(default=None, ge=1),
    destination_stop_id: int | None = Query(default=None, ge=1),
    max_walk_m: int = Query(default=250, ge=0, le=1000),
    sort_by: TripSortBy = "recommended",
    limit: int = Query(default=15, ge=1, le=50),
) -> TripPlanResponse:
    if not origin.strip() or not destination.strip():
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_REQUEST", "message": "起点和终点不能为空"},
        )
    return TripPlannerService(session).plan_trip(
        origin,
        destination,
        city_code=city_code,
        origin_stop_id=origin_stop_id,
        destination_stop_id=destination_stop_id,
        max_walk_m=max_walk_m,
        sort_by=sort_by,
        limit=limit,
    )
