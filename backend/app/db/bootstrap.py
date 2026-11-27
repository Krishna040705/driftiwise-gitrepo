from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import random

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import ROLE_LABELS, UserRole, hash_password
from app.ml.tcn import train_and_evaluate_tcn
from app.models.entities import (
    Dataset,
    DatasetVersion,
    Deployment,
    Device,
    DriftDetectorConfig,
    Experiment,
    GovernanceReview,
    ModelVersion,
    RoleDefinition,
    SystemSetting,
    TelemetryRecord,
    TrainingRun,
    User,
)
from app.services.audit import record_audit_event
from app.services.governance.service import DEFAULT_GATES, evaluate_quality_gates
from app.services.preprocessing.pipeline import (
    compute_sha256,
    infer_csv_schema,
    preprocess_and_window,
    validate_dataset_quality,
)
from app.services.replay.buffer import add_replay_sample


def _seed_roles(db: Session) -> None:
    role_perms = {
        UserRole.ADMIN.value: ("Administrator", "Full system administration, user management, settings, and governance.", ["*"]),
        UserRole.ML_ENGINEER.value: ("ML Engineer / Researcher", "Manage datasets, preprocessing, TCN training, adaptation, and experiments.", ["datasets:*", "models:*", "adaptation:*", "experiments:*", "edge:export"]),
        UserRole.REVIEWER.value: ("Reviewer / Faculty", "Inspect validation evidence, scan model review QRs, approve or reject candidates.", ["governance:review", "models:read", "experiments:read", "reports:read"]),
        UserRole.DEVICE_OPERATOR.value: ("Device Operator", "Register/manage devices, scan device pairing QRs, monitor telemetry.", ["devices:*", "qr:pair", "telemetry:*", "simulator:*"]),
        UserRole.VIEWER.value: ("Viewer", "Read-only access to dashboards, metrics, and reports.", ["dashboard:read", "reports:read"]),
    }
    for role_key, (label, desc, perms) in role_perms.items():
        if not db.query(RoleDefinition).filter(RoleDefinition.name == role_key).first():
            db.add(RoleDefinition(name=role_key, label=label, description=desc, permissions=perms))
    db.flush()


def _seed_settings(db: Session) -> None:
    defaults = [
        ("governance_gates", "governance", DEFAULT_GATES, "Quality gates required before candidate model approval/deployment.", False),
        ("replay_capacity", "replay", {"capacity": 500, "historical_fraction": 0.5, "strategy": "stratified_reservoir"}, "Experience replay buffer capacity and retention settings.", False),
        ("tcn_defaults", "ml", {"window_size": 24, "horizon": 1, "channels": [24, 24, 16], "dilation_rates": [1, 2, 4], "kernel_size": 3, "epochs": 15, "learning_rate": 0.0015}, "Default TCN architecture hyperparameters.", False),
        ("mqtt_config", "devices", {"enabled": settings.MQTT_ENABLED, "broker_host": settings.MQTT_BROKER_HOST, "broker_port": settings.MQTT_BROKER_PORT, "topic_prefix": settings.MQTT_TOPIC_PREFIX}, "Configurable MQTT telemetry ingestion adapter settings.", False),
        ("simulator_defaults", "simulator", {"default_speed_hz": 1.0, "default_scenario": "stable_environment"}, "Live drift simulator execution defaults.", False),
    ]
    for key, cat, val, desc, sens in defaults:
        if not db.query(SystemSetting).filter(SystemSetting.key == key).first():
            db.add(SystemSetting(key=key, category=cat, value=val, description=desc, is_sensitive=sens))
    db.flush()


