from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, require_roles
from app.core.security import UserRole
from app.db.base import get_db
from app.ml.tcn import load_and_predict, train_and_evaluate_tcn
from app.models.entities import Dataset, DatasetVersion, Experiment, ModelVersion, TrainingRun, User
from app.schemas.api import PredictRequest, TrainModelRequest
from app.services.audit import record_audit_event
from app.services.governance.service import evaluate_quality_gates

router = APIRouter(tags=["Models & Training"])


def serialize_model(m: ModelVersion) -> dict:
    return {
        "id": m.id,
        "version": m.version,
        "architecture": m.architecture,
        "dataset_version_id": m.dataset_version_id,
        "dataset_fingerprint": m.dataset_fingerprint,
        "parent_model_id": m.parent_model_id,
        "training_run_id": m.training_run_id,
        "target_column": m.target_column,
        "feature_columns": m.feature_columns,
        "window_size": m.window_size,
        "horizon": m.horizon,
        "hyperparameters": m.hyperparameters,
        "mae": m.mae,
        "rmse": m.rmse,
        "baseline_mae": m.baseline_mae,
        "baseline_rmse": m.baseline_rmse,
        "inference_latency_ms": m.inference_latency_ms,
        "model_size_bytes": m.model_size_bytes,
        "quantized_size_bytes": m.quantized_size_bytes,
        "estimated_ram_bytes": m.estimated_ram_bytes,
        "estimated_flash_bytes": m.estimated_flash_bytes,
        "post_drift_mae": m.post_drift_mae,
        "retention_forgetting_delta": m.retention_forgetting_delta,
        "error_threshold_calibration": m.error_threshold_calibration,
        "evaluation_samples": m.evaluation_samples,
        "artifact_path": m.artifact_path,
        "quantized_artifact_path": m.quantized_artifact_path,
        "header_artifact_path": m.header_artifact_path,
        "export_metadata": m.export_metadata,
        "status": m.status,
        "quality_gate_results": m.quality_gate_results,
        "approved_by": m.approved_by,
        "approved_at": m.approved_at.isoformat() if m.approved_at else None,
        "deployed_at": m.deployed_at.isoformat() if m.deployed_at else None,
        "created_at": m.created_at.isoformat(),
    }


