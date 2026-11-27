from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, require_roles
from app.core.security import UserRole, generate_secure_token, hash_password
from app.db.base import get_db
from app.models.entities import (
    AdaptationJob,
    AuditLog,
    DatasetVersion,
    Device,
    DriftEvent,
    Experiment,
    GovernanceReview,
    ModelVersion,
    QRToken,
    Report,
    SystemSetting,
    User,
)
from app.schemas.api import (
    ExperimentCreateRequest,
    QRDevicePairingCreate,
    QRModelReviewCreate,
    QRTokenConsumeRequest,
    ReportGenerateRequest,
    SettingsUpdateRequest,
    UserCreate,
    UserUpdate,
)
from app.services.audit import record_audit_event
from app.services.governance.service import evaluate_quality_gates
from app.services.reporting.generator import (
    generate_audit_csv,
    generate_drift_csv,
    generate_experiment_pdf,
    generate_metrics_csv,
)

router = APIRouter(tags=["QR, Experiments, Reports & Admin"])


def _check_and_refresh_qr_status(qr: QRToken) -> str:
    now = datetime.now(timezone.utc)
    exp = qr.expires_at if qr.expires_at.tzinfo else qr.expires_at.replace(tzinfo=timezone.utc)
    if qr.status == "active" and now > exp:
        qr.status = "expired"
    return qr.status


def _serialize_qr(qr: QRToken) -> dict:
    st = _check_and_refresh_qr_status(qr)
    return {
        "id": qr.id,
        "token": qr.token,
        "purpose": qr.purpose,
        "target_id": qr.target_id,
        "status": st,
        "payload_meta": qr.payload_meta,
        "expires_at": qr.expires_at.isoformat(),
        "consumed_at": qr.consumed_at.isoformat() if qr.consumed_at else None,
        "created_at": qr.created_at.isoformat(),
    }


@router.get("/qr/tokens")
def list_qr_tokens(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tokens = db.query(QRToken).order_by(QRToken.created_at.desc()).limit(50).all()
    res = [_serialize_qr(t) for t in tokens]
    db.commit()
    return res


@router.post("/qr/device-pairing", status_code=status.HTTP_201_CREATED)
def create_device_pairing_qr(
    payload: QRDevicePairingCreate,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.DEVICE_OPERATOR)),
    db: Session = Depends(get_db),
):
    dev = db.query(Device).filter(Device.id == payload.device_id).first()
    if not dev:
        raise HTTPException(status_code=404, detail="Device not found")

    token_str = generate_secure_token(24)
    qr = QRToken(
        token=token_str,
        purpose="device_pairing",
        target_id=dev.id,
        created_by=current_user.id,
        payload_meta={"device_uid": dev.device_uid, "device_name": dev.name, "is_simulated": dev.is_simulated},
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=payload.expires_minutes),
    )
    db.add(qr)
    record_audit_event(
        db,
        actor=current_user,
        action="qr.device_pairing_created",
        target_type="device",
        target_id=dev.id,
        details={"qr_id": qr.id, "expires_minutes": payload.expires_minutes},
    )
    db.commit()
    db.refresh(qr)
    return {
        **_serialize_qr(qr),
        "pairing_url": f"/qr-center?mode=pair&token={qr.token}",
    }


@router.post("/qr/model-review", status_code=status.HTTP_201_CREATED)
def create_model_review_qr(
    payload: QRModelReviewCreate,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    model = db.query(ModelVersion).filter(ModelVersion.id == payload.model_version_id).first()
    if not model:
        raise HTTPException(status_code=404, detail="Model version not found")

    token_str = generate_secure_token(24)
    qr = QRToken(
        token=token_str,
        purpose="model_review",
        target_id=model.id,
        created_by=current_user.id,
        payload_meta={"model_version": model.version, "status": model.status, "mae": model.mae},
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=payload.expires_minutes),
    )
    db.add(qr)
    record_audit_event(
        db,
        actor=current_user,
        action="qr.model_review_created",
        target_type="model_version",
        target_id=model.id,
        details={"qr_id": qr.id, "model_version": model.version},
    )
    db.commit()
    db.refresh(qr)
    return {
        **_serialize_qr(qr),
        "review_url": f"/qr-center?mode=review&token={qr.token}",
    }


