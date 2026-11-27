from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.base import get_db
from app.models.entities import (
    AdaptationJob,
    AuditLog,
    Dataset,
    DatasetVersion,
    Device,
    DriftEvent,
    Experiment,
    ModelVersion,
    TelemetryRecord,
    User,
)
from app.services.ingestion.telemetry import get_detector_snapshot
from app.services.replay.buffer import get_replay_stats

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary")
def get_dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    total_devices = db.query(func.count(Device.id)).scalar() or 0
    online_devices = db.query(func.count(Device.id)).filter(Device.connection_status == "online").scalar() or 0
    offline_devices = total_devices - online_devices

    one_min_ago = datetime.now(timezone.utc) - timedelta(minutes=5)
    recent_tel_count = (
        db.query(func.count(TelemetryRecord.id))
        .filter(TelemetryRecord.received_at >= one_min_ago, TelemetryRecord.is_valid.is_(True))
        .scalar()
        or 0
    )
    ingestion_rate_per_min = round(recent_tel_count / 5.0, 2)

    latest_tel = (
        db.query(TelemetryRecord)
        .filter(TelemetryRecord.is_valid.is_(True))
        .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
        .first()
    )

    active_dataset = db.query(Dataset).order_by(Dataset.created_at.desc()).first()
    active_ds_ver = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == active_dataset.id)
        .order_by(DatasetVersion.created_at.desc())
        .first()
        if active_dataset
        else None
    )

    deployed_model = (
        db.query(ModelVersion)
        .filter(ModelVersion.status == "deployed")
        .order_by(ModelVersion.deployed_at.desc(), ModelVersion.created_at.desc())
        .first()
    )

    pending_candidates = (
        db.query(func.count(ModelVersion.id))
        .filter(ModelVersion.status.in_(["candidate", "pending_review"]))
        .scalar()
        or 0
    )

    total_drift_events = db.query(func.count(DriftEvent.id)).filter(DriftEvent.event_type == "drift").scalar() or 0
    total_warning_events = db.query(func.count(DriftEvent.id)).filter(DriftEvent.event_type == "warning").scalar() or 0
    open_drift_events = db.query(func.count(DriftEvent.id)).filter(DriftEvent.status == "open").scalar() or 0

    latest_drift = db.query(DriftEvent).order_by(DriftEvent.detected_at.desc()).first()
    detector_snap = get_detector_snapshot()
    current_drift_status = detector_snap.get("status", "normal")
    if open_drift_events > 0 and current_drift_status == "normal" and latest_drift:
        if (datetime.now(timezone.utc) - latest_drift.detected_at.replace(tzinfo=timezone.utc)).total_seconds() < 300:
            current_drift_status = latest_drift.event_type

    recent_tel_series = (
        db.query(TelemetryRecord)
        .filter(TelemetryRecord.is_valid.is_(True))
        .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
        .limit(60)
        .all()
    )
    recent_tel_series.reverse()

    telemetry_series = [
        {
            "id": r.id,
            "timestamp": r.timestamp.isoformat(),
            "device_id": r.device_id,
            "temperature": r.temperature,
            "humidity": r.humidity,
            "pressure": r.pressure,
            "gas_resistance": r.gas_resistance,
            "light_lux": r.light_lux,
            "predicted_value": r.predicted_value,
            "actual_value": r.actual_value,
            "prediction_error": r.prediction_error,
            "drift_status": r.drift_status,
            "is_simulated": r.is_simulated,
        }
        for r in recent_tel_series
    ]

    devices = db.query(Device).order_by(Device.created_at.desc()).all()
    recent_adaptations = db.query(AdaptationJob).order_by(AdaptationJob.created_at.desc()).limit(5).all()
    recent_experiments = db.query(Experiment).order_by(Experiment.started_at.desc()).limit(5).all()
    recent_drifts = db.query(DriftEvent).order_by(DriftEvent.detected_at.desc()).limit(8).all()
    replay_stats = get_replay_stats(db)

    return {
        "devices": {
            "total": total_devices,
            "online": online_devices,
            "offline": offline_devices,
            "items": [
                {
                    "id": d.id,
                    "device_uid": d.device_uid,
                    "name": d.name,
                    "hardware_profile": d.hardware_profile,
                    "is_simulated": d.is_simulated,
                    "connection_status": d.connection_status,
                    "pairing_status": d.pairing_status,
                    "firmware_version": d.firmware_version,
                    "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None,
                }
                for d in devices
            ],
        },
        "ingestion": {
            "rate_per_min": ingestion_rate_per_min,
            "latest_timestamp": latest_tel.timestamp.isoformat() if latest_tel else None,
            "total_records": db.query(func.count(TelemetryRecord.id)).scalar() or 0,
        },
        "active_dataset": {
            "id": active_dataset.id,
            "name": active_dataset.name,
            "is_synthetic": active_dataset.is_synthetic,
            "version_tag": active_ds_ver.version_tag if active_ds_ver else None,
            "sha256_fingerprint": active_ds_ver.sha256_fingerprint if active_ds_ver else None,
            "row_count": active_ds_ver.row_count if active_ds_ver else 0,
        }
        if active_dataset
        else None,
        "deployed_model": {
            "id": deployed_model.id,
            "version": deployed_model.version,
            "architecture": deployed_model.architecture,
            "mae": deployed_model.mae,
            "rmse": deployed_model.rmse,
            "inference_latency_ms": deployed_model.inference_latency_ms,
            "model_size_bytes": deployed_model.model_size_bytes,
            "quantized_size_bytes": deployed_model.quantized_size_bytes,
            "target_column": deployed_model.target_column,
            "deployed_at": deployed_model.deployed_at.isoformat() if deployed_model.deployed_at else None,
        }
        if deployed_model
        else None,
        "drift": {
            "current_status": current_drift_status,
            "drift_events_count": total_drift_events,
            "warning_events_count": total_warning_events,
            "open_events_count": open_drift_events,
            "recent_events": [
                {
                    "id": ev.id,
                    "event_type": ev.event_type,
                    "status": ev.status,
                    "error_value": ev.error_value,
                    "scenario_name": ev.scenario_name,
                    "is_simulated": ev.is_simulated,
                    "detected_at": ev.detected_at.isoformat(),
                }
                for ev in recent_drifts
            ],
        },
        "governance": {
            "pending_candidates_count": pending_candidates,
        },
        "replay_buffer": replay_stats,
        "recent_adaptation_jobs": [
            {
                "id": j.id,
                "status": j.status,
                "trigger_mode": j.trigger_mode,
                "candidate_model_id": j.candidate_model_id,
                "created_at": j.created_at.isoformat(),
            }
            for j in recent_adaptations
        ],
        "recent_experiments": [
            {
                "id": e.id,
                "name": e.name,
                "experiment_type": e.experiment_type,
                "status": e.status,
                "is_simulated": e.is_simulated,
                "metrics": e.metrics,
                "started_at": e.started_at.isoformat(),
            }
            for e in recent_experiments
        ],
        "telemetry_series": telemetry_series,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/activity")
def get_dashboard_activity(
    limit: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 100)).all()
    return [
        {
            "id": l.id,
            "actor_email": l.actor_email,
            "actor_role": l.actor_role,
            "action": l.action,
            "target_type": l.target_type,
            "target_id": l.target_id,
            "details": l.details,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]
