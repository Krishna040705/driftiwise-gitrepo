from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_roles
from app.core.security import UserRole
from app.db.base import get_db
from app.models.entities import DriftDetectorConfig, DriftEvent, TelemetryRecord, User
from app.schemas.api import DriftConfigUpdate
from app.services.audit import record_audit_event
from app.services.ingestion.telemetry import get_detector_snapshot, reset_device_detector

router = APIRouter(prefix="/drift", tags=["Drift Detection"])


def _serialize_event(ev: DriftEvent) -> dict:
    return {
        "id": ev.id,
        "device_id": ev.device_id,
        "model_version_id": ev.model_version_id,
        "detector_variant": ev.detector_variant,
        "event_type": ev.event_type,
        "status": ev.status,
        "is_simulated": ev.is_simulated,
        "scenario_name": ev.scenario_name,
        "error_value": ev.error_value,
        "error_rate_indicator": ev.error_rate_indicator,
        "threshold_used": ev.threshold_used,
        "sample_index": ev.sample_index,
        "detection_delay_samples": ev.detection_delay_samples,
        "evidence": ev.evidence,
        "acknowledged_by": ev.acknowledged_by,
        "acknowledged_at": ev.acknowledged_at.isoformat() if ev.acknowledged_at else None,
        "detected_at": ev.detected_at.isoformat(),
    }


@router.get("/status")
def get_drift_status(
    device_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cfg = db.query(DriftDetectorConfig).filter(DriftDetectorConfig.is_active.is_(True)).first()
    snap = get_detector_snapshot(device_id)

    err_query = db.query(TelemetryRecord).filter(TelemetryRecord.prediction_error.isnot(None))
    if device_id:
        err_query = err_query.filter(TelemetryRecord.device_id == device_id)
    err_rows = err_query.order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc()).limit(100).all()
    err_rows.reverse()

    events = db.query(DriftEvent).order_by(DriftEvent.detected_at.desc()).limit(10).all()
    return {
        "detector": {
            "variant": cfg.variant if cfg else "HDDM_A",
            "name": cfg.name if cfg else "HDDM-A Primary Monitor",
            "drift_confidence": cfg.drift_confidence if cfg else 0.001,
            "warning_confidence": cfg.warning_confidence if cfg else 0.005,
            "two_sided_test": cfg.two_sided_test if cfg else False,
            "error_threshold": cfg.error_threshold if cfg else 1.5,
            "calibration_source": cfg.calibration_source if cfg else "validation_percentile_90",
            "auto_trigger_adaptation": cfg.auto_trigger_adaptation if cfg else False,
        },
        "runtime": snap,
        "error_stream": [
            {
                "id": r.id,
                "timestamp": r.timestamp.isoformat(),
                "device_id": r.device_id,
                "actual": r.actual_value,
                "predicted": r.predicted_value,
                "error": r.prediction_error,
                "drift_status": r.drift_status,
                "is_simulated": r.is_simulated,
            }
            for r in err_rows
        ],
        "recent_events": [_serialize_event(e) for e in events],
    }


@router.get("/events")
def list_drift_events(
    event_type: Optional[str] = None,
    status: Optional[str] = None,
    device_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(DriftEvent)
    if event_type:
        q = q.filter(DriftEvent.event_type == event_type)
    if status:
        q = q.filter(DriftEvent.status == status)
    if device_id:
        q = q.filter(DriftEvent.device_id == device_id)
    events = q.order_by(DriftEvent.detected_at.desc()).limit(200).all()
    return [_serialize_event(e) for e in events]


@router.get("/events/{event_id}")
def get_drift_event(
    event_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.query(DriftEvent).filter(DriftEvent.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Drift event not found")
    return _serialize_event(ev)


@router.post("/events/{event_id}/acknowledge")
def acknowledge_drift_event(
    event_id: str,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER, UserRole.REVIEWER, UserRole.DEVICE_OPERATOR)),
    db: Session = Depends(get_db),
):
    ev = db.query(DriftEvent).filter(DriftEvent.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Drift event not found")
    ev.status = "acknowledged"
    ev.acknowledged_by = current_user.id
    ev.acknowledged_at = datetime.now(timezone.utc)
    record_audit_event(
        db,
        actor=current_user,
        action="drift.event_acknowledged",
        target_type="drift_event",
        target_id=ev.id,
        details={"event_type": ev.event_type},
    )
    db.commit()
    db.refresh(ev)
    return _serialize_event(ev)


@router.patch("/config")
def update_drift_config(
    payload: DriftConfigUpdate,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    cfg = db.query(DriftDetectorConfig).filter(DriftDetectorConfig.is_active.is_(True)).first()
    if not cfg:
        cfg = DriftDetectorConfig(is_active=True)
        db.add(cfg)

    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(cfg, k, v)
    reset_device_detector()
    record_audit_event(
        db,
        actor=current_user,
        action="drift.config_updated",
        target_type="drift_config",
        target_id=cfg.id,
        details=payload.model_dump(exclude_none=True),
    )
    db.commit()
    db.refresh(cfg)
    return {
        "id": cfg.id,
        "variant": cfg.variant,
        "drift_confidence": cfg.drift_confidence,
        "warning_confidence": cfg.warning_confidence,
        "two_sided_test": cfg.two_sided_test,
        "error_threshold": cfg.error_threshold,
        "auto_trigger_adaptation": cfg.auto_trigger_adaptation,
    }
