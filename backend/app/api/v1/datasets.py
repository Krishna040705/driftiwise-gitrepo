from pathlib import Path
import shutil
from typing import Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, require_roles
from app.core.security import UserRole
from app.db.base import get_db
from app.models.entities import Dataset, DatasetVersion, PreprocessingRun, User
from app.schemas.api import DatasetPreprocessRequest, DatasetValidateRequest
from app.services.audit import record_audit_event
from app.services.preprocessing.pipeline import (
    compute_sha256,
    infer_csv_schema,
    preprocess_and_window,
    validate_dataset_quality,
)

router = APIRouter(prefix="/datasets", tags=["Datasets"])


def _serialize_version(v: DatasetVersion) -> dict:
    return {
        "id": v.id,
        "dataset_id": v.dataset_id,
        "version_tag": v.version_tag,
        "sha256_fingerprint": v.sha256_fingerprint,
        "row_count": v.row_count,
        "column_count": v.column_count,
        "inferred_schema": v.inferred_schema,
        "timestamp_column": v.timestamp_column,
        "device_id_column": v.device_id_column,
        "target_column": v.target_column,
        "feature_columns": v.feature_columns,
        "quality_report": v.quality_report,
        "preprocessing_config": v.preprocessing_config,
        "split_boundaries": v.split_boundaries,
        "has_processed_artifact": bool(v.processed_file_path and Path(v.processed_file_path).exists()),
        "created_at": v.created_at.isoformat(),
    }


def _serialize_dataset(ds: Dataset, db: Session) -> dict:
    versions = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == ds.id)
        .order_by(DatasetVersion.created_at.desc())
        .all()
    )
    return {
        "id": ds.id,
        "name": ds.name,
        "description": ds.description,
        "source_type": ds.source_type,
        "is_synthetic": ds.is_synthetic,
        "created_at": ds.created_at.isoformat(),
        "latest_version": _serialize_version(versions[0]) if versions else None,
        "versions": [_serialize_version(v) for v in versions],
    }


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    file: UploadFile = File(...),
    name: str = Form(...),
    description: Optional[str] = Form(None),
    is_synthetic: bool = Form(False),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are supported.")

    ds = Dataset(
        name=name.strip(),
        description=description,
        source_type="csv_upload",
        is_synthetic=is_synthetic,
        created_by=current_user.id,
    )
    db.add(ds)
    db.flush()

    safe_name = f"{ds.id}_raw.csv"
    dest_path = settings.uploads_dir / safe_name

    max_bytes = settings.UPLOAD_MAX_MB * 1024 * 1024
    total_written = 0
    with open(dest_path, "wb") as out_f:
        while chunk := await file.read(1024 * 256):
            total_written += len(chunk)
            if total_written > max_bytes:
                out_f.close()
                dest_path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"File exceeds {settings.UPLOAD_MAX_MB} MB limit.")
            out_f.write(chunk)

    try:
        sha = compute_sha256(dest_path)
        schema_info = infer_csv_schema(dest_path)
        ts_col = schema_info["timestamp_candidates"][0] if schema_info["timestamp_candidates"] else None
        dev_col = schema_info["device_id_candidates"][0] if schema_info["device_id_candidates"] else None
        quality = validate_dataset_quality(
            dest_path,
            timestamp_column=ts_col,
            numeric_columns=schema_info["numeric_columns"],
            device_id_column=dev_col,
        )
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Failed to parse CSV: {exc}")

    ds_ver = DatasetVersion(
        dataset_id=ds.id,
        version_tag="v1.0-raw",
        file_path=str(dest_path),
        sha256_fingerprint=sha,
        row_count=schema_info["row_count"],
        column_count=schema_info["column_count"],
        inferred_schema=schema_info,
        timestamp_column=ts_col,
        device_id_column=dev_col,
        target_column=schema_info["numeric_columns"][0] if schema_info["numeric_columns"] else None,
        feature_columns=schema_info["numeric_columns"],
        quality_report=quality,
    )
    db.add(ds_ver)
    db.flush()

    record_audit_event(
        db,
        actor=current_user,
        action="dataset.uploaded",
        target_type="dataset",
        target_id=ds.id,
        details={"filename": file.filename, "rows": schema_info["row_count"], "sha256": sha},
    )
    db.commit()
    db.refresh(ds)
    return _serialize_dataset(ds, db)


