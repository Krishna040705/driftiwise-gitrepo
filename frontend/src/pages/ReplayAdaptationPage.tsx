import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, RefreshCw, Trash2, Zap } from "lucide-react";

import { apiRequest } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  DataTable,
  PageHeader,
  StatTile,
  StatusBadge,
} from "@/components/ui/Primitives";

export function ReplayBufferPage() {
  const { user, addToast } = useAppStore();
  const qc = useQueryClient();
  const [confirmClear, setConfirmClear] = useState(false);
  const [groupFilter, setGroupFilter] = useState<string>("");

  const { data: stats } = useQuery<any>({
    queryKey: ["replay-stats"],
    queryFn: () => apiRequest("/replay-buffer/stats"),
  });

  const { data: samples = [] } = useQuery<any[]>({
    queryKey: ["replay-samples", groupFilter],
    queryFn: () => apiRequest(`/replay-buffer/samples${groupFilter ? `?retention_group=${groupFilter}` : ""}`),
  });

  const clearMut = useMutation({
    mutationFn: () => apiRequest("/replay-buffer/clear", { method: "POST" }),
    onSuccess: (res: any) => {
      addToast({ title: `Cleared ${res.deleted_samples} replay samples`, variant: "info" });
      qc.invalidateQueries({ queryKey: ["replay-stats"] });
      qc.invalidateQueries({ queryKey: ["replay-samples"] });
      setConfirmClear(false);
    },
  });

  const canManage = user && ["admin", "ml_engineer"].includes(user.role);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Experience Replay Buffer"
        subtitle="Bounded stratified reservoir retaining historical anchor windows alongside recent post-drift observations to mitigate catastrophic forgetting."
        actions={
          <div className="flex items-center gap-2">
            <select
              value={groupFilter}
              onChange={(e) => setGroupFilter(e.target.value)}
              className="px-2.5 py-1 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            >
              <option value="">All Groups</option>
              <option value="historical">Historical Anchor</option>
              <option value="recent">Recent / Post-Drift</option>
            </select>
            {canManage && (
              <Button variant="danger" size="sm" onClick={() => setConfirmClear(true)}>
                <Trash2 className="w-3.5 h-3.5" /> Reset Buffer
              </Button>
            )}
          </div>
        }
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatTile label="Occupancy" value={`${stats?.total_samples ?? 0} / ${stats?.capacity ?? 500}`} meta={`${stats?.occupancy_pct ?? 0}% capacity`} />
        <StatTile label="Historical Anchors" value={stats?.historical_samples ?? 0} meta="Retained baseline knowledge" />
        <StatTile label="Recent / Drift Samples" value={stats?.recent_samples ?? 0} meta="Post-shift observations" />
        <StatTile label="Retention Policy" value={stats?.retention_policy || "stratified_reservoir"} mono={false} />
      </div>

      <Card className="p-4">
        <DataTable
          data={samples}
          pageSize={12}
          searchPlaceholder="Filter by device or group..."
          searchFilter={(s, q) =>
            (s.device_id || "").toLowerCase().includes(q) ||
            (s.retention_group || "").toLowerCase().includes(q)
          }
          columns={[
            { key: "id", header: "Sample ID", render: (s) => <span className="font-mono text-[11px]">{s.id}</span> },
            { key: "grp", header: "Group", render: (s) => <Badge variant={s.retention_group === "historical" ? "info" : "warning"}>{s.retention_group}</Badge> },
            { key: "sim", header: "Label", render: (s) => (s.is_simulated ? <Badge variant="simulated">SIM</Badge> : <Badge>REAL</Badge>) },
            { key: "tgt", header: "Target Value", render: (s) => <span className="font-mono">{s.target_value}</span> },
            { key: "shape", header: "Window Shape", render: (s) => <span className="font-mono">[{s.window_shape.join(" × ")}]</span> },
            { key: "ts", header: "Timestamp", render: (s) => <span className="font-mono text-[11px]">{new Date(s.timestamp).toLocaleString()}</span> },
          ]}
        />
      </Card>

      <ConfirmDialog
        open={confirmClear}
        title="Reset Experience Replay Buffer"
        message="This will remove all stored historical and recent replay windows. Continual adaptation will have fewer historical anchors until repopulated."
        confirmLabel="Reset Buffer"
        danger
        onConfirm={() => clearMut.mutate()}
        onCancel={() => setConfirmClear(false)}
      />
    </div>
  );
}

