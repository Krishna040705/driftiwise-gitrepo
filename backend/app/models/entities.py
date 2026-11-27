from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str = "") -> str:
    uid = uuid.uuid4().hex[:12]
    return f"{prefix}_{uid}" if prefix else uid


class User(Base):
    __tablename__ = "users"

    id = Column(String(64), primary_key=True, default=lambda: new_id("usr"))
    email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(255), nullable=False)
    role = Column(String(64), nullable=False, default="viewer", index=True)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    department = Column(String(255), nullable=True)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class RoleDefinition(Base):
    __tablename__ = "roles"

    name = Column(String(64), primary_key=True)
    label = Column(String(128), nullable=False)
    description = Column(Text, nullable=False)
    permissions = Column(JSON, nullable=False, default=list)


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    jti = Column(String(128), primary_key=True)
    user_id = Column(String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Device(Base):
    __tablename__ = "devices"

    id = Column(String(64), primary_key=True, default=lambda: new_id("dev"))
    device_uid = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False)
    device_type = Column(String(64), nullable=False, default="ESP32-WROOM-32")
    hardware_profile = Column(String(64), nullable=False, default="ESP32-WROOM-32")
    is_simulated = Column(Boolean, default=True, nullable=False)
    location = Column(String(255), nullable=True)
    connection_status = Column(String(32), default="offline", nullable=False, index=True)
    is_enabled = Column(Boolean, default=True, nullable=False)
    pairing_status = Column(String(32), default="unpaired", nullable=False)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    firmware_version = Column(String(64), default="1.0.0-sim", nullable=False)
    active_model_version_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    sensor_config = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    telemetry_records = relationship("TelemetryRecord", back_populates="device", cascade="all, delete-orphan")


class TelemetryRecord(Base):
    __tablename__ = "telemetry_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    device_id = Column(String(64), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    received_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    source = Column(String(32), nullable=False, default="simulator")  # simulator | hardware | csv | mqtt
    is_simulated = Column(Boolean, default=True, nullable=False)
    is_valid = Column(Boolean, default=True, nullable=False)
    validation_error = Column(Text, nullable=True)

    # Canonical indoor environmental variables (Bristol-compatible schema)
    temperature = Column(Float, nullable=True)
    humidity = Column(Float, nullable=True)
    pressure = Column(Float, nullable=True)
    gas_resistance = Column(Float, nullable=True)
    light_lux = Column(Float, nullable=True)
    motion_accel = Column(Float, nullable=True)
    raw_payload = Column(JSON, nullable=False, default=dict)

    # Prediction & error tracking linked when active model evaluates this record
    model_version_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    predicted_value = Column(Float, nullable=True)
    actual_value = Column(Float, nullable=True)
    prediction_error = Column(Float, nullable=True)
    target_variable = Column(String(64), nullable=True)
    drift_status = Column(String(32), nullable=True)

    device = relationship("Device", back_populates="telemetry_records")

    __table_args__ = (
        Index("ix_telemetry_device_ts", "device_id", "timestamp"),
    )