@router.post("/models/train", status_code=status.HTTP_201_CREATED)
def train_model(
    payload: TrainModelRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    ds_ver = db.query(DatasetVersion).filter(DatasetVersion.id == payload.dataset_version_id).first()
    if not ds_ver or not ds_ver.processed_file_path or not Path(ds_ver.processed_file_path).exists():
        raise HTTPException(
            status_code=400,
            detail="Dataset version must be preprocessed first before training.",
        )

    ds = db.query(Dataset).filter(Dataset.id == ds_ver.dataset_id).first()
    npz = np.load(ds_ver.processed_file_path, allow_pickle=True)
    X_train, y_train = npz["X_train"], npz["y_train"]
    X_val, y_val = npz["X_val"], npz["y_val"]
    X_test, y_test = npz["X_test"], npz["y_test"]

    if len(X_train) == 0:
        raise HTTPException(status_code=400, detail="Preprocessed training split is empty.")

    count = db.query(ModelVersion).count()
    version_tag = f"v1.{count}.0-tcn"
    artifact_path = settings.models_dir / f"{version_tag}.keras"
    hyperparams = {
        "channels": payload.channels,
        "kernel_size": payload.kernel_size,
        "dilation_rates": payload.dilation_rates,
        "dropout_rate": payload.dropout_rate,
        "epochs": payload.epochs,
        "batch_size": payload.batch_size,
        "learning_rate": payload.learning_rate,
    }
    target_col = payload.target_column or ds_ver.target_column or "temperature"
    scaler_stats = (ds_ver.preprocessing_config or {}).get("scaler_stats", {})

    train_res = train_and_evaluate_tcn(
        X_train=X_train,
        y_train=y_train,
        X_val=X_val,
        y_val=y_val,
        X_test=X_test,
        y_test=y_test,
        feature_columns=list(ds_ver.feature_columns),
        target_column=target_col,
        scaler_stats=scaler_stats,
        artifact_path=artifact_path,
        hyperparameters=hyperparams,
        random_seed=payload.random_seed,
    )

    model = ModelVersion(
        version=version_tag,
        architecture="TCN-Residual-Dilated",
        dataset_version_id=ds_ver.id,
        dataset_fingerprint=ds_ver.sha256_fingerprint,
        target_column=target_col,
        feature_columns=list(ds_ver.feature_columns),
        window_size=int(X_train.shape[1]),
        horizon=int((ds_ver.preprocessing_config or {}).get("horizon", 1)),
        hyperparameters=hyperparams,
        scaler_params=scaler_stats,
        mae=train_res["mae"],
        rmse=train_res["rmse"],
        baseline_mae=train_res["baseline_metrics"]["persistence_mae"],
        baseline_rmse=train_res["baseline_metrics"]["persistence_rmse"],
        inference_latency_ms=train_res["inference_latency_ms"],
        model_size_bytes=train_res["model_size_bytes"],
        estimated_ram_bytes=train_res["estimated_ram_bytes"],
        estimated_flash_bytes=train_res["estimated_flash_bytes"],
        error_threshold_calibration=train_res["calibrated_error_threshold"],
        evaluation_samples=train_res["evaluation_samples"],
        artifact_path=str(artifact_path),
        status="pending_review",
        created_by=current_user.id,
    )
    db.add(model)
    db.flush()
    model.quality_gate_results = evaluate_quality_gates(db, model)

    trn_run = TrainingRun(
        dataset_version_id=ds_ver.id,
        model_version_id=model.id,
        run_type="initial",
        status="completed",
        hyperparameters=hyperparams,
        random_seed=payload.random_seed,
        loss_history=train_res["loss_history"],
        metrics={
            "mae": train_res["mae"],
            "rmse": train_res["rmse"],
            "val_mae": train_res["val_mae"],
            "calibrated_error_threshold": train_res["calibrated_error_threshold"],
        },
        baseline_metrics=train_res["baseline_metrics"],
        duration_seconds=train_res["duration_seconds"],
        created_by=current_user.id,
        finished_at=datetime.now(timezone.utc),
    )
    db.add(trn_run)
    db.flush()
    model.training_run_id = trn_run.id

    exp = Experiment(
        name=payload.experiment_name or f"TCN Training {version_tag}",
        experiment_type="training",
        dataset_version_id=ds_ver.id,
        dataset_fingerprint=ds_ver.sha256_fingerprint,
        model_version_id=model.id,
        scenario="offline_training",
        random_seed=payload.random_seed,
        parameters={**hyperparams, "window_size": model.window_size, "target_column": target_col},
        metrics={"mae": train_res["mae"], "rmse": train_res["rmse"], **train_res["baseline_metrics"]},
        resource_metrics={
            "model_size_bytes": train_res["model_size_bytes"],
            "inference_latency_ms": train_res["inference_latency_ms"],
            "estimated_ram_bytes": train_res["estimated_ram_bytes"],
            "estimated_flash_bytes": train_res["estimated_flash_bytes"],
        },
        logs=[
            f"Loaded {len(X_train)} training windows, {len(X_val)} validation windows, {len(X_test)} test windows.",
            f"Calibrated HDDM error threshold from validation set: {train_res['calibrated_error_threshold']}",
            f"Trained TCN {version_tag} in {train_res['duration_seconds']}s -> MAE={train_res['mae']}, RMSE={train_res['rmse']}",
        ],
        status="completed",
        is_simulated=bool(ds.is_synthetic) if ds else False,
        created_by=current_user.id,
        finished_at=datetime.now(timezone.utc),
    )
    db.add(exp)

    record_audit_event(
        db,
        actor=current_user,
        action="model.trained",
        target_type="model_version",
        target_id=model.id,
        details={"version": model.version, "mae": model.mae, "rmse": model.rmse},
    )
    db.commit()
    db.refresh(model)
    return {
        "model": serialize_model(model),
        "training_run_id": trn_run.id,
        "experiment_id": exp.id,
        "loss_history": train_res["loss_history"],
        "baseline_metrics": train_res["baseline_metrics"],
    }


@router.get("/models")
def list_models(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    models = db.query(ModelVersion).order_by(ModelVersion.created_at.desc()).all()
    return [serialize_model(m) for m in models]


@router.get("/models/{model_id}")
def get_model(
    model_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Model version not found")
    return serialize_model(m)


@router.post("/models/{model_id}/predict")
def predict_with_model(
    model_id: str,
    payload: PredictRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not m or not m.artifact_path or not Path(m.artifact_path).exists():
        raise HTTPException(status_code=404, detail="Model artefact not found")
    arr = np.array(payload.window, dtype=np.float32)
    expected = (m.window_size, len(m.feature_columns))
    if tuple(arr.shape) != expected:
        raise HTTPException(status_code=400, detail=f"Expected input window shape {expected}, got {tuple(arr.shape)}")
    pred, latency_ms = load_and_predict(Path(m.artifact_path), arr)
    return {
        "model_id": m.id,
        "version": m.version,
        "target_column": m.target_column,
        "prediction": round(pred, 5),
        "inference_latency_ms": latency_ms,
    }


@router.get("/training-runs")
def list_training_runs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    runs = db.query(TrainingRun).order_by(TrainingRun.started_at.desc()).all()
    return [
        {
            "id": r.id,
            "dataset_version_id": r.dataset_version_id,
            "model_version_id": r.model_version_id,
            "run_type": r.run_type,
            "status": r.status,
            "hyperparameters": r.hyperparameters,
            "random_seed": r.random_seed,
            "loss_history": r.loss_history,
            "metrics": r.metrics,
            "baseline_metrics": r.baseline_metrics,
            "duration_seconds": r.duration_seconds,
            "started_at": r.started_at.isoformat(),
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        }
        for r in runs
    ]


@router.get("/training-runs/{run_id}")
def get_training_run(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    r = db.query(TrainingRun).filter(TrainingRun.id == run_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Training run not found")
    return {
        "id": r.id,
        "dataset_version_id": r.dataset_version_id,
        "model_version_id": r.model_version_id,
        "run_type": r.run_type,
        "status": r.status,
        "hyperparameters": r.hyperparameters,
        "random_seed": r.random_seed,
        "loss_history": r.loss_history,
        "metrics": r.metrics,
        "baseline_metrics": r.baseline_metrics,
        "duration_seconds": r.duration_seconds,
        "started_at": r.started_at.isoformat(),
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
    }
