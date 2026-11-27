# DRIFTWISE Architecture, Database ER & Model Lifecycle Diagrams

## 1. End-to-End Continual Edge Intelligence Pipeline

```mermaid
flowchart LR
    S["ESP32 / CSV / Drift Simulator"] --> ING["Unified Telemetry Ingestion & Validation"]
    ING --> PREP["Chronological Preprocessing & Normalization"]
    PREP --> TCN["Dilated Residual TCN Prediction"]
    TCN --> ERR["Prediction Error Stream"]
    ERR --> HDDM["HDDM-A Drift Detector"]
    HDDM -->|Normal| MON["Continuous Monitoring"]
    HDDM -->|Warning / Drift| RPL["Stratified Experience Replay Buffer"]
    RPL --> ADP["Continual Adaptation Trainer"]
    ADP --> CAND["Candidate TCN Model"]
    CAND --> GATE["Automated Quality Gates"]
    GATE --> GOV["Approval Room / QR Model Review"]
    GOV -->|Approved| REG["Model Registry (Deployed)"]
    REG --> INT8["TFLite Full-INT8 Quantization & C Header"]
    INT8 --> ESP["ESP32-WROOM-32 / Simulator"]
    ESP --> MON
```

## 2. Database Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    users ||--o{ audit_logs : performs
    users ||--o{ governance_reviews : decides
    devices ||--o{ telemetry_records : emits
    devices ||--o{ drift_events : triggers
    datasets ||--o{ dataset_versions : has
    dataset_versions ||--o{ training_runs : feeds
    dataset_versions ||--o{ model_versions : trains
    model_versions ||--o{ governance_reviews : reviewed_in
    model_versions ||--o{ deployments : deployed_via
    model_versions ||--o{ drift_events : monitored_on
    drift_events ||--o{ adaptation_jobs : initiates
    adaptation_jobs ||--o{ experiments : recorded_in
    experiments ||--o{ reports : generates
```

## 3. Governed Model Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> training: TCN Training / Adaptation
    training --> pending_review: Quality Gates Evaluated
    pending_review --> approved: Reviewer / Admin Approval (Console or QR)
    pending_review --> rejected: Reviewer / Admin Rejection (with Reason)
    approved --> deployed: Governed Deployment
    deployed --> archived: Superseded by Newer Approved Model
    deployed --> rolled_back: Governance Rollback
    rolled_back --> deployed: Prior Approved Model Restored
```