class Dataset(Base):
    __tablename__ = "datasets"

    id = Column(String(64), primary_key=True, default=lambda: new_id("ds"))
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    source_type = Column(String(32), default="csv_upload", nullable=False)  # csv_upload | synthetic_demo
    is_synthetic = Column(Boolean, default=False, nullable=False)
    created_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    versions = relationship("DatasetVersion", back_populates="dataset", cascade="all, delete-orphan")


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"

    id = Column(String(64), primary_key=True, default=lambda: new_id("dsv"))
    dataset_id = Column(String(64), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    version_tag = Column(String(64), nullable=False)
    file_path = Column(String(512), nullable=False)
    processed_file_path = Column(String(512), nullable=True)
    sha256_fingerprint = Column(String(128), nullable=False, index=True)
    row_count = Column(Integer, nullable=False, default=0)
    column_count = Column(Integer, nullable=False, default=0)
    inferred_schema = Column(JSON, nullable=False, default=dict)
    timestamp_column = Column(String(128), nullable=True)
    device_id_column = Column(String(128), nullable=True)
    target_column = Column(String(128), nullable=True)
    feature_columns = Column(JSON, nullable=False, default=list)
    quality_report = Column(JSON, nullable=False, default=dict)
    preprocessing_config = Column(JSON, nullable=False, default=dict)
    split_boundaries = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    dataset = relationship("Dataset", back_populates="versions")


class PreprocessingRun(Base):
    __tablename__ = "preprocessing_runs"

    id = Column(String(64), primary_key=True, default=lambda: new_id("prep"))
    dataset_version_id = Column(String(64), ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False)
    config = Column(JSON, nullable=False, default=dict)
    report = Column(JSON, nullable=False, default=dict)
    processed_artifact_path = Column(String(512), nullable=True)
    status = Column(String(32), default="completed", nullable=False)
    created_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class TrainingRun(Base):
    __tablename__ = "training_runs"

    id = Column(String(64), primary_key=True, default=lambda: new_id("trn"))
    dataset_version_id = Column(String(64), ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True)
    model_version_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    run_type = Column(String(32), default="initial", nullable=False)  # initial | adaptation
    status = Column(String(32), default="pending", nullable=False, index=True)
    hyperparameters = Column(JSON, nullable=False, default=dict)
    random_seed = Column(Integer, default=42, nullable=False)
    loss_history = Column(JSON, nullable=False, default=list)
    metrics = Column(JSON, nullable=False, default=dict)
    baseline_metrics = Column(JSON, nullable=False, default=dict)
    duration_seconds = Column(Float, nullable=True)
    error_message = Column(Text, nullable=True)
    created_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    started_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id = Column(String(64), primary_key=True, default=lambda: new_id("mdl"))
    version = Column(String(64), unique=True, nullable=False, index=True)
    architecture = Column(String(128), nullable=False, default="TCN-Residual-Dilated")
    dataset_version_id = Column(String(64), ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True)
    dataset_fingerprint = Column(String(128), nullable=True)
    parent_model_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    training_run_id = Column(String(64), nullable=True)
    target_column = Column(String(128), nullable=False, default="temperature")
    feature_columns = Column(JSON, nullable=False, default=list)
    window_size = Column(Integer, nullable=False, default=24)
    horizon = Column(Integer, nullable=False, default=1)
    hyperparameters = Column(JSON, nullable=False, default=dict)
    scaler_params = Column(JSON, nullable=False, default=dict)

    # Actual measured evaluation metrics
    mae = Column(Float, nullable=True)
    rmse = Column(Float, nullable=True)
    baseline_mae = Column(Float, nullable=True)
    baseline_rmse = Column(Float, nullable=True)
    inference_latency_ms = Column(Float, nullable=True)
    model_size_bytes = Column(Integer, nullable=True)
    quantized_size_bytes = Column(Integer, nullable=True)
    estimated_ram_bytes = Column(Integer, nullable=True)
    estimated_flash_bytes = Column(Integer, nullable=True)
    post_drift_mae = Column(Float, nullable=True)
    retention_forgetting_delta = Column(Float, nullable=True)
    error_threshold_calibration = Column(Float, nullable=True)
    evaluation_samples = Column(JSON, nullable=False, default=list)

    artifact_path = Column(String(512), nullable=True)
    quantized_artifact_path = Column(String(512), nullable=True)
    header_artifact_path = Column(String(512), nullable=True)
    export_metadata = Column(JSON, nullable=False, default=dict)

    status = Column(String(32), nullable=False, default="training", index=True)
    # training | candidate | pending_review | approved | deployed | rejected | archived | rolled_back
    quality_gate_results = Column(JSON, nullable=False, default=dict)
    approved_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    deployed_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class DriftDetectorConfig(Base):
    __tablename__ = "drift_detector_configs"

    id = Column(String(64), primary_key=True, default=lambda: new_id("dcfg"))
    name = Column(String(128), nullable=False, default="HDDM-A Primary Monitor")
    variant = Column(String(32), nullable=False, default="HDDM_A")
    drift_confidence = Column(Float, nullable=False, default=0.001)
    warning_confidence = Column(Float, nullable=False, default=0.005)
    two_sided_test = Column(Boolean, nullable=False, default=False)
    error_threshold = Column(Float, nullable=False, default=1.5)
    calibration_source = Column(String(128), nullable=False, default="validation_percentile_90")
    auto_trigger_adaptation = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class DriftEvent(Base):
    __tablename__ = "drift_events"

    id = Column(String(64), primary_key=True, default=lambda: new_id("drf"))
    device_id = Column(String(64), ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    model_version_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    detector_variant = Column(String(32), nullable=False, default="HDDM_A")
    event_type = Column(String(32), nullable=False, index=True)  # warning | drift
    status = Column(String(32), nullable=False, default="open")  # open | acknowledged | adapted
    is_simulated = Column(Boolean, default=True, nullable=False)
    scenario_name = Column(String(128), nullable=True)
    error_value = Column(Float, nullable=False)
    error_rate_indicator = Column(Float, nullable=False)
    threshold_used = Column(Float, nullable=False)
    sample_index = Column(Integer, nullable=False, default=0)
    detection_delay_samples = Column(Integer, nullable=True)
    evidence = Column(JSON, nullable=False, default=dict)
    acknowledged_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    detected_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class ReplaySample(Base):
    __tablename__ = "replay_samples"

    id = Column(String(64), primary_key=True, default=lambda: new_id("rpl"))
    device_id = Column(String(64), ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    dataset_version_id = Column(String(64), ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True)
    model_version_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    drift_event_id = Column(String(64), ForeignKey("drift_events.id", ondelete="SET NULL"), nullable=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    feature_window = Column(JSON, nullable=False)  # 2D matrix [window_size, n_features]
    target_value = Column(Float, nullable=False)
    retention_group = Column(String(32), nullable=False, default="historical")  # historical | recent
    priority_score = Column(Float, nullable=False, default=1.0)
    is_simulated = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AdaptationJob(Base):
    __tablename__ = "adaptation_jobs"

    id = Column(String(64), primary_key=True, default=lambda: new_id("adp"))
    drift_event_id = Column(String(64), ForeignKey("drift_events.id", ondelete="SET NULL"), nullable=True)
    base_model_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    candidate_model_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    trigger_mode = Column(String(32), nullable=False, default="manual")  # manual | policy_triggered
    status = Column(String(32), nullable=False, default="pending", index=True)
    replay_samples_used = Column(Integer, nullable=False, default=0)
    recent_samples_used = Column(Integer, nullable=False, default=0)
    sampling_strategy = Column(String(64), nullable=False, default="reservoir_stratified")
    comparison_metrics = Column(JSON, nullable=False, default=dict)
    logs = Column(JSON, nullable=False, default=list)
    created_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class GovernanceReview(Base):
    __tablename__ = "governance_reviews"

    id = Column(String(64), primary_key=True, default=lambda: new_id("rev"))
    model_version_id = Column(String(64), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    compared_against_model_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    reviewer_id = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decision = Column(String(32), nullable=False)  # approved | rejected | validation_requested | deployed | rolled_back
    reason = Column(Text, nullable=False)
    gate_snapshot = Column(JSON, nullable=False, default=dict)
    via_qr_token_id = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Deployment(Base):
    __tablename__ = "deployments"

    id = Column(String(64), primary_key=True, default=lambda: new_id("dep"))
    model_version_id = Column(String(64), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False)
    previous_model_version_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    device_id = Column(String(64), ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    target_mode = Column(String(32), nullable=False, default="simulator")  # simulator | esp32_package
    status = Column(String(32), nullable=False, default="active")  # active | superseded | rolled_back
    deployed_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    notes = Column(Text, nullable=True)
    deployed_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class QRToken(Base):
    __tablename__ = "qr_tokens"

    id = Column(String(64), primary_key=True, default=lambda: new_id("qr"))
    token = Column(String(128), unique=True, nullable=False, index=True)
    purpose = Column(String(32), nullable=False)  # device_pairing | model_review
    target_id = Column(String(64), nullable=False)  # device_id or model_version_id
    created_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    consumed_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(32), nullable=False, default="active")  # active | consumed | expired | revoked
    payload_meta = Column(JSON, nullable=False, default=dict)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Experiment(Base):
    __tablename__ = "experiments"

    id = Column(String(64), primary_key=True, default=lambda: new_id("exp"))
    name = Column(String(255), nullable=False)
    experiment_type = Column(String(64), nullable=False, default="training")  # training | simulation | adaptation
    dataset_version_id = Column(String(64), ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True)
    dataset_fingerprint = Column(String(128), nullable=True)
    model_version_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    parent_model_id = Column(String(64), nullable=True)
    adaptation_job_id = Column(String(64), ForeignKey("adaptation_jobs.id", ondelete="SET NULL"), nullable=True)
    scenario = Column(String(128), nullable=True)
    random_seed = Column(Integer, nullable=False, default=42)
    parameters = Column(JSON, nullable=False, default=dict)
    metrics = Column(JSON, nullable=False, default=dict)
    drift_summary = Column(JSON, nullable=False, default=dict)
    resource_metrics = Column(JSON, nullable=False, default=dict)
    logs = Column(JSON, nullable=False, default=list)
    status = Column(String(32), nullable=False, default="completed")
    is_simulated = Column(Boolean, default=False, nullable=False)
    created_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    started_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class Report(Base):
    __tablename__ = "reports"

    id = Column(String(64), primary_key=True, default=lambda: new_id("rpt"))
    title = Column(String(255), nullable=False)
    report_type = Column(String(64), nullable=False)  # experiment_pdf | metrics_csv | model_json | drift_csv | quality_json | audit_csv | deployment_zip
    experiment_id = Column(String(64), ForeignKey("experiments.id", ondelete="SET NULL"), nullable=True)
    model_version_id = Column(String(64), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    file_path = Column(String(512), nullable=False)
    file_size_bytes = Column(Integer, nullable=False, default=0)
    created_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    actor_id = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_email = Column(String(255), nullable=True)
    actor_role = Column(String(64), nullable=True)
    action = Column(String(128), nullable=False, index=True)
    target_type = Column(String(64), nullable=False)
    target_id = Column(String(128), nullable=True)
    details = Column(JSON, nullable=False, default=dict)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key = Column(String(128), primary_key=True)
    category = Column(String(64), nullable=False, index=True)
    value = Column(JSON, nullable=False)
    description = Column(Text, nullable=True)
    is_sensitive = Column(Boolean, default=False, nullable=False)
    updated_by = Column(String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class BackgroundJob(Base):
    __tablename__ = "background_jobs"

    id = Column(String(64), primary_key=True, default=lambda: new_id("job"))
    job_type = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False, default="pending")
    progress_pct = Column(Float, nullable=False, default=0.0)
    message = Column(String(512), nullable=True)
    result = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