export function AdaptationJobsPage() {
  const { user, selectedDeviceId, addToast } = useAppStore();
  const qc = useQueryClient();
  const [strategy, setStrategy] = useState("reservoir_stratified");
  const [epochs, setEpochs] = useState(12);

  const { data: jobs = [] } = useQuery<any[]>({
    queryKey: ["adaptation-jobs"],
    queryFn: () => apiRequest("/adaptation/jobs"),
    refetchInterval: 5_000,
  });

  const startMut = useMutation({
    mutationFn: () =>
      apiRequest("/adaptation/start", {
        method: "POST",
        body: JSON.stringify({
          device_id: selectedDeviceId,
          sampling_strategy: strategy,
          epochs: Number(epochs),
        }),
      }),
    onSuccess: (j: any) => {
      addToast({
        title: "Candidate adaptation completed",
        description: `${j.comparison_metrics?.candidate_model_version} awaits human governance review.`,
        variant: "success",
      });
      qc.invalidateQueries({ queryKey: ["adaptation-jobs"] });
      qc.invalidateQueries({ queryKey: ["models"] });
    },
    onError: (e: any) => addToast({ title: "Adaptation failed", description: e.message, variant: "error" }),
  });

  const canAdapt = user && ["admin", "ml_engineer"].includes(user.role);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Continual Adaptation Jobs"
        subtitle="Combine historical replay samples with recent drifted observations to train candidate TCN models without overwriting production."
        actions={
          <Link to="/governance/approval-room">
            <Button variant="secondary" size="sm">Open Approval Room</Button>
          </Link>
        }
      />

      {canAdapt && (
        <Card className="p-4 flex flex-wrap items-end gap-3 text-xs">
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Replay Sampling Strategy</label>
            <select
              value={strategy}
              onChange={(e) => setStrategy(e.target.value)}
              className="px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            >
              <option value="reservoir_stratified">Stratified Reservoir (Balanced History + Recent)</option>
              <option value="recency_weighted">Recency Weighted</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Adaptation Epochs</label>
            <input
              type="number"
              min={2}
              max={60}
              value={epochs}
              onChange={(e) => setEpochs(Number(e.target.value))}
              className="w-24 px-2.5 py-1.5 font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            />
          </div>
          <Button onClick={() => startMut.mutate()} disabled={startMut.isPending}>
            <Zap className="w-3.5 h-3.5" /> {startMut.isPending ? "Adapting Candidate..." : "Start Controlled Adaptation"}
          </Button>
        </Card>
      )}

      <div className="space-y-3">
        {jobs.map((j) => (
          <Card key={j.id} className="p-4 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <RefreshCw className="w-3.5 h-3.5 text-[var(--accent)]" />
                <span className="font-mono text-xs font-semibold">{j.id}</span>
                <StatusBadge status={j.status} />
                <Badge>{j.trigger_mode}</Badge>
              </div>
              <span className="font-mono text-[11px] text-[var(--text-muted)]">
                {new Date(j.created_at).toLocaleString()}
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs pt-1">
              <div>
                <span className="text-[var(--text-muted)]">Candidate:</span>{" "}
                <span className="font-mono font-medium">{j.comparison_metrics?.candidate_model_version || "—"}</span>
              </div>
              <div>
                <span className="text-[var(--text-muted)]">Candidate MAE:</span>{" "}
                <span className="font-mono">{j.comparison_metrics?.candidate_mae ?? "—"}</span>
              </div>
              <div>
                <span className="text-[var(--text-muted)]">Post-Drift MAE:</span>{" "}
                <span className="font-mono">{j.comparison_metrics?.candidate_post_drift_mae ?? "—"}</span>
              </div>
              <div>
                <span className="text-[var(--text-muted)]">Forgetting Δ:</span>{" "}
                <span className="font-mono">{j.comparison_metrics?.retention_forgetting_delta ?? "N/A"}</span>
              </div>
            </div>
            <div className="text-[11px] font-mono bg-[var(--bg-subtle)] p-2 rounded max-h-28 overflow-y-auto">
              {(j.logs || []).map((line: string, i: number) => (
                <div key={i}>{line}</div>
              ))}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
