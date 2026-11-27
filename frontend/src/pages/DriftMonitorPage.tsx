import React, { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, CheckCircle2, Settings2 } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { apiRequest } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  DataTable,
  PageHeader,
  Skeleton,
  StatTile,
  StatusBadge,
} from "@/components/ui/Primitives";
import type { DriftEvent } from "@/types";

export function DriftMonitorPage() {
  const { user, selectedDeviceId, addToast } = useAppStore();
  const qc = useQueryClient();

  const { data: statusData, isLoading } = useQuery<any>({
    queryKey: ["drift-status", selectedDeviceId],
    queryFn: () => apiRequest(`/drift/status${selectedDeviceId ? `?device_id=${selectedDeviceId}` : ""}`),
    refetchInterval: 5_000,
  });

  const { data: events = [] } = useQuery<DriftEvent[]>({
    queryKey: ["drift-events"],
    queryFn: () => apiRequest("/drift/events"),
    refetchInterval: 5_000,
  });

  const [driftConf, setDriftConf] = useState("0.001");
  const [warnConf, setWarnConf] = useState("0.005");
  const [errThresh, setErrThresh] = useState("1.5");

  React.useEffect(() => {
    if (statusData?.detector) {
      setDriftConf(String(statusData.detector.drift_confidence));
      setWarnConf(String(statusData.detector.warning_confidence));
      setErrThresh(String(statusData.detector.error_threshold));
    }
  }, [statusData?.detector?.error_threshold]);

  const updateCfgMut = useMutation({
    mutationFn: () =>
      apiRequest("/drift/config", {
        method: "PATCH",
        body: JSON.stringify({
          drift_confidence: Number(driftConf),
          warning_confidence: Number(warnConf),
          error_threshold: Number(errThresh),
        }),
      }),
    onSuccess: () => {
      addToast({ title: "HDDM-A configuration updated", variant: "success" });
      qc.invalidateQueries({ queryKey: ["drift-status"] });
    },
    onError: (e: any) => addToast({ title: "Config update failed", description: e.message, variant: "error" }),
  });

  const ackMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/drift/events/${id}/acknowledge`, { method: "POST" }),
    onSuccess: () => {
      addToast({ title: "Drift event acknowledged", variant: "success" });
      qc.invalidateQueries({ queryKey: ["drift-events"] });
      qc.invalidateQueries({ queryKey: ["drift-events-open"] });
    },
  });

  if (isLoading || !statusData) return <Skeleton className="h-64 w-full" />;

  const det = statusData.detector;
  const rt = statusData.runtime;
  const errSeries = (statusData.error_stream || []).map((r: any) => ({
    ...r,
    timeLabel: new Date(r.timestamp).toLocaleTimeString([], { hour12: false }),
  }));
  const canConfig = user && ["admin", "ml_engineer"].includes(user.role);

  return (
    <div className="space-y-5">
      <PageHeader
        title="HDDM-A Drift Monitor"
        subtitle="Hoeffding Drift Detection Method (Moving Average) tracking prediction error exceedances against validation-calibrated bounds."
        actions={<StatusBadge status={rt.status || "normal"} />}
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatTile label="Detector Variant" value={det.variant} meta={det.calibration_source} />
        <StatTile label="Error Threshold" value={det.error_threshold} meta={`α_drift=${det.drift_confidence} · α_warn=${det.warning_confidence}`} />
        <StatTile label="Current Indicator Mean" value={rt.current_mean ?? 0} meta={`Min mean: ${rt.min_mean ?? 0}`} />
        <StatTile label="Total Recorded Events" value={events.length} meta={`${events.filter((e) => e.status === "open").length} unacknowledged`} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="p-4 lg:col-span-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3 flex items-center gap-1.5">
            <Activity className="w-3.5 h-3.5" /> Prediction Error Stream vs Calibrated Threshold
          </h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={errSeries}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-default)" />
                <XAxis dataKey="timeLabel" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 10 }} />
                <Tooltip />
                <ReferenceLine y={det.error_threshold} stroke="#d97706" strokeDasharray="4 4" label={{ value: "Threshold", fontSize: 10 }} />
                <Line type="monotone" dataKey="error" name="Abs Error" stroke="#dc2626" dot={false} strokeWidth={1.75} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-4 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
            <Settings2 className="w-3.5 h-3.5" /> HDDM-A Parameters
          </h3>
          <div className="space-y-2.5 text-xs">
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Drift Confidence (α_d)</label>
              <input
                type="number"
                step="0.0005"
                value={driftConf}
                onChange={(e) => setDriftConf(e.target.value)}
                disabled={!canConfig}
                className="w-full px-2.5 py-1.5 font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Warning Confidence (α_w)</label>
              <input
                type="number"
                step="0.001"
                value={warnConf}
                onChange={(e) => setWarnConf(e.target.value)}
                disabled={!canConfig}
                className="w-full px-2.5 py-1.5 font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Error Exceedance Threshold</label>
              <input
                type="number"
                step="0.1"
                value={errThresh}
                onChange={(e) => setErrThresh(e.target.value)}
                disabled={!canConfig}
                className="w-full px-2.5 py-1.5 font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            {canConfig && (
              <Button className="w-full" onClick={() => updateCfgMut.mutate()} disabled={updateCfgMut.isPending}>
                Save Detector Config
              </Button>
            )}
          </div>
        </Card>
      </div>

      <Card className="p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3">
          Historical Drift & Warning Timeline
        </h3>
        <DataTable
          data={events}
          pageSize={10}
          searchPlaceholder="Search scenario or event type..."
          searchFilter={(e, q) =>
            e.event_type.toLowerCase().includes(q) || (e.scenario_name || "").toLowerCase().includes(q)
          }
          columns={[
            {
              key: "id",
              header: "Event",
              render: (e) => (
                <Link to={`/drift-events/${e.id}`} className="font-mono text-[var(--accent)] hover:underline">
                  {e.id}
                </Link>
              ),
            },
            { key: "type", header: "Signal", render: (e) => <StatusBadge status={e.event_type} /> },
            { key: "status", header: "State", render: (e) => <StatusBadge status={e.status} /> },
            { key: "sim", header: "Source", render: (e) => (e.is_simulated ? <Badge variant="simulated">SIMULATED</Badge> : <Badge variant="info">LIVE</Badge>) },
            { key: "err", header: "Error", render: (e) => <span className="font-mono">{e.error_value}</span> },
            { key: "rate", header: "Indicator Mean", render: (e) => <span className="font-mono">{e.error_rate_indicator}</span> },
            { key: "delay", header: "Delay (samples)", render: (e) => <span className="font-mono">{e.detection_delay_samples ?? "—"}</span> },
            { key: "time", header: "Detected At", render: (e) => <span className="font-mono text-[11px]">{new Date(e.detected_at).toLocaleString()}</span> },
            {
              key: "act",
              header: "Actions",
              render: (e) =>
                e.status === "open" ? (
                  <Button size="sm" variant="secondary" onClick={() => ackMut.mutate(e.id)}>
                    <CheckCircle2 className="w-3.5 h-3.5" /> Acknowledge
                  </Button>
                ) : (
                  <span className="text-[11px] text-[var(--text-muted)]">Handled</span>
                ),
            },
          ]}
        />
      </Card>
    </div>
  );
}

export function DriftEventDetailPage() {
  const { id } = useParams();
  const { addToast } = useAppStore();
  const qc = useQueryClient();

  const { data: ev, isLoading } = useQuery<DriftEvent>({
    queryKey: ["drift-event", id],
    queryFn: () => apiRequest(`/drift/events/${id}`),
    enabled: !!id,
  });

  const adaptMut = useMutation({
    mutationFn: () =>
      apiRequest("/adaptation/start", {
        method: "POST",
        body: JSON.stringify({ drift_event_id: id, device_id: ev?.device_id }),
      }),
    onSuccess: (job: any) => {
      addToast({ title: "Continual adaptation candidate created", description: `Job ${job.id}`, variant: "success" });
      qc.invalidateQueries({ queryKey: ["drift-event", id] });
    },
    onError: (e: any) => addToast({ title: "Adaptation failed", description: e.message, variant: "error" }),
  });

  if (isLoading || !ev) return <Skeleton className="h-64 w-full" />;

  return (
    <div className="space-y-5 max-w-4xl">
      <PageHeader
        title={`Drift Event ${ev.id}`}
        subtitle={`Detector: ${ev.detector_variant} · Scenario: ${ev.scenario_name || "Live Stream"}`}
        actions={
          <div className="flex items-center gap-2">
            {ev.is_simulated && <Badge variant="simulated">SIMULATED</Badge>}
            <StatusBadge status={ev.event_type} />
            <StatusBadge status={ev.status} />
            <Button size="sm" onClick={() => adaptMut.mutate()} disabled={adaptMut.isPending}>
              {adaptMut.isPending ? "Adapting TCN..." : "Trigger Continual Adaptation"}
            </Button>
          </div>
        }
      />
      <Card className="p-4 space-y-3">
        <h3 className="text-xs font-semibold uppercase tracking-wider">HDDM-A Statistical Evidence</h3>
        <pre className="text-xs font-mono p-3 rounded bg-[var(--bg-subtle)] overflow-x-auto">
          {JSON.stringify(ev.evidence, null, 2)}
        </pre>
      </Card>
    </div>
  );
}
