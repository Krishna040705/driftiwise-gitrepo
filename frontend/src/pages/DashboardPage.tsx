import React from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  ArrowUpRight,
  Cpu,
  Database,
  Play,
  RefreshCw,
  ShieldAlert,
  Upload,
} from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { apiRequest } from "@/services/api";
import {
  Badge,
  Button,
  Card,
  DataTable,
  ErrorState,
  PageHeader,
  Skeleton,
  StatTile,
  StatusBadge,
} from "@/components/ui/Primitives";

export function DashboardPage() {
  const { data, isLoading, error, refetch, dataUpdatedAt } = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => apiRequest<any>("/dashboard/summary"),
    refetchInterval: 10_000,
  });

  const { data: activity = [] } = useQuery({
    queryKey: ["dashboard-activity"],
    queryFn: () => apiRequest<any[]>("/dashboard/activity?limit=8"),
    refetchInterval: 15_000,
  });

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-12 w-full" />
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }

  if (error || !data) {
    return <ErrorState message={(error as Error)?.message || "Failed to load operations dashboard"} onRetry={() => refetch()} />;
  }

  const series = (data.telemetry_series || []).map((pt: any) => ({
    ...pt,
    timeLabel: pt.timestamp ? new Date(pt.timestamp).toLocaleTimeString([], { hour12: false }) : "",
  }));

  return (
    <div className="space-y-5">
      <PageHeader
        title="Executive Operations Overview"
        subtitle={`Live continual edge intelligence status · Updated ${new Date(dataUpdatedAt).toLocaleTimeString([], { hour12: false })}`}
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={() => refetch()}>
              <RefreshCw className="w-3.5 h-3.5" /> Refresh
            </Button>
            <Link to="/datasets">
              <Button variant="secondary" size="sm">
                <Upload className="w-3.5 h-3.5" /> Upload CSV
              </Button>
            </Link>
            <Link to="/model-studio">
              <Button variant="secondary" size="sm">
                <Database className="w-3.5 h-3.5" /> Train TCN
              </Button>
            </Link>
            <Link to="/simulator">
              <Button size="sm">
                <Play className="w-3.5 h-3.5" /> Simulation Lab
              </Button>
            </Link>
          </>
        }
      />

      {/* Primary KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <StatTile
          label="Registered Devices"
          value={`${data.devices.online} / ${data.devices.total}`}
          meta={`${data.devices.offline} offline · ${data.ingestion.rate_per_min} rec/min`}
          badge={<StatusBadge status={data.devices.online > 0 ? "online" : "offline"} />}
        />
        <StatTile
          label="Deployed Model"
          value={data.deployed_model ? data.deployed_model.version : "None"}
          meta={
            data.deployed_model
              ? `MAE ${data.deployed_model.mae ?? "N/A"} · RMSE ${data.deployed_model.rmse ?? "N/A"} · ${data.deployed_model.inference_latency_ms ?? "?"} ms`
              : "No model deployed"
          }
          badge={data.deployed_model ? <StatusBadge status="deployed" /> : <Badge>unassigned</Badge>}
        />
        <StatTile
          label="HDDM Drift Monitor"
          value={String(data.drift.current_status).toUpperCase()}
          meta={`${data.drift.drift_events_count} drifts · ${data.drift.warning_events_count} warnings · ${data.drift.open_events_count} open`}
          badge={<StatusBadge status={data.drift.current_status} />}
        />
        <StatTile
          label="Governance Queue"
          value={data.governance.pending_candidates_count}
          meta={`Replay buffer: ${data.replay_buffer.total_samples}/${data.replay_buffer.capacity} (${data.replay_buffer.occupancy_pct}%)`}
          badge={
            data.governance.pending_candidates_count > 0 ? (
              <Badge variant="warning">Review Needed</Badge>
            ) : (
              <Badge variant="healthy">Clear</Badge>
            )
          }
        />
      </div>

      {/* Active Dataset & Freshness Strip */}
      <Card className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-[var(--text-muted)]">Active Dataset:</span>
          <span className="font-medium">{data.active_dataset?.name || "None"}</span>
          {data.active_dataset?.is_synthetic && <Badge variant="simulated">SYNTHETIC</Badge>}
          {data.active_dataset?.sha256_fingerprint && (
            <span className="font-mono text-[11px] text-[var(--text-muted)]">
              SHA-256: {data.active_dataset.sha256_fingerprint.slice(0, 16)}...
            </span>
          )}
        </div>
        <div className="text-[11px] font-mono text-[var(--text-muted)]">
          Latest Telemetry: {data.ingestion.latest_timestamp ? new Date(data.ingestion.latest_timestamp).toLocaleString() : "No records yet"}
        </div>
      </Card>

      {/* Time-Series & Prediction Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                Sensor Telemetry Stream (Temperature & Humidity)
              </h2>
              <p className="text-[11px] text-[var(--text-muted)]">Latest {series.length} validated readings (°C / % RH)</p>
            </div>
            <Link to="/telemetry" className="text-xs text-[var(--accent)] flex items-center gap-0.5 hover:underline">
              Inspect <ArrowUpRight className="w-3.5 h-3.5" />
            </Link>
          </div>
          <div className="h-60">
            {series.length === 0 ? (
              <div className="h-full flex items-center justify-center text-xs text-[var(--text-muted)]">
                No telemetry records ingested yet. Start Simulation Lab or post device telemetry.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border-default)" />
                  <XAxis dataKey="timeLabel" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 10 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="temperature" name="Temp (°C)" stroke="#4f46e5" dot={false} strokeWidth={2} />
                  <Line type="monotone" dataKey="humidity" name="Humidity (%)" stroke="#0d9488" dot={false} strokeWidth={1.75} />
                </LineChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                TCN Prediction vs Actual & Absolute Error
              </h2>
              <p className="text-[11px] text-[var(--text-muted)]">Real-time inference monitored by HDDM-A</p>
            </div>
            <Link to="/drift-monitor" className="text-xs text-[var(--accent)] flex items-center gap-0.5 hover:underline">
              Drift Monitor <ArrowUpRight className="w-3.5 h-3.5" />
            </Link>
          </div>
          <div className="h-60">
            {series.filter((s: any) => s.predicted_value !== null).length === 0 ? (
              <div className="h-full flex items-center justify-center text-xs text-[var(--text-muted)]">
                Predictions appear once {data.deployed_model?.version || "TCN"} accumulates a full input window.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={series.filter((s: any) => s.predicted_value !== null)}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border-default)" />
                  <XAxis dataKey="timeLabel" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 10 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="actual_value" name="Actual" stroke="#0f172a" dot={false} strokeWidth={1.75} />
                  <Line type="monotone" dataKey="predicted_value" name="Predicted (TCN)" stroke="#4f46e5" dot={false} strokeWidth={1.75} />
                  <Line type="monotone" dataKey="prediction_error" name="|Error|" stroke="#dc2626" dot={false} strokeWidth={1.5} />
                </LineChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>
      </div>

      {/* Device Health & Drift Timeline */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="p-4 lg:col-span-2">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
              <Cpu className="w-3.5 h-3.5" /> Edge Device Health
            </h2>
            <Link to="/devices" className="text-xs text-[var(--accent)] hover:underline">Manage Devices</Link>
          </div>
          <DataTable
            data={data.devices.items}
            pageSize={5}
            columns={[
              {
                key: "uid",
                header: "Device UID",
                render: (d: any) => (
                  <Link to={`/devices/${d.id}`} className="font-mono font-medium text-[var(--accent)] hover:underline">
                    {d.device_uid}
                  </Link>
                ),
              },
              {
                key: "mode",
                header: "Source",
                render: (d: any) => (d.is_simulated ? <Badge variant="simulated">SIMULATED</Badge> : <Badge variant="info">HARDWARE</Badge>),
              },
              { key: "status", header: "Status", render: (d: any) => <StatusBadge status={d.connection_status} /> },
              { key: "pair", header: "Pairing", render: (d: any) => <StatusBadge status={d.pairing_status} /> },
              { key: "fw", header: "Firmware", render: (d: any) => <span className="font-mono">{d.firmware_version}</span> },
            ]}
          />
        </Card>

        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
              <ShieldAlert className="w-3.5 h-3.5" /> Recent Drift Events
            </h2>
            <Link to="/drift-monitor" className="text-xs text-[var(--accent)] hover:underline">All Events</Link>
          </div>
          {data.drift.recent_events.length === 0 ? (
            <div className="py-8 text-center text-xs text-[var(--text-muted)]">
              No drift events detected yet. Run a drift scenario in Simulation Lab to test HDDM-A.
            </div>
          ) : (
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {data.drift.recent_events.map((ev: any) => (
                <Link
                  key={ev.id}
                  to={`/drift-events/${ev.id}`}
                  className="block p-2.5 rounded border border-[var(--border-default)] hover:bg-[var(--bg-subtle)]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <StatusBadge status={ev.event_type} />
                    <span className="font-mono text-[11px] text-[var(--text-muted)]">
                      err={ev.error_value}
                    </span>
                  </div>
                  <div className="flex items-center justify-between mt-1 text-[11px] text-[var(--text-muted)]">
                    <span>{ev.scenario_name || "Live Stream"}</span>
                    {ev.is_simulated && <Badge variant="simulated">SIM</Badge>}
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* Recent Experiments & Audit Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
              <Activity className="w-3.5 h-3.5" /> Recent Experiments
            </h2>
            <Link to="/experiments/reproducibility" className="text-xs text-[var(--accent)] hover:underline">Reproducibility Centre</Link>
          </div>
          <div className="divide-y divide-[var(--border-default)]">
            {data.recent_experiments.map((exp: any) => (
              <Link
                key={exp.id}
                to={`/experiments/${exp.id}`}
                className="py-2 flex items-center justify-between gap-2 hover:bg-[var(--bg-subtle)] px-1 rounded"
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium truncate">{exp.name}</div>
                  <div className="text-[11px] text-[var(--text-muted)] font-mono">
                    {exp.experiment_type} · MAE: {exp.metrics?.mae ?? "N/A"}
                  </div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {exp.is_simulated && <Badge variant="simulated">SIM</Badge>}
                  <StatusBadge status={exp.status} />
                </div>
              </Link>
            ))}
          </div>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Recent Governance & Audit Events
            </h2>
            <Link to="/audit" className="text-xs text-[var(--accent)] hover:underline">Full Trail</Link>
          </div>
          <div className="divide-y divide-[var(--border-default)]">
            {activity.map((a: any) => (
              <div key={a.id} className="py-2 flex items-center justify-between gap-2 text-xs">
                <div className="min-w-0">
                  <span className="font-mono text-[11px] font-medium">{a.action}</span>
                  <div className="text-[11px] text-[var(--text-muted)] truncate">
                    by {a.actor_email || "system"} · {a.target_type}
                  </div>
                </div>
                <span className="text-[10px] font-mono text-[var(--text-muted)] shrink-0">
                  {new Date(a.created_at).toLocaleTimeString([], { hour12: false })}
                </span>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
