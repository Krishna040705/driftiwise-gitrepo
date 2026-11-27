from __future__ import annotations

import csv
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.entities import (
    AuditLog,
    DatasetVersion,
    DriftEvent,
    Experiment,
    ModelVersion,
    Report,
)


def generate_experiment_pdf(
    db: Session,
    experiment: Experiment,
    output_path: Path,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(output_path), pagesize=A4)
    styles = getSampleStyleSheet()
    elements: List[Any] = []

    elements.append(Paragraph("DRIFTWISE — Experiment Evidence Summary", styles["Title"]))
    elements.append(
        Paragraph(
            "Continual Multi-Sensor Edge Intelligence for ESP32 with Drift-Aware Model Governance",
            styles["Normal"],
        )
    )
    elements.append(Spacer(1, 12))

    if experiment.is_simulated:
        elements.append(
            Paragraph(
                "<b>NOTICE:</b> This experiment includes SIMULATED sensor stream data.",
                styles["Normal"],
            )
        )
        elements.append(Spacer(1, 8))

    model = (
        db.query(ModelVersion).filter(ModelVersion.id == experiment.model_version_id).first()
        if experiment.model_version_id
        else None
    )
    ds_ver = (
        db.query(DatasetVersion).filter(DatasetVersion.id == experiment.dataset_version_id).first()
        if experiment.dataset_version_id
        else None
    )

    rows = [
        ["Field", "Recorded Value"],
        ["Experiment ID", experiment.id],
        ["Name", experiment.name],
        ["Type", experiment.experiment_type],
        ["Status", experiment.status],
        ["Scenario", experiment.scenario or "N/A (Dataset / Training)"],
        ["Random Seed", str(experiment.random_seed)],
        ["Dataset Version", ds_ver.version_tag if ds_ver else "Unavailable"],
        ["Dataset SHA-256", (experiment.dataset_fingerprint or "Unavailable")[:32] + "..."],
        ["Model Version", model.version if model else "Unavailable"],
        ["MAE", str(model.mae) if model and model.mae is not None else "Unavailable"],
        ["RMSE", str(model.rmse) if model and model.rmse is not None else "Unavailable"],
        [
            "Inference Latency (ms)",
            str(model.inference_latency_ms)
            if model and model.inference_latency_ms is not None
            else "Unavailable",
        ],
        [
            "Model Size (bytes)",
            str(model.model_size_bytes)
            if model and model.model_size_bytes is not None
            else "Unavailable",
        ],
        [
            "Quantized INT8 Size (bytes)",
            str(model.quantized_size_bytes)
            if model and model.quantized_size_bytes is not None
            else "Not exported yet",
        ],
        ["Started At", str(experiment.started_at)],
        ["Finished At", str(experiment.finished_at or "In progress / Unavailable")],
    ]

    table = Table(rows, colWidths=[180, 320])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    elements.append(table)
    elements.append(Spacer(1, 14))
    elements.append(Paragraph("Parameters Snapshot", styles["Heading2"]))
    elements.append(
        Paragraph(f"<font face='Courier' size='8'>{json.dumps(experiment.parameters or {}, indent=2)}</font>", styles["Normal"])
    )
    elements.append(Spacer(1, 10))
    elements.append(Paragraph("Metrics Snapshot", styles["Heading2"]))
    elements.append(
        Paragraph(f"<font face='Courier' size='8'>{json.dumps(experiment.metrics or {}, indent=2)}</font>", styles["Normal"])
    )

    doc.build(elements)
    return output_path


def generate_metrics_csv(db: Session, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    models = db.query(ModelVersion).order_by(ModelVersion.created_at.desc()).all()
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "model_id",
                "version",
                "status",
                "target_column",
                "mae",
                "rmse",
                "baseline_mae",
                "baseline_rmse",
                "inference_latency_ms",
                "model_size_bytes",
                "quantized_size_bytes",
                "dataset_fingerprint",
                "created_at",
            ]
        )
        for m in models:
            writer.writerow(
                [
                    m.id,
                    m.version,
                    m.status,
                    m.target_column,
                    m.mae if m.mae is not None else "Unavailable",
                    m.rmse if m.rmse is not None else "Unavailable",
                    m.baseline_mae if m.baseline_mae is not None else "Unavailable",
                    m.baseline_rmse if m.baseline_rmse is not None else "Unavailable",
                    m.inference_latency_ms if m.inference_latency_ms is not None else "Unavailable",
                    m.model_size_bytes if m.model_size_bytes is not None else "Unavailable",
                    m.quantized_size_bytes if m.quantized_size_bytes is not None else "Unavailable",
                    m.dataset_fingerprint or "Unavailable",
                    m.created_at.isoformat(),
                ]
            )
    return output_path


def generate_drift_csv(db: Session, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    events = db.query(DriftEvent).order_by(DriftEvent.detected_at.desc()).all()
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "event_id",
                "device_id",
                "model_version_id",
                "detector_variant",
                "event_type",
                "status",
                "is_simulated",
                "scenario_name",
                "error_value",
                "error_rate_indicator",
                "threshold_used",
                "sample_index",
                "detection_delay_samples",
                "detected_at",
            ]
        )
        for ev in events:
            writer.writerow(
                [
                    ev.id,
                    ev.device_id,
                    ev.model_version_id,
                    ev.detector_variant,
                    ev.event_type,
                    ev.status,
                    ev.is_simulated,
                    ev.scenario_name or "",
                    ev.error_value,
                    ev.error_rate_indicator,
                    ev.threshold_used,
                    ev.sample_index,
                    ev.detection_delay_samples if ev.detection_delay_samples is not None else "Unavailable",
                    ev.detected_at.isoformat(),
                ]
            )
    return output_path


def generate_audit_csv(db: Session, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(2000).all()
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "created_at", "actor_email", "actor_role", "action", "target_type", "target_id", "details"])
        for row in logs:
            writer.writerow(
                [
                    row.id,
                    row.created_at.isoformat(),
                    row.actor_email or "system",
                    row.actor_role or "system",
                    row.action,
                    row.target_type,
                    row.target_id or "",
                    json.dumps(row.details or {}),
                ]
            )
    return output_path