@router.get("")
def list_datasets(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    datasets = db.query(Dataset).order_by(Dataset.created_at.desc()).all()
    return [_serialize_dataset(ds, db) for ds in datasets]


@router.get("/{dataset_id}")
def get_dataset(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return _serialize_dataset(ds, db)


@router.delete("/{dataset_id}")
def delete_dataset(
    dataset_id: str,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found")
    name = ds.name
    db.delete(ds)
    record_audit_event(
        db,
        actor=current_user,
        action="dataset.deleted",
        target_type="dataset",
        target_id=dataset_id,
        details={"name": name},
    )
    db.commit()
    return {"deleted": True, "id": dataset_id}


@router.get("/{dataset_id}/preview")
def preview_dataset(
    dataset_id: str,
    rows: int = 25,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ds_ver = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset_id)
        .order_by(DatasetVersion.created_at.desc())
        .first()
    )
    if not ds_ver or not Path(ds_ver.file_path).exists():
        raise HTTPException(status_code=404, detail="Dataset file not found")
    return infer_csv_schema(Path(ds_ver.file_path), preview_rows=min(rows, 100))


@router.post("/{dataset_id}/validate")
def validate_dataset(
    dataset_id: str,
    payload: DatasetValidateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    ds_ver = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset_id)
        .order_by(DatasetVersion.created_at.desc())
        .first()
    )
    if not ds_ver:
        raise HTTPException(status_code=404, detail="Dataset version not found")

    report = validate_dataset_quality(
        Path(ds_ver.file_path),
        timestamp_column=payload.timestamp_column or ds_ver.timestamp_column,
        numeric_columns=payload.numeric_columns or ds_ver.feature_columns,
        device_id_column=payload.device_id_column or ds_ver.device_id_column,
    )
    ds_ver.quality_report = report
    if payload.timestamp_column:
        ds_ver.timestamp_column = payload.timestamp_column
    if payload.device_id_column:
        ds_ver.device_id_column = payload.device_id_column
    db.commit()
    return report


@router.post("/{dataset_id}/preprocess")
def preprocess_dataset(
    dataset_id: str,
    payload: DatasetPreprocessRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.ML_ENGINEER)),
    db: Session = Depends(get_db),
):
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found")
    raw_ver = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset_id)
        .order_by(DatasetVersion.created_at.asc())
        .first()
    )
    if not raw_ver:
        raise HTTPException(status_code=404, detail="Source dataset file missing")

    ver_count = db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset_id).count()
    new_tag = f"v1.{ver_count}-processed"
    proc_npz = settings.processed_dir / f"{dataset_id}_v{ver_count}.npz"
    proc_csv = settings.processed_dir / f"{dataset_id}_v{ver_count}_clean.csv"

    try:
        report = preprocess_and_window(
            Path(raw_ver.file_path),
            proc_npz,
            proc_csv,
            timestamp_column=payload.timestamp_column,
            device_id_column=payload.device_id_column,
            target_column=payload.target_column,
            feature_columns=payload.feature_columns,
            missing_strategy=payload.missing_strategy,
            normalization=payload.normalization,
            window_size=payload.window_size,
            horizon=payload.horizon,
            train_ratio=payload.train_ratio,
            val_ratio=payload.val_ratio,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    new_ver = DatasetVersion(
        dataset_id=dataset_id,
        version_tag=new_tag,
        file_path=raw_ver.file_path,
        processed_file_path=str(proc_npz),
        sha256_fingerprint=raw_ver.sha256_fingerprint,
        row_count=report["split_boundaries"]["total_clean_rows"],
        column_count=len(payload.feature_columns),
        inferred_schema=raw_ver.inferred_schema,
        timestamp_column=payload.timestamp_column,
        device_id_column=payload.device_id_column,
        target_column=payload.target_column,
        feature_columns=payload.feature_columns,
        quality_report=raw_ver.quality_report,
        preprocessing_config=report,
        split_boundaries=report["split_boundaries"],
    )
    db.add(new_ver)
    db.flush()

    prep_run = PreprocessingRun(
        dataset_version_id=new_ver.id,
        config=payload.model_dump(),
        report=report,
        processed_artifact_path=str(proc_csv),
        created_by=current_user.id,
    )
    db.add(prep_run)

    record_audit_event(
        db,
        actor=current_user,
        action="dataset.preprocessed",
        target_type="dataset_version",
        target_id=new_ver.id,
        details={"dataset_id": dataset_id, "window_size": payload.window_size, "target": payload.target_column},
    )
    db.commit()
    db.refresh(new_ver)
    return {"version": _serialize_version(new_ver), "report": report}


@router.get("/{dataset_id}/quality-report")
def get_quality_report(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ds_ver = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset_id)
        .order_by(DatasetVersion.created_at.desc())
        .first()
    )
    if not ds_ver:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return {
        "dataset_version_id": ds_ver.id,
        "version_tag": ds_ver.version_tag,
        "sha256_fingerprint": ds_ver.sha256_fingerprint,
        "quality_report": ds_ver.quality_report,
        "split_boundaries": ds_ver.split_boundaries,
    }


@router.get("/{dataset_id}/download-processed")
def download_processed_csv(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ds_ver = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset_id, DatasetVersion.processed_file_path.isnot(None))
        .order_by(DatasetVersion.created_at.desc())
        .first()
    )
    if not ds_ver:
        raise HTTPException(status_code=404, detail="No processed dataset version found")
    csv_path = Path(ds_ver.processed_file_path.replace(".npz", "_clean.csv"))
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail="Processed CSV file missing on disk")
    return FileResponse(path=csv_path, filename=f"{dataset_id}_{ds_ver.version_tag}.csv", media_type="text/csv")
