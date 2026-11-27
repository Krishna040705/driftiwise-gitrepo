from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_roles
from app.core.security import UserRole
from app.db.base import get_db
from app.models.entities import Device, ModelVersion, TelemetryRecord, User
from app.schemas.api import DeviceCreate, DeviceUpdate, TelemetryIngestRequest
from app.services.audit import record_audit_event
from app.services.ingestion.telemetry import ingest_telemetry_reading
from app.services.ws_manager import ws_manager

router = APIRouter(prefix="/devices", tags=["Devices"])


def _serialize_device(d: Device, db: Session) -> dict:
    model_ver = None
    if d.active_model_version_id:
        m = db.query(ModelVersion).filter(ModelVersion.id == d.active_model_version_id).first()
        model_ver = m.version if m else None
    total_records = db.query(func.count(TelemetryRecord.id)).filter(TelemetryRecord.device_id == d.id).scalar() or 0
    invalid_records = (
        db.query(func.count(TelemetryRecord.id))
        .filter(TelemetryRecord.device_id == d.id, TelemetryRecord.is_valid.is_(False))
        .scalar()
        or 0
    )
    return {
        "id": d.id,
        "device_uid": d.device_uid,
        "name": d.name,
        "device_type": d.device_type,
        "hardware_profile": d.hardware_profile,
        "is_simulated": d.is_simulated,
        "location": d.location,
        "connection_status": d.connection_status,
        "is_enabled": d.is_enabled,
        "pairing_status": d.pairing_status,
        "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None,
        "firmware_version": d.firmware_version,
        "active_model_version_id": d.active_model_version_id,
        "active_model_version": model_ver,
        "sensor_config": d.sensor_config,
        "total_telemetry_records": total_records,
        "invalid_telemetry_records": invalid_records,
        "created_at": d.created_at.isoformat(),
    }


