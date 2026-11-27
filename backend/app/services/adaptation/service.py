from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from sklearn.metrics import mean_absolute_error
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.tcn import load_and_predict, train_and_evaluate_tcn
from app.models.entities import (
    AdaptationJob,
    DatasetVersion,
    DriftEvent,
    Experiment,
    ModelVersion,
    TelemetryRecord,
    TrainingRun,
    User,
)
from app.services.audit import record_audit_event
from app.services.governance.service import evaluate_quality_gates
from app.services.preprocessing.pipeline import apply_scaler_to_window
from app.services.replay.buffer import sample_for_adaptation


def _next_model_version_tag(db: Session) -> str:
    count = db.query(ModelVersion).count()
    return f"v1.{count}.0-tcn"


def run_continual_adaptation(
    db: Session,
    *,
    base_model: ModelVersion,
    actor: User,
    drift_event_id: Optional[str] = None,
    device_id: Optional[str] = None,
    trigger_mode: str = "manual",
    sampling_strategy: str = "reservoir_stratified",
    epochs: int = 12,
    learning_rate: float = 0.0008,
    random_seed: int = 42,
) -> AdaptationJob:
    logs: List[str] = []
    job = AdaptationJob(
        drift_event_id=drift_event_id,
        base_model_id=base_model.id,
        trigger_mode=trigger_mode,
        status="running",
        sampling_strategy=sampling_strategy,
        created_by=actor.id,
        logs=logs,
    )
    db.add(job)
    db.flush()
    logs.append(f"[{datetime.now(timezone.utc).isoformat()}] Started adaptation job {job.id} from base {base_model.version}.")

    win_size = int(base_model.window_size or 24)
    feat_cols = list(base_model.feature_columns or ["temperature", "humidity", "pressure", "gas_resistance", "light_lux", "motion_accel"])
    target_col = base_model.target_column or "temperature"
    n_features = len(feat_cols)

    # 1. Sample historical + recent replay buffer observations
    X_replay, y_replay, hist_used, recent_used = sample_for_adaptation(
        db,
        max_historical=150,
        max_recent=150,
        strategy=sampling_strategy,
        seed=random_seed,
        expected_shape=(win_size, n_features),
    )
    logs.append(f"Retrieved {hist_used} historical and {recent_used} recent replay samples.")

    # 2. Also collect recent telemetry windows from target device (or simulated device) to capture post-drift observations
    tel_query = db.query(TelemetryRecord).filter(TelemetryRecord.is_valid.is_(True))
    if device_id:
        tel_query = tel_query.filter(TelemetryRecord.device_id == device_id)
    recent_tel = tel_query.order_by(TelemetryRecord.timestamp.desc()).limit(120).all()
    recent_tel = list(reversed(recent_tel))

    X_tel_list, y_tel_list = [], []
    if len(recent_tel) > win_size + 2:
        for i in range(0, len(recent_tel) - win_size):
            win_rows = recent_tel[i : i + win_size]
            tgt_row = recent_tel[i + win_size]
            tgt_val = getattr(tgt_row, target_col, None)
            if tgt_val is None:
                continue
            dicts = []
            for r in win_rows:
                dicts.append({c: float(getattr(r, c, 0.0) or 0.0) for c in feat_cols})
            mat = apply_scaler_to_window(dicts, feat_cols, base_model.scaler_params or {})
            X_tel_list.append(mat)
            y_tel_list.append(float(tgt_val))

    logs.append(f"Extracted {len(X_tel_list)} recent telemetry windows for post-drift adaptation.")

    # 3. Combine with base dataset chronological splits if available
    ds_ver = (
        db.query(DatasetVersion).filter(DatasetVersion.id == base_model.dataset_version_id).first()
        if base_model.dataset_version_id
        else None
    )
    X_base_val = np.empty((0, win_size, n_features), dtype=np.float32)
    y_base_val = np.empty((0,), dtype=np.float32)
    X_base_test = np.empty((0, win_size, n_features), dtype=np.float32)
    y_base_test = np.empty((0,), dtype=np.float32)
    X_base_train = np.empty((0, win_size, n_features), dtype=np.float32)
    y_base_train = np.empty((0,), dtype=np.float32)

    if ds_ver and ds_ver.processed_file_path and Path(ds_ver.processed_file_path).exists():
        npz = np.load(ds_ver.processed_file_path, allow_pickle=True)
        X_base_train = npz["X_train"]
        y_base_train = npz["y_train"]
        X_base_val = npz["X_val"]
        y_base_val = npz["y_val"]
        X_base_test = npz["X_test"]
        y_base_test = npz["y_test"]

    # Build adaptation train/val sets chronologically
    X_parts, y_parts = [], []
    if len(X_base_train) > 0:
        # Retain subset of historical training windows to guard against catastrophic forgetting
        keep_n = min(120, len(X_base_train))
        X_parts.append(X_base_train[-keep_n:])
        y_parts.append(y_base_train[-keep_n:])
    if len(X_replay) > 0:
        X_parts.append(X_replay)
        y_parts.append(y_replay)
    if X_tel_list:
        X_tel = np.stack(X_tel_list)
        y_tel = np.array(y_tel_list, dtype=np.float32)
        split_idx = max(1, int(len(X_tel) * 0.7))
        X_parts.append(X_tel[:split_idx])
        y_parts.append(y_tel[:split_idx])
        X_post_val = X_tel[split_idx:]
        y_post_val = y_tel[split_idx:]
    else:
        X_post_val = X_base_val
        y_post_val = y_base_val

    if not X_parts:
        job.status = "failed"
        logs.append("Adaptation failed: insufficient replay or telemetry samples.")
        job.logs = logs
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise ValueError("Insufficient samples in replay buffer or dataset to perform adaptation.")

    X_adapt_train = np.concatenate(X_parts, axis=0)
    y_adapt_train = np.concatenate(y_parts, axis=0)

    X_eval = X_post_val if len(X_post_val) >= 5 else X_base_val
    y_eval = y_post_val if len(y_post_val) >= 5 else y_base_val

    # Measure base model post-drift MAE before adaptation
    base_post_drift_mae = None
    if len(X_eval) > 0 and base_model.artifact_path and Path(base_model.artifact_path).exists():
        import tensorflow as tf
        bm = tf.keras.models.load_model(base_model.artifact_path, safe_mode=False)
        base_preds = bm.predict(X_eval, verbose=0).reshape(-1)
        base_post_drift_mae = round(float(mean_absolute_error(y_eval, base_preds)), 5)

    # 4. Create Candidate ModelVersion (never overwrite deployed model!)
    cand_version = _next_model_version_tag(db)
    cand_artifact = settings.models_dir / f"{cand_version}.keras"
    hyperparams = dict(base_model.hyperparameters or {})
    hyperparams.update({"epochs": epochs, "learning_rate": learning_rate, "adaptation_base": base_model.version})

    train_res = train_and_evaluate_tcn(
        X_train=X_adapt_train,
        y_train=y_adapt_train,
        X_val=X_eval,
        y_val=y_eval,
        X_test=X_base_test if len(X_base_test) > 0 else X_eval,
        y_test=y_base_test if len(y_base_test) > 0 else y_eval,
        feature_columns=feat_cols,
        target_column=target_col,
        scaler_stats=base_model.scaler_params or {},
        artifact_path=cand_artifact,
        hyperparameters=hyperparams,
        random_seed=random_seed,
        initial_weights_model_path=Path(base_model.artifact_path) if base_model.artifact_path else None,
    )

    # Calculate forgetting delta on historical validation split if available
    retention_delta = None
    if len(X_base_val) > 0 and base_model.val_mae if hasattr(base_model, "val_mae") else False:
        pass
    if len(X_base_val) > 0 and base_model.artifact_path and Path(base_model.artifact_path).exists():
        import tensorflow as tf
        cm = tf.keras.models.load_model(cand_artifact, safe_mode=False)
        bm = tf.keras.models.load_model(base_model.artifact_path, safe_mode=False)
        c_hist_mae = float(mean_absolute_error(y_base_val, cm.predict(X_base_val, verbose=0).reshape(-1)))
        b_hist_mae = float(mean_absolute_error(y_base_val, bm.predict(X_base_val, verbose=0).reshape(-1)))
        retention_delta = round(c_hist_mae - b_hist_mae, 5)

    cand_model = ModelVersion(
        version=cand_version,
        architecture=base_model.architecture,
        dataset_version_id=base_model.dataset_version_id,
        dataset_fingerprint=base_model.dataset_fingerprint,
        parent_model_id=base_model.id,
        target_column=target_col,
        feature_columns=feat_cols,
        window_size=win_size,
        horizon=base_model.horizon,
        hyperparameters=hyperparams,
        scaler_params=base_model.scaler_params or {},
        mae=train_res["mae"],
        rmse=train_res["rmse"],
        baseline_mae=train_res["baseline_metrics"]["persistence_mae"],
        baseline_rmse=train_res["baseline_metrics"]["persistence_rmse"],
        inference_latency_ms=train_res["inference_latency_ms"],
        model_size_bytes=train_res["model_size_bytes"],
        estimated_ram_bytes=train_res["estimated_ram_bytes"],
        estimated_flash_bytes=train_res["estimated_flash_bytes"],
        post_drift_mae=train_res["val_mae"],
        retention_forgetting_delta=retention_delta,
        error_threshold_calibration=train_res["calibrated_error_threshold"],
        evaluation_samples=train_res["evaluation_samples"],
        artifact_path=str(cand_artifact),
        status="pending_review",
        created_by=actor.id,
    )
    db.add(cand_model)
    db.flush()

    gate_res = evaluate_quality_gates(db, cand_model)
    cand_model.quality_gate_results = gate_res

    trn_run = TrainingRun(
        dataset_version_id=base_model.dataset_version_id,
        model_version_id=cand_model.id,
        run_type="adaptation",
        status="completed",
        hyperparameters=hyperparams,
        random_seed=random_seed,
        loss_history=train_res["loss_history"],
        metrics={
            "mae": train_res["mae"],
            "rmse": train_res["rmse"],
            "post_drift_mae": train_res["val_mae"],
            "base_post_drift_mae": base_post_drift_mae,
            "retention_forgetting_delta": retention_delta,
        },
        baseline_metrics=train_res["baseline_metrics"],
        duration_seconds=train_res["duration_seconds"],
        created_by=actor.id,
        finished_at=datetime.now(timezone.utc),
    )
    db.add(trn_run)
    db.flush()
    cand_model.training_run_id = trn_run.id

    if drift_event_id:
        ev = db.query(DriftEvent).filter(DriftEvent.id == drift_event_id).first()
        if ev:
            ev.status = "adapted"

    logs.append(f"Trained candidate {cand_model.version} (MAE={cand_model.mae}, post-drift MAE={cand_model.post_drift_mae}).")
    logs.append(f"Quality gates passed: {gate_res['all_passed']}. Candidate queued for human governance review.")

    job.candidate_model_id = cand_model.id
    job.status = "completed"
    job.replay_samples_used = hist_used + recent_used
    job.recent_samples_used = len(X_tel_list)
    job.comparison_metrics = {
        "base_model_version": base_model.version,
        "base_mae": base_model.mae,
        "base_post_drift_mae": base_post_drift_mae,
        "candidate_model_version": cand_model.version,
        "candidate_mae": cand_model.mae,
        "candidate_post_drift_mae": cand_model.post_drift_mae,
        "retention_forgetting_delta": retention_delta,
        "quality_gates_passed": gate_res["all_passed"],
    }
    job.logs = logs
    job.finished_at = datetime.now(timezone.utc)

    # Create traceable Experiment record in Reproducibility Centre
    exp = Experiment(
        name=f"Adaptation {cand_model.version} from {base_model.version}",
        experiment_type="adaptation",
        dataset_version_id=base_model.dataset_version_id,
        dataset_fingerprint=base_model.dataset_fingerprint,
        model_version_id=cand_model.id,
        parent_model_id=base_model.id,
        adaptation_job_id=job.id,
        scenario="continual_adaptation",
        random_seed=random_seed,
        parameters=hyperparams,
        metrics=job.comparison_metrics,
        drift_summary={"drift_event_id": drift_event_id, "replay_samples_used": job.replay_samples_used},
        resource_metrics={
            "model_size_bytes": cand_model.model_size_bytes,
            "inference_latency_ms": cand_model.inference_latency_ms,
            "estimated_ram_bytes": cand_model.estimated_ram_bytes,
        },
        logs=logs,
        status="completed",
        is_simulated=any(s for s in [drift_event_id is not None]),
        created_by=actor.id,
        finished_at=datetime.now(timezone.utc),
    )
    db.add(exp)

    record_audit_event(
        db,
        actor=actor,
        action="adaptation.candidate_created",
        target_type="model_version",
        target_id=cand_model.id,
        details={"adaptation_job_id": job.id, "candidate_version": cand_model.version, "base_version": base_model.version},
    )
    db.commit()
    db.refresh(job)
    return job
