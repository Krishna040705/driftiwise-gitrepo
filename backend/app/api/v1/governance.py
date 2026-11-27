from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.v1.models import serialize_model
from app.core.deps import get_current_user, require_roles
from app.core.security import UserRole
from app.db.base import get_db
from app.models.entities import Deployment, Device, GovernanceReview, ModelVersion, User
from app.schemas.api import DeployModelRequest, GovernanceDecisionRequest, RollbackRequest
from app.services.audit import record_audit_event
from app.services.governance.service import evaluate_quality_gates

router = APIRouter(prefix="/registry", tags=["Model Registry & Governance"])


@router.get("")
def list_registry(
    status: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ModelVersion)
    if status:
        q = q.filter(ModelVersion.status == status)
    models = q.order_by(ModelVersion.created_at.desc()).all()
    reviews = db.query(GovernanceReview).order_by(GovernanceReview.created_at.desc()).limit(50).all()
    deployments = db.query(Deployment).order_by(Deployment.deployed_at.desc()).limit(50).all()
    return {
        "models": [serialize_model(m) for m in models],
        "reviews": [
            {
                "id": r.id,
                "model_version_id": r.model_version_id,
                "compared_against_model_id": r.compared_against_model_id,
                "reviewer_id": r.reviewer_id,
                "decision": r.decision,
                "reason": r.reason,
                "gate_snapshot": r.gate_snapshot,
                "via_qr_token_id": r.via_qr_token_id,
                "created_at": r.created_at.isoformat(),
            }
            for r in reviews
        ],
        "deployments": [
            {
                "id": d.id,
                "model_version_id": d.model_version_id,
                "previous_model_version_id": d.previous_model_version_id,
                "device_id": d.device_id,
                "target_mode": d.target_mode,
                "status": d.status,
                "notes": d.notes,
                "deployed_at": d.deployed_at.isoformat(),
            }
            for d in deployments
        ],
    }


@router.get("/{model_id}")
def get_registry_model(
    model_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Model version not found")
    gate_eval = evaluate_quality_gates(db, m)
    m.quality_gate_results = gate_eval
    db.commit()
    reviews = (
        db.query(GovernanceReview)
        .filter(GovernanceReview.model_version_id == m.id)
        .order_by(GovernanceReview.created_at.desc())
        .all()
    )
    deployed = (
        db.query(ModelVersion)
        .filter(ModelVersion.status == "deployed")
        .order_by(ModelVersion.deployed_at.desc())
        .first()
    )
    return {
        "model": serialize_model(m),
        "deployed_baseline": serialize_model(deployed) if deployed else None,
        "quality_gates": gate_eval,
        "reviews": [
            {
                "id": r.id,
                "decision": r.decision,
                "reason": r.reason,
                "reviewer_id": r.reviewer_id,
                "created_at": r.created_at.isoformat(),
            }
            for r in reviews
        ],
    }


@router.post("/{model_id}/approve")
def approve_model(
    model_id: str,
    payload: GovernanceDecisionRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REVIEWER)),
    db: Session = Depends(get_db),
):
    m = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Model version not found")
    if m.status not in ("candidate", "pending_review", "rejected"):
        raise HTTPException(status_code=400, detail=f"Model in status '{m.status}' cannot be approved.")

    gate_eval = evaluate_quality_gates(db, m)
    m.quality_gate_results = gate_eval
    if not gate_eval["all_passed"]:
        raise HTTPException(
            status_code=422,
            detail="Mandatory release quality gates did not pass. Model cannot be approved.",
        )

    deployed = db.query(ModelVersion).filter(ModelVersion.status == "deployed").first()
    m.status = "approved"
    m.approved_by = current_user.id
    m.approved_at = datetime.now(timezone.utc)

    rev = GovernanceReview(
        model_version_id=m.id,
        compared_against_model_id=deployed.id if deployed else None,
        reviewer_id=current_user.id,
        decision="approved",
        reason=payload.reason,
        gate_snapshot=gate_eval,
    )
    db.add(rev)
    record_audit_event(
        db,
        actor=current_user,
        action="governance.model_approved",
        target_type="model_version",
        target_id=m.id,
        details={"version": m.version, "reason": payload.reason},
    )
    db.commit()
    db.refresh(m)
    return serialize_model(m)


@router.post("/{model_id}/reject")
def reject_model(
    model_id: str,
    payload: GovernanceDecisionRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REVIEWER)),
    db: Session = Depends(get_db),
):
    m = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Model version not found")
    if m.status == "deployed":
        raise HTTPException(status_code=400, detail="Cannot reject an actively deployed model; use rollback instead.")

    deployed = db.query(ModelVersion).filter(ModelVersion.status == "deployed").first()
    m.status = "rejected"
    rev = GovernanceReview(
        model_version_id=m.id,
        compared_against_model_id=deployed.id if deployed else None,
        reviewer_id=current_user.id,
        decision="rejected",
        reason=payload.reason,
        gate_snapshot=m.quality_gate_results or {},
    )
    db.add(rev)
    record_audit_event(
        db,
        actor=current_user,
        action="governance.model_rejected",
        target_type="model_version",
        target_id=m.id,
        details={"version": m.version, "reason": payload.reason},
    )
    db.commit()
    db.refresh(m)
    return serialize_model(m)


