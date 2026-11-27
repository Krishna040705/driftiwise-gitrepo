from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

EmailLike = str


# Auth & Users
class LoginRequest(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=4)


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: Dict[str, Any]


class UserCreate(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=2, max_length=120)
    role: str = Field(default="viewer")
    password: str = Field(min_length=8, max_length=128)
    department: Optional[str] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None
    department: Optional[str] = None
    password: Optional[str] = Field(default=None, min_length=8)


class PasswordResetRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


# Devices & Telemetry
class DeviceCreate(BaseModel):
    device_uid: str = Field(min_length=3, max_length=64)
    name: str = Field(min_length=2, max_length=128)
    device_type: str = "ESP32-WROOM-32"
    hardware_profile: str = "ESP32-WROOM-32"
    is_simulated: bool = True
    location: Optional[str] = None
    firmware_version: str = "1.0.0"
    sensor_config: Dict[str, Any] = Field(default_factory=dict)


class DeviceUpdate(BaseModel):
    name: Optional[str] = None
    location: Optional[str] = None
    is_enabled: Optional[bool] = None
    firmware_version: Optional[str] = None
    sensor_config: Optional[Dict[str, Any]] = None
    active_model_version_id: Optional[str] = None


class TelemetryIngestRequest(BaseModel):
    timestamp: Optional[str] = None
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    pressure: Optional[float] = None
    gas_resistance: Optional[float] = None
    light_lux: Optional[float] = None
    motion_accel: Optional[float] = None
    is_simulated: bool = False
    extra: Dict[str, Any] = Field(default_factory=dict)


# Datasets & Preprocessing
class DatasetValidateRequest(BaseModel):
    timestamp_column: Optional[str] = None
    device_id_column: Optional[str] = None
    numeric_columns: Optional[List[str]] = None


class DatasetPreprocessRequest(BaseModel):
    timestamp_column: str
    device_id_column: Optional[str] = None
    target_column: str
    feature_columns: List[str] = Field(min_length=1)
    missing_strategy: str = "linear"
    normalization: str = "standard"
    window_size: int = Field(default=24, ge=4, le=128)
    horizon: int = Field(default=1, ge=1, le=24)
    train_ratio: float = Field(default=0.70, ge=0.4, le=0.85)
    val_ratio: float = Field(default=0.15, ge=0.05, le=0.35)


# Models & Training
class TrainModelRequest(BaseModel):
    dataset_version_id: str
    target_column: Optional[str] = None
    channels: List[int] = Field(default_factory=lambda: [24, 24, 16])
    kernel_size: int = Field(default=3, ge=2, le=7)
    dilation_rates: List[int] = Field(default_factory=lambda: [1, 2, 4])
    dropout_rate: float = Field(default=0.1, ge=0.0, le=0.5)
    epochs: int = Field(default=15, ge=1, le=100)
    batch_size: int = Field(default=32, ge=4, le=256)
    learning_rate: float = Field(default=0.0015, gt=0.0, le=0.1)
    random_seed: int = 42
    experiment_name: Optional[str] = None


class PredictRequest(BaseModel):
    window: List[List[float]]


# Drift
class DriftConfigUpdate(BaseModel):
    variant: Optional[str] = None
    drift_confidence: Optional[float] = Field(default=None, gt=0.0, lt=0.5)
    warning_confidence: Optional[float] = Field(default=None, gt=0.0, lt=0.5)
    two_sided_test: Optional[bool] = None
    error_threshold: Optional[float] = Field(default=None, gt=0.0)
    auto_trigger_adaptation: Optional[bool] = None


# Replay & Adaptation
class AdaptationStartRequest(BaseModel):
    base_model_id: Optional[str] = None
    drift_event_id: Optional[str] = None
    device_id: Optional[str] = None
    sampling_strategy: str = "reservoir_stratified"
    epochs: int = Field(default=12, ge=2, le=60)
    learning_rate: float = Field(default=0.0008, gt=0.0, le=0.05)
    random_seed: int = 42


# Governance
class GovernanceDecisionRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)
    via_qr_token: Optional[str] = None


class DeployModelRequest(BaseModel):
    device_id: Optional[str] = None
    target_mode: str = "simulator"
    notes: Optional[str] = None


class RollbackRequest(BaseModel):
    target_model_id: Optional[str] = None
    reason: str = Field(min_length=5, max_length=1000)


# Edge Export
class EdgeExportRequest(BaseModel):
    model_version_id: str


# Simulator
class SimulatorStartRequest(BaseModel):
    device_id: str
    scenario: str = "stable_environment"
    speed_hz: float = Field(default=1.0, ge=0.2, le=4.0)


class SimulatorStepRequest(BaseModel):
    device_id: Optional[str] = None
    scenario: Optional[str] = None
    steps: int = Field(default=1, ge=1, le=50)


# QR
class QRDevicePairingCreate(BaseModel):
    device_id: str
    expires_minutes: int = Field(default=15, ge=1, le=120)


class QRModelReviewCreate(BaseModel):
    model_version_id: str
    expires_minutes: int = Field(default=30, ge=1, le=240)


class QRTokenConsumeRequest(BaseModel):
    token: str
    decision: Optional[str] = None  # approved | rejected (for model_review)
    reason: Optional[str] = None


# Experiments & Reports
class ExperimentCreateRequest(BaseModel):
    name: str
    experiment_type: str = "simulation"
    dataset_version_id: Optional[str] = None
    model_version_id: Optional[str] = None
    scenario: Optional[str] = None
    random_seed: int = 42
    parameters: Dict[str, Any] = Field(default_factory=dict)


class ReportGenerateRequest(BaseModel):
    report_type: str  # experiment_pdf | metrics_csv | drift_csv | audit_csv | model_json
    experiment_id: Optional[str] = None
    model_version_id: Optional[str] = None
    title: Optional[str] = None


# Settings
class SettingsUpdateRequest(BaseModel):
    settings: Dict[str, Any]
