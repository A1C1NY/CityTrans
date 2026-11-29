"""Unit tests for simulated view events and favorites generation."""

import random
from datetime import datetime

from app.commands.seed_view_events import _generate_favorites


def test_generate_favorites_deduplicates_respects_existing_and_sets_valid_fields() -> None:
    rng = random.Random(42)
    t1 = datetime(2026, 8, 10, 8, 15, 0)
    t2 = datetime(2026, 8, 11, 9, 30, 0)
    view_rows = [
        {"user_id": None, "actor_role": "anonymous", "stop_id": 1, "entry_point": "search", "viewed_at": t1},
        {"user_id": 10, "actor_role": "passenger", "stop_id": 1, "entry_point": "search", "viewed_at": t2},
        {"user_id": 10, "actor_role": "passenger", "stop_id": 1, "entry_point": "search", "viewed_at": t1},
        {"user_id": 10, "actor_role": "passenger", "stop_id": 2, "entry_point": "line_map", "viewed_at": t2},
        {"user_id": 10, "actor_role": "passenger", "stop_id": 3, "entry_point": "direct", "viewed_at": t2},
        {"user_id": 11, "actor_role": "passenger", "stop_id": 2, "entry_point": "search", "viewed_at": t1},
        {"user_id": 99, "actor_role": "admin", "stop_id": 3, "entry_point": "direct", "viewed_at": t1},
    ]
    profiles = {1: "commute", 2: "leisure", 3: "commute"}

    rows = _generate_favorites(
        view_rows,
        target_key="stop_id",
        profiles=profiles,
        passenger_ids=[10, 11],
        favorites_per_user=2,
        rng=rng,
        existing_pairs={(10, 1)},
    )

    pairs = [(r["user_id"], r["stop_id"]) for r in rows]
    assert len(pairs) == len(set(pairs))
    assert (10, 1) not in pairs
    assert all(uid in {10, 11} for uid, _sid in pairs)
    assert all(isinstance(r["created_at"], datetime) for r in rows)


def test_generate_favorites_zero_quota_returns_empty() -> None:
    rng = random.Random(1)
    view_rows = [
        {"user_id": 10, "actor_role": "passenger", "line_id": 5, "entry_point": "search", "viewed_at": datetime(2026, 8, 10, 8, 0)}
    ]
    assert (
        _generate_favorites(
            view_rows,
            target_key="line_id",
            profiles={5: "commute"},
            passenger_ids=[10],
            favorites_per_user=0,
            rng=rng,
        )
        == []
    )
