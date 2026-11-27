export type UserRole = "admin" | "ml_engineer" | "reviewer" | "device_operator" | "viewer";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  role_label?: string;
  department?: string | null;
  is_active: boolean;
  last_login_at?: string | null;
  created_at: string;
}

export interface Device {
  id: string;
  device_uid: string;
  name: string;
  device_type: string;
  hardware_profile: string;
  is_simulated: boolean;
  location?: string | null;
  connection_status: string;
  is_enabled: boolean;
  pairing_status: string;
  last_seen_at?: string | null;
  firmware_version: string;
  active_model_version_id?: string | null;
  active_model_version?: string | null;
  sensor_config: Record<string, unknown>;
  total_telemetry_records?: number;
  invalid_telemetry_records?: number;
  created_at: string;
}

export interface ModelVersion {
  id: string;
  version: string;
  architecture: string;
  dataset_version_id?: string | null;
  dataset_fingerprint?: string | null;
  parent_model_id?: string | null;
  training_run_id?: string | null;
  target_column: string;
  feature_columns: string[];
  window_size: number;
  horizon: number;
  hyperparameters: Record<string, unknown>;
  mae?: number | null;
  rmse?: number | null;
  baseline_mae?: number | null;
  baseline_rmse?: number | null;
  inference_latency_ms?: number | null;
  model_size_bytes?: number | null;
  quantized_size_bytes?: number | null;
  estimated_ram_bytes?: number | null;
  estimated_flash_bytes?: number | null;
  post_drift_mae?: number | null;
  retention_forgetting_delta?: number | null;
  error_threshold_calibration?: number | null;
  evaluation_samples?: Array<{
    index: number;
    actual: number;
    predicted: number;
    error: number;
    persistence?: number;
  }>;
  artifact_path?: string | null;
  quantized_artifact_path?: string | null;
  header_artifact_path?: string | null;
  export_metadata?: Record<string, unknown>;
  status: string;
  quality_gate_results?: {
    all_passed?: boolean;
    checks?: Array<{
      name: string;
      passed: boolean;
      actual: unknown;
      limit: unknown;
      message: string;
    }>;
  };
  approved_by?: string | null;
  approved_at?: string | null;
  deployed_at?: string | null;
  created_at: string;
}

export interface DriftEvent {
  id: string;
  device_id?: string | null;
  model_version_id?: string | null;
  detector_variant: string;
  event_type: "warning" | "drift";
  status: string;
  is_simulated: boolean;
  scenario_name?: string | null;
  error_value: number;
  error_rate_indicator: number;
  threshold_used: number;
  sample_index: number;
  detection_delay_samples?: number | null;
  evidence: Record<string, unknown>;
  acknowledged_by?: string | null;
  acknowledged_at?: string | null;
  detected_at: string;
}

export interface Experiment {
  id: string;
  name: string;
  experiment_type: string;
  dataset_version_id?: string | null;
  dataset_version_tag?: string | null;
  dataset_fingerprint?: string | null;
  model_version_id?: string | null;
  model_version?: string | null;
  parent_model_id?: string | null;
  adaptation_job_id?: string | null;
  scenario?: string | null;
  random_seed: number;
  parameters: Record<string, unknown>;
  metrics: Record<string, unknown>;
  drift_summary: Record<string, unknown>;
  resource_metrics: Record<string, unknown>;
  logs: string[];
  status: string;
  is_simulated: boolean;
  started_at: string;
  finished_at?: string | null;
  linked_dataset?: Record<string, unknown> | null;
  linked_model?: Record<string, unknown> | null;
  linked_adaptation?: Record<string, unknown> | null;
  recent_drift_events?: Array<Record<string, unknown>>;
}
