from __future__ import annotations

from datetime import datetime, timezone
import random
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.entities import ReplaySample


DEFAULT_CAPACITY = 500
HISTORICAL_FRACTION = 0.5


def get_replay_stats(db: Session, capacity: int = DEFAULT_CAPACITY) -> Dict[str, Any]:
    total = db.query(func.count(ReplaySample.id)).scalar() or 0
    historical = (
        db.query(func.count(ReplaySample.id))
        .filter(ReplaySample.retention_group == "historical")
        .scalar()
        or 0
    )
    recent = (
        db.query(func.count(ReplaySample.id))
        .filter(ReplaySample.retention_group == "recent")
        .scalar()
        or 0
    )
    simulated = (
        db.query(func.count(ReplaySample.id))
        .filter(ReplaySample.is_simulated.is_(True))
        .scalar()
        or 0
    )
    return {
        "capacity": capacity,
        "total_samples": int(total),
        "historical_samples": int(historical),
        "recent_samples": int(recent),
        "simulated_samples": int(simulated),
        "occupancy_pct": round((total / max(capacity, 1)) * 100.0, 2),
        "retention_policy": "stratified_reservoir",
    }


def add_replay_sample(
    db: Session,
    *,
    feature_window: List[List[float]],
    target_value: float,
    device_id: Optional[str] = None,
    dataset_version_id: Optional[str] = None,
    model_version_id: Optional[str] = None,
    drift_event_id: Optional[str] = None,
    timestamp: Optional[datetime] = None,
    retention_group: str = "recent",
    priority_score: float = 1.0,
    is_simulated: bool = False,
    capacity: int = DEFAULT_CAPACITY,
) -> ReplaySample:
    sample = ReplaySample(
        device_id=device_id,
        dataset_version_id=dataset_version_id,
        model_version_id=model_version_id,
        drift_event_id=drift_event_id,
        timestamp=timestamp or datetime.now(timezone.utc),
        feature_window=feature_window,
        target_value=float(target_value),
        retention_group=retention_group,
        priority_score=float(priority_score),
        is_simulated=is_simulated,
    )
    db.add(sample)
    db.flush()
    enforce_capacity(db, capacity=capacity)
    return sample


def enforce_capacity(db: Session, capacity: int = DEFAULT_CAPACITY) -> int:
    total = db.query(func.count(ReplaySample.id)).scalar() or 0
    if total <= capacity:
        return 0

    excess = total - capacity
    historical_target = int(capacity * HISTORICAL_FRACTION)
    recent_count = (
        db.query(func.count(ReplaySample.id))
        .filter(ReplaySample.retention_group == "recent")
        .scalar()
        or 0
    )
    hist_count = total - recent_count

    evicted = 0
    # Prefer evicting oldest 'recent' samples first so historical anchor knowledge is retained
    if recent_count > max(1, capacity - historical_target):
        to_remove_recent = min(excess, recent_count - max(1, capacity - historical_target))
        if to_remove_recent > 0:
            oldest_recent = (
                db.query(ReplaySample)
                .filter(ReplaySample.retention_group == "recent")
                .order_by(ReplaySample.created_at.asc())
                .limit(to_remove_recent)
                .all()
            )
            for row in oldest_recent:
                db.delete(row)
                evicted += 1

    remaining_excess = excess - evicted
    if remaining_excess > 0:
        oldest_any = (
            db.query(ReplaySample)
            .order_by(ReplaySample.created_at.asc())
            .limit(remaining_excess)
            .all()
        )
        for row in oldest_any:
            db.delete(row)
            evicted += 1
    db.flush()
    return evicted


def sample_for_adaptation(
    db: Session,
    *,
    max_historical: int = 150,
    max_recent: int = 150,
    strategy: str = "reservoir_stratified",
    seed: int = 42,
    expected_shape: Optional[Tuple[int, int]] = None,
) -> Tuple[np.ndarray, np.ndarray, int, int]:
    rng = random.Random(seed)
    hist_rows = (
        db.query(ReplaySample)
        .filter(ReplaySample.retention_group == "historical")
        .order_by(ReplaySample.created_at.desc())
        .limit(max_historical * 3)
        .all()
    )
    recent_rows = (
        db.query(ReplaySample)
        .filter(ReplaySample.retention_group == "recent")
        .order_by(ReplaySample.created_at.desc())
        .limit(max_recent * 3)
        .all()
    )

    if strategy == "recency_weighted":
        selected_hist = hist_rows[: max_historical // 2]
        selected_recent = recent_rows[: max_recent]
    else:
        selected_hist = rng.sample(hist_rows, min(len(hist_rows), max_historical)) if hist_rows else []
        selected_recent = recent_rows[:max_recent] if len(recent_rows) <= max_recent else rng.sample(recent_rows, max_recent)

    xs, ys = [], []
    hist_used = 0
    recent_used = 0

    for row in selected_hist:
        arr = np.array(row.feature_window, dtype=np.float32)
        if expected_shape and tuple(arr.shape) != expected_shape:
            continue
        xs.append(arr)
        ys.append(float(row.target_value))
        hist_used += 1

    for row in selected_recent:
        arr = np.array(row.feature_window, dtype=np.float32)
        if expected_shape and tuple(arr.shape) != expected_shape:
            continue
        xs.append(arr)
        ys.append(float(row.target_value))
        recent_used += 1

    if not xs:
        return np.empty((0, 0, 0), dtype=np.float32), np.empty((0,), dtype=np.float32), 0, 0

    return np.stack(xs), np.array(ys, dtype=np.float32), hist_used, recent_used


def clear_replay_buffer(db: Session) -> int:
    deleted = db.query(ReplaySample).delete()
    db.flush()
    return int(deleted)