@router.post("/qr/validate")
def validate_qr_token(
    body: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    token_str = str(body.get("token", "")).strip()
    qr = db.query(QRToken).filter(QRToken.token == token_str).first()
    if not qr:
        raise HTTPException(status_code=404, detail="QR token not found")
    st = _check_and_refresh_qr_status(qr)
    db.commit()
    if st != "active":
        raise HTTPException(status_code=400, detail=f"QR token is {st} and cannot be used.")

    target_data = {}
    if qr.purpose == "device_pairing":
        dev = db.query(Device).filter(Device.id == qr.target_id).first()
        if dev:
            target_data = {"device_id": dev.id, "device_uid": dev.device_uid, "name": dev.name, "pairing_status": dev.pairing_status}
    elif qr.purpose == "model_review":
        m = db.query(ModelVersion).filter(ModelVersion.id == qr.target_id).first()
        if m:
            target_data = {
                "model_id": m.id,
                "version": m.version,
                "status": m.status,
                "mae": m.mae,
                "rmse": m.rmse,
                "quality_gates": m.quality_gate_results,
            }
    return {"valid": True, "qr": _serialize_qr(qr), "target": target_data}


@router.post("/qr/consume")
def consume_qr_token(
    payload: QRTokenConsumeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    qr = db.query(QRToken).filter(QRToken.token == payload.token.strip()).first()
    if not qr:
        raise HTTPException(status_code=404, detail="QR token not found")
    st = _check_and_refresh_qr_status(qr)
    if st != "active":
        db.commit()
        raise HTTPException(status_code=400, detail=f"QR token already {st}; single-use enforcement rejected replay.")

    if qr.purpose == "device_pairing":
        if current_user.role not in (UserRole.ADMIN.value, UserRole.DEVICE_OPERATOR.value):
            raise HTTPException(status_code=403, detail="Only Administrators or Device Operators can pair devices.")
        dev = db.query(Device).filter(Device.id == qr.target_id).first()
        if not dev:
            raise HTTPException(status_code=404, detail="Target device no longer exists")
        dev.pairing_status = "paired"
        dev.connection_status = "online" if dev.is_simulated else "paired"
        dev.last_seen_at = datetime.now(timezone.utc)
        qr.status = "consumed"
        qr.consumed_by = current_user.id
        qr.consumed_at = datetime.now(timezone.utc)
        record_audit_event(
            db,
            actor=current_user,
            action="qr.device_paired",
            target_type="device",
            target_id=dev.id,
            details={"qr_id": qr.id, "device_uid": dev.device_uid},
        )
        db.commit()
        return {"status": "paired", "device_id": dev.id, "device_uid": dev.device_uid}

    if qr.purpose == "model_review":
        if current_user.role not in (UserRole.ADMIN.value, UserRole.REVIEWER.value):
            raise HTTPException(status_code=403, detail="Only Reviewers or Administrators can approve/reject candidate models via QR.")
        if payload.decision not in ("approved", "rejected"):
            raise HTTPException(status_code=400, detail="Decision must be 'approved' or 'rejected'.")
        if not payload.reason or len(payload.reason.strip()) < 5:
            raise HTTPException(status_code=400, detail="A review reason (at least 5 characters) is required.")

        m = db.query(ModelVersion).filter(ModelVersion.id == qr.target_id).first()
        if not m:
            raise HTTPException(status_code=404, detail="Target model no longer exists")

        if payload.decision == "approved":
            gate_eval = evaluate_quality_gates(db, m)
            m.quality_gate_results = gate_eval
            if not gate_eval["all_passed"]:
                raise HTTPException(status_code=422, detail="Quality gates failed; cannot approve.")
            m.status = "approved"
            m.approved_by = current_user.id
            m.approved_at = datetime.now(timezone.utc)
        else:
            m.status = "rejected"

        db.add(
            GovernanceReview(
                model_version_id=m.id,
                reviewer_id=current_user.id,
                decision=payload.decision,
                reason=payload.reason,
                gate_snapshot=m.quality_gate_results or {},
                via_qr_token_id=qr.id,
            )
        )
        qr.status = "consumed"
        qr.consumed_by = current_user.id
        qr.consumed_at = datetime.now(timezone.utc)
        record_audit_event(
            db,
            actor=current_user,
            action=f"qr.model_{payload.decision}",
            target_type="model_version",
            target_id=m.id,
            details={"qr_id": qr.id, "version": m.version, "reason": payload.reason},
        )
        db.commit()
        return {"status": payload.decision, "model_id": m.id, "version": m.version}

    raise HTTPException(status_code=400, detail="Unsupported QR token purpose")


# Experiments
def _serialize_experiment(e: Experiment, db: Session) -> dict:
    model = db.query(ModelVersion).filter(ModelVersion.id == e.model_version_id).first() if e.model_version_id else None
    ds_ver = db.query(DatasetVersion).filter(DatasetVersion.id == e.dataset_version_id).first() if e.dataset_version_id else None
    adapt = db.query(AdaptationJob).filter(AdaptationJob.id == e.adaptation_job_id).first() if e.adaptation_job_id else None
    drifts = db.query(DriftEvent).order_by(DriftEvent.detected_at.desc()).limit(10).all()
    return {
        "id": e.id,
        "name": e.name,
        "experiment_type": e.experiment_type,
        "dataset_version_id": e.dataset_version_id,
        "dataset_version_tag": ds_ver.version_tag if ds_ver else None,
        "dataset_fingerprint": e.dataset_fingerprint,
        "model_version_id": e.model_version_id,
        "model_version": model.version if model else None,
        "parent_model_id": e.parent_model_id,
        "adaptation_job_id": e.adaptation_job_id,
        "scenario": e.scenario,
        "random_seed": e.random_seed,
        "parameters": e.parameters,
        "metrics": e.metrics,
        "drift_summary": e.drift_summary,
        "resource_metrics": e.resource_metrics,
        "logs": e.logs,
        "status": e.status,
        "is_simulated": e.is_simulated,
        "started_at": e.started_at.isoformat(),
        "finished_at": e.finished_at.isoformat() if e.finished_at else None,
        "linked_dataset": {
            "feature_columns": ds_ver.feature_columns,
            "target_column": ds_ver.target_column,
            "split_boundaries": ds_ver.split_boundaries,
            "preprocessing_config": ds_ver.preprocessing_config,
        }
        if ds_ver
        else None,
        "linked_model": {
            "version": model.version,
            "architecture": model.architecture,
            "status": model.status,
            "mae": model.mae,
            "rmse": model.rmse,
            "inference_latency_ms": model.inference_latency_ms,
            "model_size_bytes": model.model_size_bytes,
            "quantized_size_bytes": model.quantized_size_bytes,
            "artifact_path": model.artifact_path,
        }
        if model
        else None,
        "linked_adaptation": {
            "id": adapt.id,
            "replay_samples_used": adapt.replay_samples_used,
            "recent_samples_used": adapt.recent_samples_used,
            "comparison_metrics": adapt.comparison_metrics,
        }
        if adapt
        else None,
        "recent_drift_events": [
            {"id": d.id, "event_type": d.event_type, "error_value": d.error_value, "detected_at": d.detected_at.isoformat()}
            for d in drifts
        ],
    }


@router.get("/experiments")
def list_experiments(
    experiment_type: Optional[str] = None,
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Experiment)
    if experiment_type:
        q = q.filter(Experiment.experiment_type == experiment_type)
    if status:
        q = q.filter(Experiment.status == status)
    exps = q.order_by(Experiment.started_at.desc()).limit(100).all()
    return [_serialize_experiment(e, db) for e in exps]


@router.post("/experiments", status_code=status.HTTP_201_CREATED)
def create_experiment(
    payload: ExperimentCreateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    ds_ver = (
        db.query(DatasetVersion).filter(DatasetVersion.id == payload.dataset_version_id).first()
        if payload.dataset_version_id
        else None
    )
    model = (
        db.query(ModelVersion).filter(ModelVersion.id == payload.model_version_id).first()
        if payload.model_version_id
        else None
    )
    exp = Experiment(
        name=payload.name,
        experiment_type=payload.experiment_type,
        dataset_version_id=ds_ver.id if ds_ver else None,
        dataset_fingerprint=ds_ver.sha256_fingerprint if ds_ver else None,
        model_version_id=model.id if model else None,
        scenario=payload.scenario,
        random_seed=payload.random_seed,
        parameters=payload.parameters,
        metrics={"mae": model.mae, "rmse": model.rmse} if model else {},
        status="completed",
        is_simulated=payload.experiment_type == "simulation",
        created_by=current_user.id,
        finished_at=datetime.now(timezone.utc),
    )
    db.add(exp)
    record_audit_event(
        db,
        actor=current_user,
        action="experiment.created",
        target_type="experiment",
        target_id=exp.id,
        details={"name": exp.name},
    )
    db.commit()
    db.refresh(exp)
    return _serialize_experiment(exp, db)


@router.get("/experiments/{experiment_id}")
def get_experiment(
    experiment_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == experiment_id).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return _serialize_experiment(exp, db)


# Reports
@router.post("/reports/generate", status_code=status.HTTP_201_CREATED)
def generate_report(
    payload: ReportGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    rtype = payload.report_type

    if rtype == "experiment_pdf":
        exp = None
        if payload.experiment_id:
            exp = db.query(Experiment).filter(Experiment.id == payload.experiment_id).first()
        if not exp:
            exp = db.query(Experiment).order_by(Experiment.started_at.desc()).first()
        if not exp:
            raise HTTPException(status_code=404, detail="No experiment available to export")
        out_path = settings.reports_dir / f"experiment_{exp.id}_{ts}.pdf"
        generate_experiment_pdf(db, exp, out_path)
        title = payload.title or f"Experiment Summary PDF — {exp.name}"
    elif rtype == "metrics_csv":
        out_path = settings.reports_dir / f"model_metrics_{ts}.csv"
        generate_metrics_csv(db, out_path)
        title = payload.title or "Model Metrics Comparison CSV"
    elif rtype == "drift_csv":
        out_path = settings.reports_dir / f"drift_events_{ts}.csv"
        generate_drift_csv(db, out_path)
        title = payload.title or "HDDM Drift Events CSV"
    elif rtype == "audit_csv":
        out_path = settings.reports_dir / f"audit_history_{ts}.csv"
        generate_audit_csv(db, out_path)
        title = payload.title or "Governance Audit History CSV"
    elif rtype == "model_json":
        m = None
        if payload.model_version_id:
            m = db.query(ModelVersion).filter(ModelVersion.id == payload.model_version_id).first()
        if not m:
            m = db.query(ModelVersion).order_by(ModelVersion.created_at.desc()).first()
        if not m:
            raise HTTPException(status_code=404, detail="No model version available")
        out_path = settings.reports_dir / f"model_metadata_{m.version}_{ts}.json"
        out_path.write_text(
            json.dumps(
                {
                    "id": m.id,
                    "version": m.version,
                    "architecture": m.architecture,
                    "status": m.status,
                    "mae": m.mae,
                    "rmse": m.rmse,
                    "inference_latency_ms": m.inference_latency_ms,
                    "model_size_bytes": m.model_size_bytes,
                    "quantized_size_bytes": m.quantized_size_bytes,
                    "dataset_fingerprint": m.dataset_fingerprint,
                    "hyperparameters": m.hyperparameters,
                    "quality_gate_results": m.quality_gate_results,
                    "export_metadata": m.export_metadata,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        title = payload.title or f"Model Metadata JSON — {m.version}"
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported report_type: {rtype}")

    rpt = Report(
        title=title,
        report_type=rtype,
        experiment_id=payload.experiment_id,
        model_version_id=payload.model_version_id,
        file_path=str(out_path),
        file_size_bytes=out_path.stat().st_size,
        created_by=current_user.id,
    )
    db.add(rpt)
    record_audit_event(
        db,
        actor=current_user,
        action="report.generated",
        target_type="report",
        target_id=rpt.id,
        details={"report_type": rtype, "file": out_path.name},
    )
    db.commit()
    db.refresh(rpt)
    return {
        "id": rpt.id,
        "title": rpt.title,
        "report_type": rpt.report_type,
        "file_size_bytes": rpt.file_size_bytes,
        "created_at": rpt.created_at.isoformat(),
    }


@router.get("/reports")
def list_reports(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.query(Report).order_by(Report.created_at.desc()).limit(100).all()
    return [
        {
            "id": r.id,
            "title": r.title,
            "report_type": r.report_type,
            "experiment_id": r.experiment_id,
            "model_version_id": r.model_version_id,
            "file_size_bytes": r.file_size_bytes,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/reports/{report_id}/download")
def download_report(
    report_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rpt = db.query(Report).filter(Report.id == report_id).first()
    if not rpt or not Path(rpt.file_path).exists():
        raise HTTPException(status_code=404, detail="Report file not found")
    return FileResponse(path=rpt.file_path, filename=Path(rpt.file_path).name)


# Audit, Users & Settings
@router.get("/audit")
def list_audit_logs(
    action: Optional[str] = None,
    limit: int = 150,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action.ilike(f"%{action}%"))
    logs = q.order_by(AuditLog.created_at.desc()).limit(min(limit, 500)).all()
    return [
        {
            "id": l.id,
            "actor_id": l.actor_id,
            "actor_email": l.actor_email,
            "actor_role": l.actor_role,
            "action": l.action,
            "target_type": l.target_type,
            "target_id": l.target_id,
            "details": l.details,
            "ip_address": l.ip_address,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]


@router.get("/users")
def list_users(
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.created_at.asc()).all()
    return [
        {
            "id": u.id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "department": u.department,
            "is_active": u.is_active,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "created_at": u.created_at.isoformat(),
        }
        for u in users
    ]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    if payload.role not in [r.value for r in UserRole]:
        raise HTTPException(status_code=400, detail="Invalid role")

    u = User(
        email=email,
        full_name=payload.full_name,
        role=payload.role,
        password_hash=hash_password(payload.password),
        department=payload.department,
        is_active=True,
    )
    db.add(u)
    db.flush()
    record_audit_event(
        db,
        actor=current_user,
        action="user.created",
        target_type="user",
        target_id=u.id,
        details={"email": u.email, "role": u.role},
    )
    db.commit()
    db.refresh(u)
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": u.role,
        "department": u.department,
        "is_active": u.is_active,
        "created_at": u.created_at.isoformat(),
    }


@router.patch("/users/{user_id}")
def update_user(
    user_id: str,
    payload: UserUpdate,
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.full_name is not None:
        u.full_name = payload.full_name
    if payload.role is not None:
        if payload.role not in [r.value for r in UserRole]:
            raise HTTPException(status_code=400, detail="Invalid role")
        u.role = payload.role
    if payload.is_active is not None:
        u.is_active = payload.is_active
    if payload.department is not None:
        u.department = payload.department
    if payload.password is not None:
        u.password_hash = hash_password(payload.password)

    record_audit_event(
        db,
        actor=current_user,
        action="user.updated",
        target_type="user",
        target_id=u.id,
        details=payload.model_dump(exclude={"password"}, exclude_none=True),
    )
    db.commit()
    db.refresh(u)
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": u.role,
        "department": u.department,
        "is_active": u.is_active,
    }


@router.get("/settings")
def get_settings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.query(SystemSetting).filter(SystemSetting.is_sensitive.is_(False)).all()
    return {
        r.key: {
            "category": r.category,
            "value": r.value,
            "description": r.description,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    }


@router.patch("/settings")
def update_settings(
    payload: SettingsUpdateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    updated = []
    for key, val in payload.settings.items():
        row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if row and not row.is_sensitive:
            row.value = val
            row.updated_by = current_user.id
            updated.append(key)
    record_audit_event(
        db,
        actor=current_user,
        action="settings.updated",
        target_type="system_settings",
        details={"keys": updated},
    )
    db.commit()
    return {"updated": updated}