def _generate_synthetic_bristol_csv(csv_path: Path, n_rows: int = 320) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)
    start = datetime(2026, 1, 10, 8, 0, 0, tzinfo=timezone.utc)
    devices = ["ESP32-SIM-01", "ESP32-SIM-02"]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "timestamp",
            "device_uid",
            "temperature",
            "humidity",
            "pressure",
            "gas_resistance",
            "light_lux",
            "motion_accel",
            "synthetic_notice",
        ])
        for i in range(n_rows):
            ts = (start + timedelta(seconds=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            phase = i * 0.12
            temp = 22.5 + 1.8 * math.sin(phase) + rng.gauss(0, 0.12)
            hum = 47.0 - 2.5 * math.sin(phase) + rng.gauss(0, 0.35)
            pres = 1012.5 + 0.8 * math.cos(phase * 0.5) + rng.gauss(0, 0.12)
            gas = 240.0 + 12.0 * math.cos(phase) + rng.gauss(0, 1.2)
            light = max(20.0, 320.0 + 180.0 * math.sin(phase * 0.7) + rng.gauss(0, 4.0))
            motion = max(0.0, abs(0.15 * math.sin(phase * 2.0) + rng.gauss(0, 0.04)))
            writer.writerow([
                ts,
                devices[i % 2],
                round(temp, 3),
                round(hum, 3),
                round(pres, 3),
                round(gas, 3),
                round(light, 2),
                round(motion, 4),
                "SYNTHETIC_DEMO_DATA",
            ])


def bootstrap_database(db: Session) -> None:
    _seed_roles(db)
    _seed_settings(db)

    if not db.query(DriftDetectorConfig).first():
        db.add(
            DriftDetectorConfig(
                name="HDDM-A Primary Monitor",
                variant="HDDM_A",
                drift_confidence=0.001,
                warning_confidence=0.005,
                two_sided_test=False,
                error_threshold=1.5,
                calibration_source="validation_percentile_90",
                auto_trigger_adaptation=False,
                is_active=True,
            )
        )

    admin = db.query(User).filter(User.email == settings.BOOTSTRAP_ADMIN_EMAIL).first()
    if not admin:
        admin = User(
            email=settings.BOOTSTRAP_ADMIN_EMAIL,
            full_name=settings.BOOTSTRAP_ADMIN_NAME,
            role=UserRole.ADMIN.value,
            password_hash=hash_password(settings.BOOTSTRAP_ADMIN_PASSWORD),
            department="Cluster A - CSE",
            is_active=True,
        )
        db.add(admin)
        db.flush()
        record_audit_event(
            db,
            actor=admin,
            action="system.bootstrap_admin_created",
            target_type="user",
            target_id=admin.id,
            details={"email": admin.email},
        )

    # Seed demonstration roles & initial runnable workflow if requested and DB has no devices
    if settings.SEED_DEMO_DATA and db.query(Device).count() == 0:
        demo_users = [
            ("engineer@driftwise.local", "ML Researcher", UserRole.ML_ENGINEER.value, "ML Research Lab"),
            ("reviewer@driftwise.local", "Dr. B. Sreedhar (Reviewer)", UserRole.REVIEWER.value, "Faculty Governance"),
            ("operator@driftwise.local", "Edge Device Operator", UserRole.DEVICE_OPERATOR.value, "IoT Lab"),
            ("viewer@driftwise.local", "Project Viewer", UserRole.VIEWER.value, "CSE Capstone"),
        ]
        for email, name, role, dept in demo_users:
            if not db.query(User).filter(User.email == email).first():
                db.add(
                    User(
                        email=email,
                        full_name=name,
                        role=role,
                        password_hash=hash_password("DriftwiseDemo!2026"),
                        department=dept,
                        is_active=True,
                    )
                )
        db.flush()

        # Register 2 simulated ESP32 devices and 1 physical hardware placeholder
        sim1 = Device(
            device_uid="ESP32-SIM-01",
            name="Virtual Node 01 (SIMULATED)",
            device_type="ESP32-WROOM-32",
            hardware_profile="ESP32-WROOM-32",
            is_simulated=True,
            location="Smart Building Lab — Zone A (Simulated)",
            connection_status="online",
            pairing_status="paired",
            firmware_version="1.2.0-sim",
            last_seen_at=datetime.now(timezone.utc),
            sensor_config={"interval_s": 10, "sensors": ["temperature", "humidity", "pressure", "gas_resistance", "light_lux", "motion_accel"]},
        )
        sim2 = Device(
            device_uid="ESP32-SIM-02",
            name="Virtual Node 02 (SIMULATED)",
            device_type="ESP32-WROOM-32",
            hardware_profile="ESP32-WROOM-32",
            is_simulated=True,
            location="Smart Building Lab — Zone B (Simulated)",
            connection_status="online",
            pairing_status="unpaired",
            firmware_version="1.2.0-sim",
            last_seen_at=datetime.now(timezone.utc),
            sensor_config={"interval_s": 10, "sensors": ["temperature", "humidity", "pressure", "gas_resistance", "light_lux", "motion_accel"]},
        )
        hw1 = Device(
            device_uid="ESP32-HW-01",
            name="Physical ESP32-WROOM-32 Board (Hardware Target)",
            device_type="ESP32-WROOM-32",
            hardware_profile="ESP32-WROOM-32",
            is_simulated=False,
            location="CSE Hardware Bench (Awaiting Physical Board)",
            connection_status="offline",
            pairing_status="unpaired",
            firmware_version="1.0.0-tflm-ready",
            sensor_config={"i2c_sda": 21, "i2c_scl": 22, "sensors": ["BME680", "BH1750", "MPU6050"]},
        )
        db.add_all([sim1, sim2, hw1])
        db.flush()

        # Generate synthetic demo dataset and preprocess
        sample_csv = settings.samples_dir / "synthetic_bristol_demo.csv"
        _generate_synthetic_bristol_csv(sample_csv, n_rows=320)
        sha = compute_sha256(sample_csv)
        schema_info = infer_csv_schema(sample_csv)
        quality = validate_dataset_quality(
            sample_csv,
            timestamp_column="timestamp",
            numeric_columns=["temperature", "humidity", "pressure", "gas_resistance", "light_lux", "motion_accel"],
            device_id_column="device_uid",
        )

        ds = Dataset(
            name="Synthetic Multi-Sensor Indoor Demo [SYNTHETIC]",
            description="Clearly marked SYNTHETIC demonstration dataset following the 6-channel indoor environmental schema. Not the actual University of Bristol dataset.",
            source_type="synthetic_demo",
            is_synthetic=True,
            created_by=admin.id,
        )
        db.add(ds)
        db.flush()

        proc_npz = settings.processed_dir / f"{ds.id}_v1.npz"
        proc_csv = settings.processed_dir / f"{ds.id}_v1_clean.csv"
        feat_cols = ["temperature", "humidity", "pressure", "gas_resistance", "light_lux", "motion_accel"]
        prep_report = preprocess_and_window(
            sample_csv,
            proc_npz,
            proc_csv,
            timestamp_column="timestamp",
            device_id_column="device_uid",
            feature_columns=feat_cols,
            target_column="temperature",
            missing_strategy="linear",
            normalization="standard",
            window_size=24,
            horizon=1,
        )

        ds_ver = DatasetVersion(
            dataset_id=ds.id,
            version_tag="v1.0-synthetic",
            file_path=str(sample_csv),
            processed_file_path=str(proc_npz),
            sha256_fingerprint=sha,
            row_count=schema_info["row_count"],
            column_count=schema_info["column_count"],
            inferred_schema=schema_info,
            timestamp_column="timestamp",
            device_id_column="device_uid",
            target_column="temperature",
            feature_columns=feat_cols,
            quality_report=quality,
            preprocessing_config=prep_report,
            split_boundaries=prep_report["split_boundaries"],
        )
        db.add(ds_ver)
        db.flush()

        # Train genuine initial TCN model so dashboard, simulator, and governance start operational
        import numpy as np
        npz = np.load(proc_npz, allow_pickle=True)
        model_path = settings.models_dir / "v1.0.0-tcn.keras"
        hyperparams = {
            "channels": [24, 24, 16],
            "kernel_size": 3,
            "dilation_rates": [1, 2, 4],
            "dropout_rate": 0.1,
            "epochs": 18,
            "batch_size": 32,
            "learning_rate": 0.0025,
        }
        train_res = train_and_evaluate_tcn(
            X_train=npz["X_train"],
            y_train=npz["y_train"],
            X_val=npz["X_val"],
            y_val=npz["y_val"],
            X_test=npz["X_test"],
            y_test=npz["y_test"],
            feature_columns=feat_cols,
            target_column="temperature",
            scaler_stats=prep_report["scaler_stats"],
            artifact_path=model_path,
            hyperparameters=hyperparams,
            random_seed=42,
        )

        mdl = ModelVersion(
            version="v1.0.0-tcn",
            architecture="TCN-Residual-Dilated",
            dataset_version_id=ds_ver.id,
            dataset_fingerprint=sha,
            target_column="temperature",
            feature_columns=feat_cols,
            window_size=24,
            horizon=1,
            hyperparameters=hyperparams,
            scaler_params=prep_report["scaler_stats"],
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
            artifact_path=str(model_path),
            status="deployed",
            approved_by=admin.id,
            approved_at=datetime.now(timezone.utc),
            deployed_at=datetime.now(timezone.utc),
            created_by=admin.id,
        )
        db.add(mdl)
        db.flush()
        mdl.quality_gate_results = evaluate_quality_gates(db, mdl)

        # Update active detector threshold from validation calibration
        cfg = db.query(DriftDetectorConfig).filter(DriftDetectorConfig.is_active.is_(True)).first()
        if cfg and mdl.error_threshold_calibration:
            cfg.error_threshold = mdl.error_threshold_calibration

        trn = TrainingRun(
            dataset_version_id=ds_ver.id,
            model_version_id=mdl.id,
            run_type="initial",
            status="completed",
            hyperparameters=hyperparams,
            random_seed=42,
            loss_history=train_res["loss_history"],
            metrics={"mae": train_res["mae"], "rmse": train_res["rmse"]},
            baseline_metrics=train_res["baseline_metrics"],
            duration_seconds=train_res["duration_seconds"],
            created_by=admin.id,
            finished_at=datetime.now(timezone.utc),
        )
        db.add(trn)
        db.flush()
        mdl.training_run_id = trn.id

        sim1.active_model_version_id = mdl.id
        sim2.active_model_version_id = mdl.id

        db.add(
            GovernanceReview(
                model_version_id=mdl.id,
                reviewer_id=admin.id,
                decision="deployed",
                reason="Initial baseline TCN trained on synthetic demo dataset and passed quality gates.",
                gate_snapshot=mdl.quality_gate_results,
            )
        )
        db.add(
            Deployment(
                model_version_id=mdl.id,
                device_id=sim1.id,
                target_mode="simulator",
                status="active",
                deployed_by=admin.id,
                notes="Initial seeded deployment to virtual ESP32 simulator.",
            )
        )
        db.add(
            Experiment(
                name="Baseline TCN Training (Synthetic Demo)",
                experiment_type="training",
                dataset_version_id=ds_ver.id,
                dataset_fingerprint=sha,
                model_version_id=mdl.id,
                scenario="baseline_synthetic",
                random_seed=42,
                parameters=hyperparams,
                metrics={"mae": train_res["mae"], "rmse": train_res["rmse"], **train_res["baseline_metrics"]},
                resource_metrics={"model_size_bytes": train_res["model_size_bytes"], "inference_latency_ms": train_res["inference_latency_ms"]},
                logs=["Bootstrapped synthetic dataset", "Chronological 70/15/15 split", f"Trained {mdl.version}"],
                status="completed",
                is_simulated=True,
                created_by=admin.id,
                finished_at=datetime.now(timezone.utc),
            )
        )

        # Seed 30 replay samples from historical training windows
        X_tr = npz["X_train"]
        y_tr = npz["y_train"]
        step = max(1, len(X_tr) // 30)
        for idx in range(0, min(len(X_tr), 30 * step), step):
            add_replay_sample(
                db,
                feature_window=X_tr[idx].tolist(),
                target_value=float(y_tr[idx]),
                device_id=sim1.id,
                dataset_version_id=ds_ver.id,
                model_version_id=mdl.id,
                retention_group="historical",
                is_simulated=True,
            )

        # Seed initial 28 telemetry rows on sim1 so simulator starts with warm window immediately!
        with open(sample_csv, "r", encoding="utf-8") as f:
            reader = list(csv.DictReader(f))[:28]
        for row in reader:
            db.add(
                TelemetryRecord(
                    device_id=sim1.id,
                    timestamp=datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")),
                    source="synthetic_seed",
                    is_simulated=True,
                    is_valid=True,
                    temperature=float(row["temperature"]),
                    humidity=float(row["humidity"]),
                    pressure=float(row["pressure"]),
                    gas_resistance=float(row["gas_resistance"]),
                    light_lux=float(row["light_lux"]),
                    motion_accel=float(row["motion_accel"]),
                    raw_payload=row,
                )
            )

        record_audit_event(
            db,
            actor=admin,
            action="system.demo_seeded",
            target_type="system",
            target_id=mdl.id,
            details={"model_version": mdl.version, "dataset_id": ds.id},
        )

    db.commit()
