import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Play, RefreshCw, RotateCcw, Square, StepForward, Zap } from "lucide-react";
import {
  CartesianGrid,
  Legend,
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
  PageHeader,
  StatTile,
  StatusBadge,
} from "@/components/ui/Primitives";
import type { Device, DriftEvent } from "@/types";

export function SimulatorLabPage() {
  const { addToast } = useAppStore();
  const qc = useQueryClient();

  const { data: devices = [] } = useQuery<Device[]>({
    queryKey: ["devices"],
    queryFn: () => apiRequest("/devices"),
  });

  const simDevices = devices.filter((d) => d.is_simulated);
  const [deviceId, setDeviceId] = useState("");
  const [scenario, setScenario] = useState("stable_environment");
  const [speedHz, setSpeedHz] = useState(1.0);

  React.useEffect(() => {
    if (!deviceId && simDevices.length > 0) {
      setDeviceId(simDevices[0].id);
    }
  }, [simDevices.length]);

  const { data: simStatus } = useQuery<any>({
    queryKey: ["sim-status"],
    queryFn: () => apiRequest("/simulator/status"),
    refetchInterval: 2_000,
  });

  const activeDeviceId = deviceId || simStatus?.device_id || simDevices[0]?.id;

  const { data: telemetry = [] } = useQuery<any[]>({
    queryKey: ["sim-telemetry", activeDeviceId],
    queryFn: () => apiRequest(`/devices/${activeDeviceId}/telemetry?limit=80`),
    enabled: !!activeDeviceId,
    refetchInterval: 2_000,
  });

  const { data: driftStatus } = useQuery<any>({
    queryKey: ["sim-drift-status", activeDeviceId],
    queryFn: () => apiRequest(`/drift/status${activeDeviceId ? `?device_id=${activeDeviceId}` : ""}`),
    refetchInterval: 2_500,
  });

  const { data: driftEvents = [] } = useQuery<DriftEvent[]>({
    queryKey: ["sim-drift-events", activeDeviceId],
    queryFn: () => apiRequest(`/drift/events${activeDeviceId ? `?device_id=${activeDeviceId}` : ""}`),
    refetchInterval: 3_000,
  });

  const { data: replayStats } = useQuery<any>({
    queryKey: ["replay-stats"],
    queryFn: () => apiRequest("/replay-buffer/stats"),
    refetchInterval: 4_000,
  });

  const { data: adaptJobs = [] } = useQuery<any[]>({
    queryKey: ["adaptation-jobs"],
    queryFn: () => apiRequest("/adaptation/jobs"),
    refetchInterval: 5_000,
  });

  useEffect(() => {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/live`);
    ws.onmessage = () => {
      qc.invalidateQueries({ queryKey: ["sim-status"] });
      qc.invalidateQueries({ queryKey: ["sim-telemetry", activeDeviceId] });
      qc.invalidateQueries({ queryKey: ["sim-drift-events", activeDeviceId] });
    };
    return () => ws.close();
  }, [qc, activeDeviceId]);

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ["sim-status"] });
    qc.invalidateQueries({ queryKey: ["sim-telemetry", activeDeviceId] });
    qc.invalidateQueries({ queryKey: ["sim-drift-status", activeDeviceId] });
    qc.invalidateQueries({ queryKey: ["sim-drift-events", activeDeviceId] });
    qc.invalidateQueries({ queryKey: ["replay-stats"] });
  };

  const startMut = useMutation({
    mutationFn: () =>
      apiRequest("/simulator/start", {
        method: "POST",
        body: JSON.stringify({ device_id: activeDeviceId, scenario, speed_hz: Number(speedHz) }),
      }),
    onSuccess: () => {
      addToast({ title: `Simulator streaming (${scenario})`, variant: "info" });
      invalidateAll();
    },
  });

  const stepMut = useMutation({
    mutationFn: (steps: number) =>
      apiRequest("/simulator/step", {
        method: "POST",
        body: JSON.stringify({ device_id: activeDeviceId, scenario, steps }),
      }),
    onSuccess: (res: any) => {
      const hddmSt = res.latest?.ingestion?.hddm?.status;
      if (hddmSt === "drift" || hddmSt === "warning") {
        addToast({ title: `HDDM-A detected ${hddmSt.toUpperCase()}`, variant: hddmSt === "drift" ? "error" : "warning" });
      }
      invalidateAll();
    },
  });

  const pauseMut = useMutation({ mutationFn: () => apiRequest("/simulator/pause", { method: "POST" }), onSuccess: invalidateAll });
  const stopMut = useMutation({ mutationFn: () => apiRequest("/simulator/stop", { method: "POST" }), onSuccess: invalidateAll });
  const resetMut = useMutation({ mutationFn: () => apiRequest("/simulator/reset", { method: "POST" }), onSuccess: invalidateAll });

  const adaptMut = useMutation({
    mutationFn: () =>
      apiRequest("/adaptation/start", {
        method: "POST",
        body: JSON.stringify({
          device_id: activeDeviceId,
          drift_event_id: driftEvents[0]?.id || null,
          epochs: 10,
        }),
      }),
    onSuccess: (job: any) => {
      addToast({
        title: "Adaptation Candidate Created",
        description: `Model ${job.comparison_metrics?.candidate_model_version} queued for Approval Room.`,
        variant: "success",
      });
      qc.invalidateQueries({ queryKey: ["adaptation-jobs"] });
      qc.invalidateQueries({ queryKey: ["models"] });
    },
    onError: (e: any) => addToast({ title: "Adaptation failed", description: e.message, variant: "error" }),
  });

  const scenarios = simStatus?.available_scenarios || [];
  const latestPayload = simStatus?.last_payload || telemetry[telemetry.length - 1];
  const chartData = telemetry.map((t) => ({
    ...t,
    timeLabel: new Date(t.timestamp).toLocaleTimeString([], { hour12: false }),
  }));

  const hddmState = driftStatus?.runtime?.status || "normal";

  return (
    <div className="space-y-5">
      <PageHeader
        title="Live Drift Simulation Lab"
        subtitle="Controlled synthetic multivariate ESP32 streams routed through the real ingestion, TCN inference, HDDM-A detector, and replay pipeline."
        actions={
          <div className="flex items-center gap-2">
            <Badge variant="simulated">SIMULATED STREAM</Badge>
            <StatusBadge status={simStatus?.running ? (simStatus?.paused ? "warning" : "online") : "offline"} />
            <StatusBadge status={hddmState} />
          </div>
        }
      />

      {/* Simulator Controls */}
      <Card className="p-4 space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Virtual ESP32 Device</label>
            <select
              value={activeDeviceId || ""}
              onChange={(e) => setDeviceId(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)] font-mono"
            >
              {simDevices.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.device_uid} — {d.name}
                </option>
              ))}
            </select>
          </div>

          <div className="lg:col-span-2">
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Distribution Scenario Preset</label>
            <select
              value={scenario}
              onChange={(e) => setScenario(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            >
              {scenarios.map((sc: any) => (
                <option key={sc.id} value={sc.id}>
                  {sc.label} — {sc.description}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Stream Rate ({speedHz} Hz)</label>
            <input
              type="range"
              min="0.5"
              max="3"
              step="0.5"
              value={speedHz}
              onChange={(e) => setSpeedHz(Number(e.target.value))}
              className="w-full mt-1.5"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border-default)]">
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" onClick={() => startMut.mutate()} disabled={!activeDeviceId}>
              <Play className="w-3.5 h-3.5" /> Start Stream
            </Button>
            <Button size="sm" variant="secondary" onClick={() => pauseMut.mutate()} disabled={!simStatus?.running}>
              <Pause className="w-3.5 h-3.5" /> {simStatus?.paused ? "Resume" : "Pause"}
            </Button>
            <Button size="sm" variant="secondary" onClick={() => stopMut.mutate()}>
              <Square className="w-3.5 h-3.5" /> Stop
            </Button>
            <Button size="sm" variant="secondary" onClick={() => resetMut.mutate()}>
              <RotateCcw className="w-3.5 h-3.5" /> Reset
            </Button>
            <Button size="sm" variant="secondary" onClick={() => stepMut.mutate(10)} disabled={!activeDeviceId || stepMut.isPending}>
              <StepForward className="w-3.5 h-3.5" /> {stepMut.isPending ? "Stepping..." : "Inject 10 Steps"}
            </Button>
          </div>

          <Button size="sm" variant="primary" onClick={() => adaptMut.mutate()} disabled={adaptMut.isPending}>
            <Zap className="w-3.5 h-3.5" /> {adaptMut.isPending ? "Adapting Candidate..." : "Trigger Continual Adaptation"}
          </Button>
        </div>
      </Card>

      {/* Live Readout Tiles */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <StatTile label="Temperature" value={latestPayload?.temperature != null ? `${latestPayload.temperature} °C` : "—"} badge={<Badge variant="simulated">SIM</Badge>} />
        <StatTile label="Humidity / Gas" value={latestPayload?.humidity != null ? `${latestPayload.humidity}% / ${latestPayload.gas_resistance}` : "—"} />
        <StatTile label="HDDM-A State" value={hddmState.toUpperCase()} meta={`Samples: ${driftStatus?.runtime?.sample_index ?? 0}`} badge={<StatusBadge status={hddmState} />} />
        <StatTile label="Replay Occupancy" value={`${replayStats?.total_samples ?? 0} / ${replayStats?.capacity ?? 500}`} meta={`${replayStats?.occupancy_pct ?? 0}% full`} />
        <StatTile label="Latest Adapt Job" value={adaptJobs[0]?.status?.toUpperCase() || "IDLE"} meta={adaptJobs[0]?.comparison_metrics?.candidate_model_version || "None yet"} />
      </div>

      {/* Live Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3">
            Live Actual vs TCN Prediction (SIMULATED)
          </h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-default)" />
                <XAxis dataKey="timeLabel" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 10 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="temperature" name="Actual Temp (°C)" stroke="#0f172a" dot={false} strokeWidth={1.75} />
                <Line type="monotone" dataKey="predicted_value" name="TCN Prediction" stroke="#4f46e5" dot={false} strokeWidth={1.75} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3">
            Live Prediction Error & HDDM-A Threshold
          </h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-default)" />
                <XAxis dataKey="timeLabel" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 10 }} />
                <Tooltip />
                <ReferenceLine y={driftStatus?.detector?.error_threshold || 1.5} stroke="#d97706" strokeDasharray="4 4" />
                <Line type="monotone" dataKey="prediction_error" name="|Error|" stroke="#dc2626" dot={false} strokeWidth={1.75} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Drift Event & Governance Bridge */}
      <Card className="p-4">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
            Simulated Drift Timeline ({driftEvents.length} events)
          </h3>
          <Link to="/governance/approval-room" className="text-xs text-[var(--accent)] hover:underline flex items-center gap-1">
            <RefreshCw className="w-3.5 h-3.5" /> Open Model Approval Room
          </Link>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
          {driftEvents.slice(0, 6).map((ev) => (
            <Link key={ev.id} to={`/drift-events/${ev.id}`} className="p-2.5 rounded border border-[var(--border-default)] hover:bg-[var(--bg-subtle)] text-xs">
              <div className="flex items-center justify-between">
                <StatusBadge status={ev.event_type} />
                <Badge variant="simulated">SIMULATED</Badge>
              </div>
              <div className="font-mono text-[11px] mt-1">
                err={ev.error_value} · {ev.scenario_name}
              </div>
            </Link>
          ))}
        </div>
      </Card>
    </div>
  );
}
