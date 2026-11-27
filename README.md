# DRIFTWISE — Edge Intelligence & Model Governance Console

**Official Academic Project Title:**  
**Continual Multi-Sensor Edge Intelligence for ESP32 with Drift-Aware Model Governance**

**Institution:** Koneru Lakshmaiah Education Foundation (KLEF), Department of Computer Science and Engineering, Vaddeswaram, Andhra Pradesh, India  
**Project Cluster:** Cluster A – Software Systems Engineering  
**Faculty Guide:** Dr. B. Sreedhar  

**Team Members:**
1. Keerti Krishna Sreenivas S — `2300031039`
2. Dontula Sri Akhil — `2300033385`
3. Pesala Harshavardhan Sai — `2300033584`
4. Maramsetty Sai Aishwarya — `2300033118`
5. Chitrakavi Venkat — `2300032346`

*(Additional institutional fields such as team number or portal project ID can be configured in system settings without hardcoding.)*

---

## System Overview
DRIFTWISE implements a complete continual edge-intelligence lifecycle where distribution drift **never silently overwrites** a deployed model. Instead, every prediction error stream is monitored by **HDDM-A** (Hoeffding Drift Detection Method – Moving Average), triggering bounded **Experience Replay** and **Continual TCN Adaptation** to produce a **Candidate Model** evaluated on held-out chronological splits, gated by release checks, reviewed by an authorized faculty/reviewer (via console or single-use **QR Review Token**), exported to **Full-Integer INT8 TensorFlow Lite** (`model.tflite` + `model_data.h`), and deployed to virtual or physical **ESP32-WROOM-32** nodes.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the System Architecture, Database ER, and Model Lifecycle diagrams.

---

## Quick Start

### Option A: Docker Compose (Recommended for PostgreSQL + Mosquitto)
```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
```
- Frontend Console: `http://localhost:5173`
- Backend OpenAPI Docs: `http://localhost:8000/docs`
- Health Check: `http://localhost:8000/health`
- Backend Logs: `docker compose logs -f backend`
- Run Backend Tests in Container: `docker compose exec backend pytest -q`
- Orderly Shutdown: `docker compose down`  
  *(Warning: `docker compose down -v` removes persistent database and artefact volumes and deletes local data.)*

### Option B: Local Native Execution (Windows PowerShell / Linux / macOS)
1. Copy `.env.example` to `.env` (defaults to local SQLite `driftwise.db` if PostgreSQL is not installed).
2. Backend setup:
   ```powershell
   cd backend
   .\.venv\Scripts\alembic.exe upgrade head
   .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
   ```
3. Frontend setup:
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
4. Or run `.\scripts\start-dev.ps1` on Windows.

---

## Authentication & Role-Based Access Control
On initial startup, DRIFTWISE creates the bootstrap administrator from `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` in `.env` (defaults in `.env.example`: `admin@driftwise.local` / `ChangeMeAdmin!2026`). When `SEED_DEMO_DATA=true`, clearly labelled synthetic demonstration data and role accounts (`engineer@driftwise.local`, `reviewer@driftwise.local`, `operator@driftwise.local`, `viewer@driftwise.local`) are seeded for local evaluation. **Change all default credentials before any non-local deployment.**

| Role | Capabilities |
| :--- | :--- |
| `admin` | Full system access, user management, settings, governance, and audit logs |
| `ml_engineer` | CSV dataset lab, preprocessing, TCN training, adaptation jobs, INT8 export |
| `reviewer` | Approval Room inspection, QR model review, approve/reject/deploy/rollback |
| `device_operator` | Device registration, QR device pairing, telemetry inspection, simulator control |
| `viewer` | Read-only access to dashboards, experiments, and reports |

---

## Faculty Live Demonstration Walkthrough
1. Sign in at `http://localhost:5173/login` as Administrator or Reviewer/ML Engineer.
2. Inspect **Executive Operations Overview** (`/dashboard`) showing active devices, deployed TCN `v1.0.0-tcn`, and HDDM-A status.
3. Open **Devices** (`/devices`) to verify clearly labelled `SIMULATED` virtual ESP32 nodes vs `HARDWARE` ESP32-WROOM-32 targets.
4. Open **Datasets** (`/datasets`), inspect the synthetic indoor dataset (or upload a real CSV), check quality metrics, and run chronological preprocessing.
5. Open **Model Studio** (`/model-studio`) to train a causal dilated residual TCN and compare MAE/RMSE against Persistence & Ridge baselines.
6. Open **Live Drift Simulation Lab** (`/simulator`), select `ESP32-SIM-01`, switch scenario to **Sudden Temperature Shift**, and inject/stream observations.
7. Watch **Prediction Error** spike, **HDDM-A** transition through `WARNING` to `DRIFT`, and new samples enter the **Replay Buffer**.
8. Click **Trigger Continual Adaptation** to train a candidate model using stratified historical replay + recent drifted observations.
9. Open **QR Center** (`/qr-center`) to generate a single-use **Model Review QR** (or inspect directly in **Approval Room** `/governance/approval-room`).
10. Sign in as `reviewer@driftwise.local` to verify RBAC enforcement, inspect side-by-side metrics and quality gates, approve with a reason, and deploy (or test **Rollback**).
11. Open **Edge Deployment** (`/edge-export`) to export Full-Integer **INT8 TFLite** (`model.tflite` + `model_data.h` C++ header + equivalence report).
12. Open **Experiment Reproducibility Centre** (`/experiments/reproducibility`) and **Reports** (`/reports`) to export PDF summaries, metrics CSVs, and audit logs.

---

## Automated Testing
Run all backend unit, integration, and full end-to-end tests plus frontend build and Vitest checks:
- Windows: `.\scripts\run-tests.ps1`
- Linux/macOS: `./scripts/run-tests.sh`

---

## Known Limitations & Hardware Validation Checklist
1. **Physical ESP32-WROOM-32 Hardware Execution:** The backend verifies TFLite INT8 quantization and inference equivalence via `tf.lite.Interpreter` on CPU, and generates `model_data.h` for `firmware/esp32`. Physical board flashing (`pio run --target upload`) and on-chip TFLite Micro execution must be validated on actual ESP32-WROOM-32 hardware with connected I2C sensors (see [firmware/esp32/README.md](firmware/esp32/README.md)).
2. **University of Bristol Dataset:** The platform does not bundle the proprietary/external University of Bristol dataset or fabricate its experimental counts; users upload CSVs directly in **Sensor Dataset Lab**, while seeded data is explicitly marked `SYNTHETIC`.
3. **Database Engine:** Docker Compose runs PostgreSQL 16; local Windows execution without Docker falls back seamlessly to SQLite via `DATABASE_URL` in `.env`.
4. **PostgreSQL Backup:** In Docker Compose deployments, back up the database with:
   `docker compose exec postgres pg_dump -U driftwise driftwise > driftwise_backup.sql`
"# driftiwise-gitrepo" 