@router.post("/{model_id}/request-validation")
def request_additional_validation(
    model_id: str,
    payload: GovernanceDecisionRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REVIEWER)),
    db: Session = Depends(get_db),
):
    m = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Model version not found")
    m.status = "pending_review"
    gate_eval = evaluate_quality_gates(db, m)
    m.quality_gate_results = gate_eval
    db.add(
        GovernanceReview(
            model_version_id=m.id,
            reviewer_id=current_user.id,
            decision="validation_requested",
            reason=payload.reason,
            gate_snapshot=gate_eval,
        )
    )
    record_audit_event(
        db,
        actor=current_user,
        action="governance.validation_requested",
        target_type="model_version",
        target_id=m.id,
        details={"reason": payload.reason},
    )
    db.commit()
    db.refresh(m)
    return serialize_model(m)


@router.post("/{model_id}/deploy")
def deploy_model(
    model_id: str,
    payload: DeployModelRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REVIEWER, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    m = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Model version not found")
    if m.status != "approved":
        raise HTTPException(
            status_code=400,
            detail="Only an approved model passing quality gates can be deployed.",
        )

    prev_deployed = db.query(ModelVersion).filter(ModelVersion.status == "deployed").all()
    prev_id = prev_deployed[0].id if prev_deployed else None
    for old in prev_deployed:
        old.status = "archived"

    m.status = "deployed"
    m.deployed_at = datetime.now(timezone.utc)

    # Update active model on simulator devices or target device
    if payload.device_id:
        dev = db.query(Device).filter(Device.id == payload.device_id).first()
        if dev:
            dev.active_model_version_id = m.id
    else:
        for dev in db.query(Device).filter(Device.is_simulated.is_(True)).all():
            dev.active_model_version_id = m.id

    dep = Deployment(
        model_version_id=m.id,
        previous_model_version_id=prev_id,
        device_id=payload.device_id,
        target_mode=payload.target_mode,
        status="active",
        deployed_by=current_user.id,
        notes=payload.notes,
    )
    db.add(dep)
    db.add(
        GovernanceReview(
            model_version_id=m.id,
            compared_against_model_id=prev_id,
            reviewer_id=current_user.id,
            decision="deployed",
            reason=payload.notes or f"Deployed approved model {m.version} to {payload.target_mode}.",
            gate_snapshot=m.quality_gate_results or {},
        )
    )
    record_audit_event(
        db,
        actor=current_user,
        action="governance.model_deployed",
        target_type="model_version",
        target_id=m.id,
        details={"version": m.version, "previous_model_id": prev_id, "target_mode": payload.target_mode},
    )
    db.commit()
    db.refresh(m)
    return serialize_model(m)


@router.post("/{model_id}/rollback")
def rollback_model(
    model_id: str,
    payload: RollbackRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REVIEWER)),
    db: Session = Depends(get_db),
):
    current_m = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not current_m:
        raise HTTPException(status_code=404, detail="Model version not found")

    target_m = None
    if payload.target_model_id:
        target_m = db.query(ModelVersion).filter(ModelVersion.id == payload.target_model_id).first()
    else:
        target_m = (
            db.query(ModelVersion)
            .filter(ModelVersion.id != current_m.id, ModelVersion.status.in_(["archived", "approved"]))
            .order_by(ModelVersion.approved_at.desc(), ModelVersion.created_at.desc())
            .first()
        )
    if not target_m:
        raise HTTPException(status_code=400, detail="No eligible prior approved/archived model found for rollback.")

    if current_m.status == "deployed":
        current_m.status = "rolled_back"
    target_m.status = "deployed"
    target_m.deployed_at = datetime.now(timezone.utc)

    for dev in db.query(Device).filter(Device.active_model_version_id == current_m.id).all():
        dev.active_model_version_id = target_m.id

    db.add(
        Deployment(
            model_version_id=target_m.id,
            previous_model_version_id=current_m.id,
            target_mode="rollback",
            status="active",
            deployed_by=current_user.id,
            notes=payload.reason,
        )
    )
    db.add(
        GovernanceReview(
            model_version_id=target_m.id,
            compared_against_model_id=current_m.id,
            reviewer_id=current_user.id,
            decision="rolled_back",
            reason=payload.reason,
            gate_snapshot=target_m.quality_gate_results or {},
        )
    )
    record_audit_event(
        db,
        actor=current_user,
        action="governance.model_rolled_back",
        target_type="model_version",
        target_id=target_m.id,
        details={"from_version": current_m.version, "to_version": target_m.version, "reason": payload.reason},
    )
    db.commit()
    db.refresh(target_m)
    return serialize_model(target_m)
