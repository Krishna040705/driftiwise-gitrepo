from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import math
from pathlib import Path
import random

from fastapi.testclient import TestClient
import numpy as np
import pytest

from app.core.config import settings
from app.db.base import Base, SessionLocal, engine
from app.main import app
from app.ml.tcn import build_tcn_model, train_and_evaluate_tcn
from app.models.entities import QRToken
from app.services.drift.hddm import HDDMA
from app.services.preprocessing.pipeline import (
    infer_csv_schema,
    preprocess_and_window,
    validate_dataset_quality,
)
from app.services.quantization.exporter import export_model_int8
from app.services.replay.buffer import (
    add_replay_sample,
    clear_replay_buffer,
    get_replay_stats,
    sample_for_adaptation,
)


def _make_csv(path: Path, n_rows: int = 160, include_issues: bool = False) -> None:
    rng = random.Random(7)
    start = datetime(2026, 2, 1, 10, 0, 0, tzinfo=timezone.utc)
    lines = ["timestamp,device_uid,temperature,humidity,pressure,gas_resistance,light_lux,motion_accel"]
    for i in range(n_rows):
        ts = (start + timedelta(seconds=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        temp = 22.0 + 1.5 * math.sin(i * 0.1) + rng.gauss(0, 0.1)
        hum = 46.0 + rng.gauss(0, 0.3)
        pres = 1013.0 + rng.gauss(0, 0.1)
        gas = 235.0 + rng.gauss(0, 1.0)
        lux = 300.0 + rng.gauss(0, 5.0)
        mot = abs(rng.gauss(0.1, 0.02))
        if include_issues and i == 5:
            lines.append(f"{ts},ESP32-TEST,bad_num,{hum:.2f},{pres:.2f},{gas:.2f},{lux:.2f},{mot:.3f}")
            lines.append(f"{ts},ESP32-TEST,bad_num,{hum:.2f},{pres:.2f},{gas:.2f},{lux:.2f},{mot:.3f}")  # duplicate
        else:
            lines.append(f"{ts},ESP32-TEST,{temp:.3f},{hum:.3f},{pres:.3f},{gas:.3f},{lux:.2f},{mot:.4f}")
    path.write_text("\n".join(lines), encoding="utf-8")


# ---------------- UNIT TESTS ----------------

def test_csv_validation_and_chronological_preprocessing(tmp_path: Path):
    csv_path = tmp_path / "sensor_test.csv"
    _make_csv(csv_path, n_rows=140, include_issues=True)

    schema = infer_csv_schema(csv_path)
    assert schema["row_count"] == 141
    assert "timestamp" in schema["timestamp_candidates"]

    quality = validate_dataset_quality(
        csv_path,
        timestamp_column="timestamp",
        numeric_columns=["temperature", "humidity", "pressure"],
        device_id_column="device_uid",
    )
    assert quality["duplicate_rows"] >= 1
    assert quality["invalid_numeric_counts"]["temperature"] == 2

    npz_path = tmp_path / "proc.npz"
    clean_csv = tmp_path / "clean.csv"
    report = preprocess_and_window(
        csv_path,
        npz_path,
        clean_csv,
        timestamp_column="timestamp",
        device_id_column="device_uid",
        feature_columns=["temperature", "humidity", "pressure", "gas_resistance"],
        target_column="temperature",
        missing_strategy="linear",
        normalization="standard",
        window_size=12,
        horizon=1,
    )
    splits = report["split_boundaries"]
    assert splits["duplicates_removed"] if "duplicates_removed" in splits else report["duplicates_removed"] >= 1
    # Verify chronological ordering: train end <= val start <= val end <= test start
    assert splits["train_time_range"][1] <= splits["val_time_range"][0]
    assert splits["val_time_range"][1] <= splits["test_time_range"][0]

    npz = np.load(npz_path, allow_pickle=True)
    assert npz["X_train"].shape[1:] == (12, 4)
    assert len(npz["X_val"]) > 0
    assert len(npz["X_test"]) > 0


def test_tcn_architecture_training_and_int8_export(tmp_path: Path):
    model = build_tcn_model(window_size=12, num_features=4, channels=[8, 8], dilation_rates=[1, 2])
    assert model.input_shape == (None, 12, 4)
    assert model.output_shape == (None, 1)

    rng = np.random.default_rng(42)
    X_tr = rng.normal(0, 1, size=(60, 12, 4)).astype(np.float32)
    y_tr = (22.0 + X_tr[:, -1, 0] * 1.5).astype(np.float32)
    X_val = rng.normal(0, 1, size=(20, 12, 4)).astype(np.float32)
    y_val = (22.0 + X_val[:, -1, 0] * 1.5).astype(np.float32)
    X_te = rng.normal(0, 1, size=(20, 12, 4)).astype(np.float32)
    y_te = (22.0 + X_te[:, -1, 0] * 1.5).astype(np.float32)

    keras_path = tmp_path / "test_tcn.keras"
    res = train_and_evaluate_tcn(
        X_train=X_tr,
        y_train=y_tr,
        X_val=X_val,
        y_val=y_val,
        X_test=X_te,
        y_test=y_te,
        feature_columns=["temperature", "humidity", "pressure", "gas"],
        target_column="temperature",
        scaler_stats={"method": "standard", "features": {"temperature": {"mean": 22.0, "std": 1.5}}},
        artifact_path=keras_path,
        hyperparameters={"channels": [8, 8], "dilation_rates": [1, 2], "epochs": 3, "batch_size": 16},
        random_seed=42,
    )
    assert keras_path.exists()
    assert res["mae"] >= 0.0
    assert res["inference_latency_ms"] > 0.0
    assert res["calibrated_error_threshold"] > 0.0

    tflite_path = tmp_path / "test_int8.tflite"
    header_path = tmp_path / "model_data.h"
    zip_path = tmp_path / "bundle.zip"
    manifest = export_model_int8(
        keras_model_path=keras_path,
        calibration_data=X_tr,
        eval_X=X_val,
        eval_y=y_val,
        output_tflite_path=tflite_path,
        output_header_path=header_path,
        output_zip_path=zip_path,
        model_version="v-test",
        calibration_fingerprint="abc123",
        target_column="temperature",
        feature_columns=["temperature", "humidity", "pressure", "gas"],
    )
    assert tflite_path.exists()
    assert header_path.exists()
    assert zip_path.exists()
    assert manifest["quantization_type"] == "FULL_INT8"
    assert manifest["quantized_size_bytes"] > 0
    assert "g_driftwise_model_tflite" in header_path.read_text(encoding="utf-8")


def test_hddm_a_stable_warning_and_drift():
    det = HDDMA(drift_confidence=0.001, warning_confidence=0.01, error_threshold=1.0, min_samples=10)
    # 1. Stable stream: errors well below threshold -> no warning or drift
    for _ in range(80):
        res = det.update_from_error(0.2)
        assert res.status == "normal"

    # 2. Controlled distribution shift: errors exceed threshold -> warning first, then drift
    statuses = []
    for _ in range(60):
        res = det.update_from_error(4.0)
        statuses.append(res.status)
    assert "warning" in statuses, "HDDM-A must raise warning state before/during shift"
    assert "drift" in statuses, "HDDM-A must detect drift under sustained error exceedance"


def test_replay_buffer_capacity_and_sampling():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        clear_replay_buffer(db)
        for i in range(15):
            add_replay_sample(
                db,
                feature_window=[[float(i), 1.0]] * 4,
                target_value=20.0 + i,
                retention_group="historical" if i < 6 else "recent",
                capacity=10,
            )
        stats = get_replay_stats(db, capacity=10)
        assert stats["total_samples"] == 10
        assert stats["historical_samples"] >= 4

        X_s, y_s, h_cnt, r_cnt = sample_for_adaptation(db, max_historical=5, max_recent=5, expected_shape=(4, 2))
        assert X_s.shape[1:] == (4, 2)
        assert len(y_s) == h_cnt + r_cnt > 0
        clear_replay_buffer(db)
        db.commit()
    finally:
        db.close()


# ---------------- END-TO-END & API INTEGRATION TESTS ----------------

def test_full_end_to_end_platform_workflow():
    with TestClient(app) as client:
        # 1. Login as bootstrap admin
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": settings.BOOTSTRAP_ADMIN_EMAIL, "password": settings.BOOTSTRAP_ADMIN_PASSWORD},
        )
        assert login_res.status_code == 200
        admin_token = login_res.json()["access_token"]
        admin_hdr = {"Authorization": f"Bearer {admin_token}"}

        # Login as viewer and ml_engineer and reviewer to verify RBAC
        eng_token = client.post(
            "/api/v1/auth/login",
            json={"email": "engineer@driftwise.local", "password": "DriftwiseDemo!2026"},
        ).json()["access_token"]
        rev_token = client.post(
            "/api/v1/auth/login",
            json={"email": "reviewer@driftwise.local", "password": "DriftwiseDemo!2026"},
        ).json()["access_token"]
        view_token = client.post(
            "/api/v1/auth/login",
            json={"email": "viewer@driftwise.local", "password": "DriftwiseDemo!2026"},
        ).json()["access_token"]

        # RBAC check: viewer cannot upload datasets or create devices
        assert client.post("/api/v1/devices", json={"device_uid": "DENY-1", "name": "Deny"}, headers={"Authorization": f"Bearer {view_token}"}).status_code == 403

        # 2. Dashboard summary works
        dash = client.get("/api/v1/dashboard/summary", headers=admin_hdr)
        assert dash.status_code == 200
        assert dash.json()["deployed_model"] is not None

        # 3. Register virtual device & test invalid telemetry rejection
        dev_res = client.post(
            "/api/v1/devices",
            json={"device_uid": "ESP32-E2E-01", "name": "E2E Virtual Node", "is_simulated": True},
            headers=admin_hdr,
        )
        assert dev_res.status_code == 201
        dev_id = dev_res.json()["id"]

        bad_tel = client.post(
            f"/api/v1/devices/{dev_id}/telemetry",
            json={"temperature": 999.0, "is_simulated": True},
            headers=admin_hdr,
        )
        assert bad_tel.status_code == 422

        # 4. Upload CSV dataset -> preprocess -> train TCN
        csv_buf = io.StringIO()
        csv_buf.write("timestamp,device_uid,temperature,humidity,pressure,gas_resistance,light_lux,motion_accel\n")
        t0 = datetime(2026, 3, 1, 0, 0, 0, tzinfo=timezone.utc)
        for i in range(120):
            ts = (t0 + timedelta(seconds=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            csv_buf.write(f"{ts},ESP32-E2E-01,{22 + math.sin(i*0.1):.3f},{45 + math.cos(i*0.1):.3f},1012.0,235.0,300.0,0.1\n")

        up_res = client.post(
            "/api/v1/datasets/upload",
            files={"file": ("e2e_test.csv", csv_buf.getvalue().encode("utf-8"), "text/csv")},
            data={"name": "E2E Sensor CSV [SYNTHETIC]", "is_synthetic": "true"},
            headers={"Authorization": f"Bearer {eng_token}"},
        )
        assert up_res.status_code == 201
        ds_id = up_res.json()["id"]

        prep_res = client.post(
            f"/api/v1/datasets/{ds_id}/preprocess",
            json={
                "timestamp_column": "timestamp",
                "device_id_column": "device_uid",
                "target_column": "temperature",
                "feature_columns": ["temperature", "humidity", "pressure", "gas_resistance", "light_lux", "motion_accel"],
                "window_size": 12,
                "horizon": 1,
            },
            headers={"Authorization": f"Bearer {eng_token}"},
        )
        assert prep_res.status_code == 200
        dsv_id = prep_res.json()["version"]["id"]

        train_res = client.post(
            "/api/v1/models/train",
            json={"dataset_version_id": dsv_id, "epochs": 3, "channels": [8, 8], "dilation_rates": [1, 2]},
            headers={"Authorization": f"Bearer {eng_token}"},
        )
        assert train_res.status_code == 201
        trained_model_id = train_res.json()["model"]["id"]

        # 5. Simulate stable stream then sudden temperature shift on primary seeded virtual device
        devices_list = client.get("/api/v1/devices", headers=admin_hdr).json()
        sim1 = next(d for d in devices_list if d["device_uid"] == "ESP32-SIM-01")

        stable_res = client.post(
            "/api/v1/simulator/step",
            json={"device_id": sim1["id"], "scenario": "stable_environment", "steps": 8},
            headers=admin_hdr,
        )
        assert stable_res.status_code == 200

        step_res = client.post(
            "/api/v1/simulator/step",
            json={"device_id": sim1["id"], "scenario": "sudden_temperature_shift", "steps": 25},
            headers=admin_hdr,
        )
        assert step_res.status_code == 200
        events_res = client.get(f"/api/v1/drift/events?device_id={sim1['id']}", headers=admin_hdr)
        assert events_res.status_code == 200
        assert len(events_res.json()) > 0
        drift_event_id = events_res.json()[0]["id"]

        # 6. Trigger continual adaptation -> creates candidate WITHOUT overwriting deployed
        adapt_res = client.post(
            "/api/v1/adaptation/start",
            json={"drift_event_id": drift_event_id, "device_id": sim1["id"], "epochs": 3},
            headers={"Authorization": f"Bearer {eng_token}"},
        )
        assert adapt_res.status_code == 200
        cand_id = adapt_res.json()["candidate_model_id"]
        assert cand_id is not None

        # 7. Governance RBAC & QR Model Review workflow
        # ML engineer cannot approve
        assert client.post(
            f"/api/v1/registry/{cand_id}/approve",
            json={"reason": "Attempt unauthorized self-approval"},
            headers={"Authorization": f"Bearer {eng_token}"},
        ).status_code == 403

        # Generate Model Review QR & consume as Reviewer
        qr_rev = client.post(
            "/api/v1/qr/model-review",
            json={"model_version_id": cand_id, "expires_minutes": 15},
            headers={"Authorization": f"Bearer {eng_token}"},
        )
        assert qr_rev.status_code == 201
        qr_token = qr_rev.json()["token"]

        consume_res = client.post(
            "/api/v1/qr/consume",
            json={"token": qr_token, "decision": "approved", "reason": "Verified post-drift recovery and quality gates."},
            headers={"Authorization": f"Bearer {rev_token}"},
        )
        assert consume_res.status_code == 200
        assert consume_res.json()["status"] == "approved"

        # Single-use QR replay must fail!
        replay_qr = client.post(
            "/api/v1/qr/consume",
            json={"token": qr_token, "decision": "approved", "reason": "Replay attempt"},
            headers={"Authorization": f"Bearer {rev_token}"},
        )
        assert replay_qr.status_code == 400

        # QR expiry enforcement check
        qr_pair = client.post(
            "/api/v1/qr/device-pairing",
            json={"device_id": dev_id, "expires_minutes": 5},
            headers=admin_hdr,
        )
        assert qr_pair.status_code == 201
        pair_token = qr_pair.json()["token"]
        db = SessionLocal()
        try:
            row = db.query(QRToken).filter(QRToken.token == pair_token).first()
            row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            db.commit()
        finally:
            db.close()
        assert client.post("/api/v1/qr/validate", json={"token": pair_token}, headers=admin_hdr).status_code == 400

        # Deploy approved candidate -> then test rollback!
        dep_res = client.post(
            f"/api/v1/registry/{cand_id}/deploy",
            json={"target_mode": "simulator", "notes": "Promote adapted candidate"},
            headers={"Authorization": f"Bearer {rev_token}"},
        )
        assert dep_res.status_code == 200
        assert dep_res.json()["status"] == "deployed"

        rb_res = client.post(
            f"/api/v1/registry/{cand_id}/rollback",
            json={"reason": "E2E rollback verification test"},
            headers={"Authorization": f"Bearer {rev_token}"},
        )
        assert rb_res.status_code == 200
        assert rb_res.json()["status"] == "deployed"

        # 8. INT8 Quantization export & package download
        exp_res = client.post(
            "/api/v1/edge/export",
            json={"model_version_id": trained_model_id},
            headers={"Authorization": f"Bearer {eng_token}"},
        )
        assert exp_res.status_code == 200
        assert exp_res.json()["manifest"]["quantized_size_bytes"] > 0

        pkg_dl = client.get(f"/api/v1/edge/exports/{trained_model_id}/download", headers=admin_hdr)
        assert pkg_dl.status_code == 200

        # 9. Report generation (PDF & CSV) & download
        rpt_res = client.post(
            "/api/v1/reports/generate",
            json={"report_type": "experiment_pdf"},
            headers=admin_hdr,
        )
        assert rpt_res.status_code == 201
        rpt_id = rpt_res.json()["id"]
        assert client.get(f"/api/v1/reports/{rpt_id}/download", headers=admin_hdr).status_code == 200

        # 10. Verify audit log captured lifecycle
        audit_res = client.get("/api/v1/audit", headers=admin_hdr)
        assert audit_res.status_code == 200
        actions = {a["action"] for a in audit_res.json()}
        assert "governance.model_deployed" in actions
        assert "governance.model_rolled_back" in actions
        assert "edge.int8_exported" in actions