@router.get("")
def list_devices(
    is_simulated: Optional[bool] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Device)
    if is_simulated is not None:
        q = q.filter(Device.is_simulated.is_(is_simulated))
    devices = q.order_by(Device.created_at.desc()).all()
    return [_serialize_device(d, db) for d in devices]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_device(
    payload: DeviceCreate,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.DEVICE_OPERATOR, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    if db.query(Device).filter(Device.device_uid == payload.device_uid.strip()).first():
        raise HTTPException(status_code=400, detail=f"Device UID '{payload.device_uid}' already exists")

    deployed_model = (
        db.query(ModelVersion)
        .filter(ModelVersion.status == "deployed")
        .order_by(ModelVersion.deployed_at.desc())
        .first()
    )

    device = Device(
        device_uid=payload.device_uid.strip(),
        name=payload.name.strip(),
        device_type=payload.device_type,
        hardware_profile=payload.hardware_profile,
        is_simulated=payload.is_simulated,
        location=payload.location,
        firmware_version=payload.firmware_version,
        sensor_config=payload.sensor_config,
        connection_status="online" if payload.is_simulated else "offline",
        active_model_version_id=deployed_model.id if deployed_model else None,
    )
    db.add(device)
    db.flush()
    record_audit_event(
        db,
        actor=current_user,
        action="device.registered",
        target_type="device",
        target_id=device.id,
        details={"device_uid": device.device_uid, "is_simulated": device.is_simulated},
    )
    db.commit()
    db.refresh(device)
    return _serialize_device(device, db)


@router.get("/{device_id}")
def get_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    d = db.query(Device).filter(Device.id == device_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Device not found")
    return _serialize_device(d, db)


@router.patch("/{device_id}")
def update_device(
    device_id: str,
    payload: DeviceUpdate,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.DEVICE_OPERATOR, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    d = db.query(Device).filter(Device.id == device_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Device not found")

    if payload.name is not None:
        d.name = payload.name
    if payload.location is not None:
        d.location = payload.location
    if payload.is_enabled is not None:
        d.is_enabled = payload.is_enabled
        if not payload.is_enabled:
            d.connection_status = "disabled"
        else:
            d.connection_status = "online" if d.is_simulated else "offline"
    if payload.firmware_version is not None:
        d.firmware_version = payload.firmware_version
    if payload.sensor_config is not None:
        d.sensor_config = payload.sensor_config
    if payload.active_model_version_id is not None:
        d.active_model_version_id = payload.active_model_version_id

    record_audit_event(
        db,
        actor=current_user,
        action="device.updated",
        target_type="device",
        target_id=d.id,
        details=payload.model_dump(exclude_none=True),
    )
    db.commit()
    db.refresh(d)
    return _serialize_device(d, db)


@router.delete("/{device_id}")
def delete_device(
    device_id: str,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.DEVICE_OPERATOR)),
    db: Session = Depends(get_db),
):
    d = db.query(Device).filter(Device.id == device_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Device not found")
    uid = d.device_uid
    db.delete(d)
    record_audit_event(
        db,
        actor=current_user,
        action="device.deleted",
        target_type="device",
        target_id=device_id,
        details={"device_uid": uid},
    )
    db.commit()
    return {"deleted": True, "id": device_id}


@router.post("/{device_id}/telemetry")
def post_device_telemetry(
    device_id: str,
    payload: TelemetryIngestRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.DEVICE_OPERATOR, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    d = db.query(Device).filter(Device.id == device_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Device not found")
    if not d.is_enabled:
        raise HTTPException(status_code=400, detail="Device is currently disabled")

    raw = payload.model_dump()
    raw.update(payload.extra or {})
    res = ingest_telemetry_reading(
        db,
        device=d,
        payload=raw,
        source="rest_api",
        is_simulated=payload.is_simulated or d.is_simulated,
    )
    ws_manager.broadcast_sync({"type": "telemetry_ingested", "data": res})
    if not res["accepted"]:
        raise HTTPException(status_code=422, detail=res["error"])
    return res


@router.get("/{device_id}/telemetry")
def get_device_telemetry(
    device_id: str,
    limit: int = 100,
    include_invalid: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    d = db.query(Device).filter(Device.id == device_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Device not found")
    q = db.query(TelemetryRecord).filter(TelemetryRecord.device_id == device_id)
    if not include_invalid:
        q = q.filter(TelemetryRecord.is_valid.is_(True))
    rows = q.order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc()).limit(min(limit, 500)).all()
    rows.reverse()
    return [
        {
            "id": r.id,
            "device_id": r.device_id,
            "timestamp": r.timestamp.isoformat(),
            "source": r.source,
            "is_simulated": r.is_simulated,
            "is_valid": r.is_valid,
            "validation_error": r.validation_error,
            "temperature": r.temperature,
            "humidity": r.humidity,
            "pressure": r.pressure,
            "gas_resistance": r.gas_resistance,
            "light_lux": r.light_lux,
            "motion_accel": r.motion_accel,
            "predicted_value": r.predicted_value,
            "actual_value": r.actual_value,
            "prediction_error": r.prediction_error,
            "drift_status": r.drift_status,
        }
        for r in rows
    ]


@router.get("/{device_id}/health")
def get_device_health(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    d = db.query(Device).filter(Device.id == device_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Device not found")
    total = db.query(func.count(TelemetryRecord.id)).filter(TelemetryRecord.device_id == d.id).scalar() or 0
    invalid = (
        db.query(func.count(TelemetryRecord.id))
        .filter(TelemetryRecord.device_id == d.id, TelemetryRecord.is_valid.is_(False))
        .scalar()
        or 0
    )
    avg_err = (
        db.query(func.avg(TelemetryRecord.prediction_error))
        .filter(TelemetryRecord.device_id == d.id, TelemetryRecord.prediction_error.isnot(None))
        .scalar()
    )
    return {
        "device_id": d.id,
        "device_uid": d.device_uid,
        "connection_status": d.connection_status,
        "is_enabled": d.is_enabled,
        "is_simulated": d.is_simulated,
        "pairing_status": d.pairing_status,
        "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None,
        "total_records": total,
        "invalid_records": invalid,
        "validity_rate_pct": round(((total - invalid) / max(total, 1)) * 100, 2),
        "mean_prediction_error": round(float(avg_err), 4) if avg_err is not None else None,
    }
