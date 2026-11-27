from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.entities import ModelVersion, SystemSetting


DEFAULT_GATES = {
    "max_mae": 2.5,
    "max_rmse": 3.5,
    "max_model_size_bytes": 10 * 1024 * 1024,  # 10 MB Keras / <300KB quantized
    "max_latency_ms": 50.0,
    "max_ram_bytes": 262144,  # 256 KB ESP32 SRAM budget
    "max_flash_bytes": 1048576,  # 1 MB partition budget
    "require_artifact": True,
    "require_validation": True,
}


def get_governance_gates(db: Session) -> Dict[str, Any]:
    setting = db.query(SystemSetting).filter(SystemSetting.key == "governance_gates").first()
    if setting and isinstance(setting.value, dict):
        merged = dict(DEFAULT_GATES)
        merged.update(setting.value)
        return merged
    return dict(DEFAULT_GATES)


def evaluate_quality_gates(db: Session, model: ModelVersion) -> Dict[str, Any]:
    gates = get_governance_gates(db)
    checks: List[Dict[str, Any]] = []

    def add_check(name: str, passed: bool, actual: Any, limit: Any, message: str):
        checks.append(
            {
                "name": name,
                "passed": bool(passed),
                "actual": actual,
                "limit": limit,
                "message": message,
            }
        )

    mae_ok = model.mae is not None and model.mae <= gates["max_mae"]
    add_check(
        "Predictive MAE",
        mae_ok,
        model.mae,
        f"<= {gates['max_mae']}",
        "MAE within acceptable bound" if mae_ok else "MAE missing or exceeds gate threshold",
    )

    rmse_ok = model.rmse is not None and model.rmse <= gates["max_rmse"]
    add_check(
        "Predictive RMSE",
        rmse_ok,
        model.rmse,
        f"<= {gates['max_rmse']}",
        "RMSE within acceptable bound" if rmse_ok else "RMSE missing or exceeds gate threshold",
    )

    lat_ok = model.inference_latency_ms is not None and model.inference_latency_ms <= gates["max_latency_ms"]
    add_check(
        "Inference Latency",
        lat_ok,
        model.inference_latency_ms,
        f"<= {gates['max_latency_ms']} ms",
        "Latency within real-time budget" if lat_ok else "Latency missing or too slow",
    )

    size_ok = model.model_size_bytes is not None and model.model_size_bytes <= gates["max_model_size_bytes"]
    add_check(
        "Model Size",
        size_ok,
        model.model_size_bytes,
        f"<= {gates['max_model_size_bytes']} B",
        "Model size within storage gate" if size_ok else "Model artefact size missing or too large",
    )

    ram_ok = model.estimated_ram_bytes is None or model.estimated_ram_bytes <= gates["max_ram_bytes"]
    add_check(
        "ESP32 RAM Budget",
        ram_ok,
        model.estimated_ram_bytes,
        f"<= {gates['max_ram_bytes']} B",
        "Within ESP32 SRAM budget" if ram_ok else "Exceeds ESP32 RAM gate",
    )

    from pathlib import Path
    art_ok = bool(model.artifact_path) and Path(model.artifact_path).exists()
    add_check(
        "Artifact Presence",
        art_ok,
        model.artifact_path,
        "Exists on disk",
        "Model artefact verified on disk" if art_ok else "Model artefact missing on disk",
    )

    val_ok = model.mae is not None and model.rmse is not None and len(model.evaluation_samples or []) > 0
    add_check(
        "Validation Completeness",
        val_ok,
        len(model.evaluation_samples or []),
        "> 0 eval samples",
        "Chronological validation complete" if val_ok else "Validation evidence incomplete",
    )

    all_passed = all(c["passed"] for c in checks)
    return {
        "all_passed": all_passed,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "gates": gates,
        "checks": checks,
    }
