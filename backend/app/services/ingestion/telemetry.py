from __future__ import annotations

from datetime import datetime, timezone
import math
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional

import numpy as np
from sqlalchemy.orm import Session

from app.models.entities import (
    Device,
    DriftDetectorConfig,
    DriftEvent,
    ModelVersion,
    SystemSetting,
    TelemetryRecord,
)
from app.services.drift.hddm import HDDMA
from app.services.preprocessing.pipeline import apply_scaler_to_window
from app.services.replay.buffer import DEFAULT_CAPACITY, add_replay_sample

# Per-device in-memory HDDM-A instances and cached loaded Keras models
_detector_lock = Lock()
_device_detectors: Dict[str, HDDMA] = {}
_model_cache: Dict[str, Any] = {}


def _get_loaded_keras_model(model_path: Path):
    import tensorflow as tf
    key = str(model_path)
    if key not in _model_cache:
        _model_cache[key] = tf.keras.models.load_model(model_path, safe_mode=False)
    return _model_cache[key]


def clear_model_cache():
    _model_cache.clear()


def get_or_create_detector(db: Session, device_id: str, model: Optional[ModelVersion] = None) -> HDDMA:
    cfg = db.query(DriftDetectorConfig).filter(DriftDetectorConfig.is_active.is_(True)).first()
    drift_conf = cfg.drift_confidence if cfg else 0.001
    warn_conf = cfg.warning_confidence if cfg else 0.005
    two_sided = cfg.two_sided_test if cfg else False
    threshold = (
        model.error_threshold_calibration
        if model and model.error_threshold_calibration
        else (cfg.error_threshold if cfg else 1.5)
    )

    with _detector_lock:
        det = _device_detectors.get(device_id)
        if det is None:
            det = HDDMA(
                drift_confidence=drift_conf,
                warning_confidence=warn_conf,
                two_sided_test=two_sided,
                error_threshold=float(threshold),
            )
            # Initialize baseline reference from validation 90th-percentile calibration (10% nominal exceedance)
            # so an immediate distribution shift at stream start is compared against calibrated validation performance.
            if model and model.error_threshold_calibration:
                det.n_min = 20
                det.c_min = 2.0
                det.n_estimation = 20
                det.c_estimation = 2.0
            _device_detectors[device_id] = det
        else:
            det.drift_confidence = drift_conf
            det.warning_confidence = warn_conf
            det.two_sided_test = two_sided
            det.error_threshold = float(threshold)
        return det


def reset_device_detector(device_id: Optional[str] = None) -> None:
    with _detector_lock:
        if device_id:
            if device_id in _device_detectors:
                _device_detectors[device_id].reset()
                _device_detectors[device_id].sample_index = 0
        else:
            _device_detectors.clear()


def get_detector_snapshot(device_id: Optional[str] = None) -> Dict[str, Any]:
    with _detector_lock:
        if device_id and device_id in _device_detectors:
            d = _device_detectors[device_id]
            return {
                "device_id": device_id,
                "status": "drift" if d.in_drift else ("warning" if d.in_warning else "normal"),
                "sample_index": d.sample_index,
                "n_estimation": d.n_estimation,
                "n_min": d.n_min,
                "current_mean": round(d.c_estimation / d.n_estimation, 6) if d.n_estimation else 0.0,
                "min_mean": round(d.c_min / d.n_min, 6) if d.n_min else 0.0,
                "error_threshold": d.error_threshold,
            }
        # Return summary across active detectors
        any_drift = any(d.in_drift for d in _device_detectors.values())
        any_warn = any(d.in_warning for d in _device_detectors.values())
        return {
            "device_id": device_id or "all",
            "status": "drift" if any_drift else ("warning" if any_warn else "normal"),
            "active_detectors": len(_device_detectors),
            "total_monitored_samples": sum(d.sample_index for d in _device_detectors.values()),
        }


def _validate_numeric(name: str, val: Any, low: float, high: float) -> Optional[str]:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return f"Sensor '{name}' must be numeric."
    if not math.isfinite(f):
        return f"Sensor '{name}' is non-finite."
    if f < low or f > high:
        return f"Sensor '{name}' value {f} outside valid bounds [{low}, {high}]."
    return None


