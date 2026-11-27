from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, require_roles
from app.core.security import UserRole
from app.db.base import get_db
from app.models.entities import DatasetVersion, Deployment, Device, ModelVersion, User
from app.schemas.api import EdgeExportRequest, SimulatorStartRequest, SimulatorStepRequest
from app.services.audit import record_audit_event
from app.services.quantization.exporter import export_model_int8
from app.services.simulator.engine import simulator_manager

router = APIRouter(tags=["Edge Export & Simulator"])


@router.post("/edge/export")
def create_edge_export(
    payload: EdgeExportRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    model = db.query(ModelVersion).filter(ModelVersion.id == payload.model_version_id).first()
    if not model or not model.artifact_path or not Path(model.artifact_path).exists():
        raise HTTPException(status_code=404, detail="Keras model artefact not found")

    ds_ver = (
        db.query(DatasetVersion).filter(DatasetVersion.id == model.dataset_version_id).first()
        if model.dataset_version_id
        else None
    )
    if ds_ver and ds_ver.processed_file_path and Path(ds_ver.processed_file_path).exists():
        npz = np.load(ds_ver.processed_file_path, allow_pickle=True)
        calib_X = npz["X_train"]
        eval_X = npz["X_val"] if len(npz["X_val"]) > 0 else npz["X_train"]
        eval_y = npz["y_val"] if len(npz["y_val"]) > 0 else npz["y_train"]
    else:
        rng = np.random.default_rng(42)
        calib_X = rng.normal(0.0, 1.0, size=(50, model.window_size, len(model.feature_columns))).astype(np.float32)
        eval_X = calib_X
        eval_y = np.zeros((50,), dtype=np.float32)

    tflite_path = settings.quantized_dir / f"{model.version}_int8.tflite"
    header_path = settings.quantized_dir / f"{model.version}_model_data.h"
    zip_path = settings.exports_dir / f"{model.version}_esp32_package.zip"

    manifest = export_model_int8(
        keras_model_path=Path(model.artifact_path),
        calibration_data=calib_X,
        eval_X=eval_X,
        eval_y=eval_y,
        output_tflite_path=tflite_path,
        output_header_path=header_path,
        output_zip_path=zip_path,
        model_version=model.version,
        calibration_fingerprint=model.dataset_fingerprint or "calibration-synthetic",
        target_column=model.target_column,
        feature_columns=list(model.feature_columns),
    )
    manifest["exported_at"] = datetime.now(timezone.utc).isoformat()
    manifest["package_path"] = str(zip_path)

    model.quantized_size_bytes = manifest["quantized_size_bytes"]
    model.quantized_artifact_path = str(tflite_path)
    model.header_artifact_path = str(header_path)
    model.export_metadata = manifest

    record_audit_event(
        db,
        actor=current_user,
        action="edge.int8_exported",
        target_type="model_version",
        target_id=model.id,
        details={"version": model.version, "quantized_size_bytes": model.quantized_size_bytes, "compression_ratio": manifest["compression_ratio"]},
    )
    db.commit()
    db.refresh(model)
    return {"model_id": model.id, "version": model.version, "manifest": manifest}


@router.get("/edge/exports")
def list_edge_exports(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    models = (
        db.query(ModelVersion)
        .filter(ModelVersion.quantized_artifact_path.isnot(None))
        .order_by(ModelVersion.created_at.desc())
        .all()
    )
    return [
        {
            "id": m.id,
            "version": m.version,
            "status": m.status,
            "model_size_bytes": m.model_size_bytes,
            "quantized_size_bytes": m.quantized_size_bytes,
            "quantized_artifact_path": m.quantized_artifact_path,
            "header_artifact_path": m.header_artifact_path,
            "export_metadata": m.export_metadata,
        }
        for m in models
    ]


@router.get("/edge/exports/{model_id}/download")
def download_edge_package(
    model_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    model = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not model:
        raise HTTPException(status_code=404, detail="Model not found")
    pkg = (model.export_metadata or {}).get("package_path")
    if not pkg or not Path(pkg).exists():
        raise HTTPException(status_code=404, detail="Deployment package not generated yet; export INT8 first.")
    return FileResponse(path=pkg, filename=f"driftwise_{model.version}_esp32.zip", media_type="application/zip")


@router.get("/edge/devices")
def list_edge_devices_and_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    devices = db.query(Device).order_by(Device.created_at.desc()).all()
    deployments = db.query(Deployment).order_by(Deployment.deployed_at.desc()).limit(30).all()
    return {
        "devices": [
            {
                "id": d.id,
                "device_uid": d.device_uid,
                "name": d.name,
                "hardware_profile": d.hardware_profile,
                "is_simulated": d.is_simulated,
                "connection_status": d.connection_status,
                "firmware_version": d.firmware_version,
                "active_model_version_id": d.active_model_version_id,
                "sensor_config": d.sensor_config,
            }
            for d in devices
        ],
        "deployments": [
            {
                "id": dep.id,
                "model_version_id": dep.model_version_id,
                "device_id": dep.device_id,
                "target_mode": dep.target_mode,
                "status": dep.status,
                "notes": dep.notes,
                "deployed_at": dep.deployed_at.isoformat(),
            }
            for dep in deployments
        ],
    }


@router.post("/simulator/start")
def start_simulator(
    payload: SimulatorStartRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER, UserRole.DEVICE_OPERATOR)),
    db: Session = Depends(get_db),
):
    dev = db.query(Device).filter(Device.id == payload.device_id).first()
    if not dev:
        raise HTTPException(status_code=404, detail="Device not found")
    try:
        st = simulator_manager.start(payload.device_id, payload.scenario, payload.speed_hz)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    record_audit_event(
        db,
        actor=current_user,
        action="simulator.started",
        target_type="device",
        target_id=dev.id,
        details={"scenario": payload.scenario, "speed_hz": payload.speed_hz},
        commit=True,
    )
    return st


@router.post("/simulator/pause")
def pause_simulator(
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER, UserRole.DEVICE_OPERATOR)),
):
    return simulator_manager.pause()


@router.post("/simulator/stop")
def stop_simulator(
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER, UserRole.DEVICE_OPERATOR)),
):
    return simulator_manager.stop()


@router.post("/simulator/reset")
def reset_simulator(
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER, UserRole.DEVICE_OPERATOR)),
):
    return simulator_manager.reset()


@router.post("/simulator/step")
def step_simulator(
    payload: SimulatorStepRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER, UserRole.DEVICE_OPERATOR)),
):
    results = []
    for _ in range(payload.steps):
        results.append(simulator_manager.step_once(device_id=payload.device_id, scenario=payload.scenario))
    return {"steps_executed": len(results), "latest": results[-1] if results else None, "status": simulator_manager.status()}


@router.get("/simulator/status")
def get_simulator_status(current_user: User = Depends(get_current_user)):
    return simulator_manager.status()
