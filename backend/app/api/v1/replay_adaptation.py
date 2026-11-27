from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_roles
from app.core.security import UserRole
from app.db.base import get_db
from app.models.entities import AdaptationJob, ModelVersion, ReplaySample, SystemSetting, User
from app.schemas.api import AdaptationStartRequest
from app.services.adaptation.service import run_continual_adaptation
from app.services.audit import record_audit_event
from app.services.replay.buffer import DEFAULT_CAPACITY, clear_replay_buffer, get_replay_stats

router = APIRouter(tags=["Replay Buffer & Adaptation"])


def _serialize_job(j: AdaptationJob) -> dict:
    return {
        "id": j.id,
        "drift_event_id": j.drift_event_id,
        "base_model_id": j.base_model_id,
        "candidate_model_id": j.candidate_model_id,
        "trigger_mode": j.trigger_mode,
        "status": j.status,
        "replay_samples_used": j.replay_samples_used,
        "recent_samples_used": j.recent_samples_used,
        "sampling_strategy": j.sampling_strategy,
        "comparison_metrics": j.comparison_metrics,
        "logs": j.logs,
        "created_at": j.created_at.isoformat(),
        "finished_at": j.finished_at.isoformat() if j.finished_at else None,
    }


@router.get("/replay-buffer/stats")
def replay_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    setting = db.query(SystemSetting).filter(SystemSetting.key == "replay_capacity").first()
    cap = DEFAULT_CAPACITY
    if setting and isinstance(setting.value, dict) and "capacity" in setting.value:
        cap = int(setting.value["capacity"])
    return get_replay_stats(db, capacity=cap)


@router.get("/replay-buffer/samples")
def replay_samples(
    retention_group: Optional[str] = None,
    limit: int = 100,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ReplaySample)
    if retention_group:
        q = q.filter(ReplaySample.retention_group == retention_group)
    rows = q.order_by(ReplaySample.created_at.desc()).limit(min(limit, 300)).all()
    return [
        {
            "id": r.id,
            "device_id": r.device_id,
            "dataset_version_id": r.dataset_version_id,
            "model_version_id": r.model_version_id,
            "drift_event_id": r.drift_event_id,
            "timestamp": r.timestamp.isoformat(),
            "target_value": r.target_value,
            "window_shape": [len(r.feature_window), len(r.feature_window[0])] if r.feature_window else [0, 0],
            "retention_group": r.retention_group,
            "priority_score": r.priority_score,
            "is_simulated": r.is_simulated,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/replay-buffer/clear")
def reset_replay_buffer(
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    deleted = clear_replay_buffer(db)
    record_audit_event(
        db,
        actor=current_user,
        action="replay_buffer.cleared",
        target_type="replay_buffer",
        details={"deleted_samples": deleted},
    )
    db.commit()
    return {"cleared": True, "deleted_samples": deleted}


@router.post("/adaptation/start")
def start_adaptation(
    payload: AdaptationStartRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    base_model = None
    if payload.base_model_id:
        base_model = db.query(ModelVersion).filter(ModelVersion.id == payload.base_model_id).first()
    if base_model is None:
        base_model = (
            db.query(ModelVersion)
            .filter(ModelVersion.status == "deployed")
            .order_by(ModelVersion.deployed_at.desc())
            .first()
        )
    if base_model is None:
        base_model = db.query(ModelVersion).order_by(ModelVersion.created_at.desc()).first()
    if base_model is None:
        raise HTTPException(status_code=400, detail="No base TCN model exists to adapt from.")

    try:
        job = run_continual_adaptation(
            db,
            base_model=base_model,
            actor=current_user,
            drift_event_id=payload.drift_event_id,
            device_id=payload.device_id,
            trigger_mode="policy_triggered" if payload.drift_event_id else "manual",
            sampling_strategy=payload.sampling_strategy,
            epochs=payload.epochs,
            learning_rate=payload.learning_rate,
            random_seed=payload.random_seed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return _serialize_job(job)


@router.get("/adaptation/jobs")
def list_adaptation_jobs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jobs = db.query(AdaptationJob).order_by(AdaptationJob.created_at.desc()).limit(100).all()
    return [_serialize_job(j) for j in jobs]


@router.get("/adaptation/jobs/{job_id}")
def get_adaptation_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    j = db.query(AdaptationJob).filter(AdaptationJob.id == job_id).first()
    if not j:
        raise HTTPException(status_code=404, detail="Adaptation job not found")
    return _serialize_job(j)