def _get_replay_capacity(db: Session) -> int:
    s = db.query(SystemSetting).filter(SystemSetting.key == "replay_capacity").first()
    if s and isinstance(s.value, dict) and "capacity" in s.value:
        return int(s.value["capacity"])
    if s and isinstance(s.value, int):
        return int(s.value)
    return DEFAULT_CAPACITY


def ingest_telemetry_reading(
    db: Session,
    *,
    device: Device,
    payload: Dict[str, Any],
    source: str = "rest_api",
    is_simulated: bool = False,
    scenario_name: Optional[str] = None,
) -> Dict[str, Any]:
    # Parse timestamp
    ts_raw = payload.get("timestamp")
    if ts_raw:
        try:
            if isinstance(ts_raw, datetime):
                ts = ts_raw
            else:
                ts = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except Exception:
            rec = TelemetryRecord(
                device_id=device.id,
                timestamp=datetime.now(timezone.utc),
                source=source,
                is_simulated=is_simulated,
                is_valid=False,
                validation_error=f"Invalid ISO-8601 timestamp: {ts_raw}",
                raw_payload=payload,
            )
            db.add(rec)
            db.commit()
            return {"accepted": False, "error": rec.validation_error, "record_id": rec.id}
    else:
        ts = datetime.now(timezone.utc)

    # Validate sensor measurements
    bounds = {
        "temperature": (-50.0, 120.0),
        "humidity": (0.0, 100.0),
        "pressure": (300.0, 1200.0),
        "gas_resistance": (0.0, 2000.0),
        "light_lux": (0.0, 150000.0),
        "motion_accel": (-50.0, 50.0),
    }
    errors: List[str] = []
    parsed_sensors: Dict[str, Optional[float]] = {}
    for field_name, (lo, hi) in bounds.items():
        val = payload.get(field_name)
        err = _validate_numeric(field_name, val, lo, hi)
        if err:
            errors.append(err)
        else:
            parsed_sensors[field_name] = float(val) if val is not None else None

    if all(v is None for v in parsed_sensors.values()):
        errors.append("Payload must contain at least one valid sensor measurement.")

    if errors:
        rec = TelemetryRecord(
            device_id=device.id,
            timestamp=ts,
            source=source,
            is_simulated=is_simulated,
            is_valid=False,
            validation_error="; ".join(errors),
            raw_payload=payload,
        )
        db.add(rec)
        db.commit()
        return {"accepted": False, "error": rec.validation_error, "record_id": rec.id}

    # Update device heartbeat
    device.last_seen_at = datetime.now(timezone.utc)
    device.connection_status = "online"

    # Find deployed model (device-specific or global deployed)
    active_model: Optional[ModelVersion] = None
    if device.active_model_version_id:
        active_model = db.query(ModelVersion).filter(ModelVersion.id == device.active_model_version_id).first()
    if active_model is None:
        active_model = (
            db.query(ModelVersion)
            .filter(ModelVersion.status == "deployed")
            .order_by(ModelVersion.deployed_at.desc())
            .first()
        )

    rec = TelemetryRecord(
        device_id=device.id,
        timestamp=ts,
        source=source,
        is_simulated=is_simulated,
        is_valid=True,
        temperature=parsed_sensors.get("temperature"),
        humidity=parsed_sensors.get("humidity"),
        pressure=parsed_sensors.get("pressure"),
        gas_resistance=parsed_sensors.get("gas_resistance"),
        light_lux=parsed_sensors.get("light_lux"),
        motion_accel=parsed_sensors.get("motion_accel"),
        raw_payload=payload,
    )
    db.add(rec)
    db.flush()

    hddm_result_dict: Optional[Dict[str, Any]] = None
    drift_event_id: Optional[str] = None

    # Run TCN prediction + HDDM error monitoring if active model is available with valid window
    if active_model and active_model.artifact_path and Path(active_model.artifact_path).exists():
        win_size = int(active_model.window_size or 24)
        feat_cols = list(active_model.feature_columns or ["temperature", "humidity", "pressure", "gas_resistance", "light_lux", "motion_accel"])
        target_col = active_model.target_column or "temperature"

        recent_rows = (
            db.query(TelemetryRecord)
            .filter(TelemetryRecord.device_id == device.id, TelemetryRecord.is_valid.is_(True))
            .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
            .limit(win_size + 1)
            .all()
        )

        # We need at least win_size prior rows to predict the current observation (horizon=1)
        if len(recent_rows) >= win_size + 1:
            chronological = list(reversed(recent_rows))
            # Input window is the preceding win_size observations, target is the latest observation
            input_rows = chronological[:-1][-win_size:]
            current_row = chronological[-1]
            actual_val = getattr(current_row, target_col, None)
            if actual_val is None:
                actual_val = (current_row.raw_payload or {}).get(target_col)

            if actual_val is not None:
                raw_dicts = []
                for r in input_rows:
                    d = {}
                    for col in feat_cols:
                        v = getattr(r, col, None)
                        if v is None:
                            v = (r.raw_payload or {}).get(col, 0.0)
                        d[col] = float(v) if v is not None else 0.0
                    raw_dicts.append(d)

                scaled_matrix = apply_scaler_to_window(
                    raw_dicts, feat_cols, active_model.scaler_params or {}
                )
                keras_model = _get_loaded_keras_model(Path(active_model.artifact_path))
                pred_val = float(keras_model.predict(np.expand_dims(scaled_matrix, axis=0), verbose=0).reshape(-1)[0])
                abs_err = abs(float(actual_val) - pred_val)

                detector = get_or_create_detector(db, device.id, active_model)
                hddm_res = detector.update_from_error(abs_err)
                hddm_result_dict = hddm_res.to_dict()

                rec.model_version_id = active_model.id
                rec.predicted_value = round(pred_val, 5)
                rec.actual_value = round(float(actual_val), 5)
                rec.prediction_error = round(abs_err, 5)
                rec.target_variable = target_col
                rec.drift_status = hddm_res.status

                if hddm_res.status in ("warning", "drift"):
                    ev = DriftEvent(
                        device_id=device.id,
                        model_version_id=active_model.id,
                        detector_variant="HDDM_A",
                        event_type=hddm_res.status,
                        status="open",
                        is_simulated=is_simulated,
                        scenario_name=scenario_name,
                        error_value=round(abs_err, 5),
                        error_rate_indicator=hddm_res.current_mean,
                        threshold_used=detector.error_threshold,
                        sample_index=hddm_res.sample_index,
                        detection_delay_samples=hddm_res.detection_delay_samples,
                        evidence=hddm_result_dict,
                    )
                    db.add(ev)
                    db.flush()
                    drift_event_id = ev.id

                # Add sample to replay buffer on drift/warning or every 5th stable observation
                if hddm_res.status in ("warning", "drift") or (hddm_res.sample_index % 5 == 0):
                    cap = _get_replay_capacity(db)
                    add_replay_sample(
                        db,
                        feature_window=scaled_matrix.tolist(),
                        target_value=float(actual_val),
                        device_id=device.id,
                        dataset_version_id=active_model.dataset_version_id,
                        model_version_id=active_model.id,
                        drift_event_id=drift_event_id,
                        timestamp=ts,
                        retention_group="recent" if hddm_res.status in ("warning", "drift") else "historical",
                        priority_score=2.0 if hddm_res.status == "drift" else 1.0,
                        is_simulated=is_simulated,
                        capacity=cap,
                    )

    db.commit()
    db.refresh(rec)

    return {
        "accepted": True,
        "record_id": rec.id,
        "device_id": device.id,
        "timestamp": rec.timestamp.isoformat(),
        "is_simulated": is_simulated,
        "predicted_value": rec.predicted_value,
        "actual_value": rec.actual_value,
        "prediction_error": rec.prediction_error,
        "drift_status": rec.drift_status or "monitoring",
        "hddm": hddm_result_dict,
        "drift_event_id": drift_event_id,
    }
