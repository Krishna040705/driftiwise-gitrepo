import React, { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Boxes, CheckCircle2, RotateCcw, ShieldCheck, XCircle, Rocket } from "lucide-react";

import { apiRequest } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  DataTable,
  PageHeader,
  Skeleton,
  StatusBadge,
} from "@/components/ui/Primitives";
import type { ModelVersion } from "@/types";

export function ModelRegistryPage() {
  const { data, isLoading } = useQuery<any>({
    queryKey: ["registry"],
    queryFn: () => apiRequest("/registry"),
  });

  if (isLoading) return <Skeleton className="h-64 w-full" />;
  const models: ModelVersion[] = data?.models || [];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Model Registry & Lineage"
        subtitle="Immutable version registry tracking datasets, parent models, evaluation metrics, quantization status, and governance states."
        actions={
          <Link to="/governance/approval-room">
            <Button size="sm">
              <ShieldCheck className="w-3.5 h-3.5" /> Open Approval Room
            </Button>
          </Link>
        }
      />

      <Card className="p-4">
        <DataTable
          data={models}
          pageSize={12}
          searchPlaceholder="Search version, status, or target..."
          searchFilter={(m, q) =>
            m.version.toLowerCase().includes(q) ||
            m.status.toLowerCase().includes(q) ||
            m.target_column.toLowerCase().includes(q)
          }
          columns={[
            {
              key: "ver",
              header: "Version",
              render: (m) => (
                <Link to={`/models/${m.id}`} className="font-mono font-medium text-[var(--accent)] hover:underline">
                  {m.version}
                </Link>
              ),
            },
            { key: "status", header: "Status", render: (m) => <StatusBadge status={m.status} /> },
            { key: "arch", header: "Architecture", render: (m) => <span className="font-mono text-[11px]">{m.architecture}</span> },
            { key: "mae", header: "MAE", render: (m) => <span className="font-mono">{m.mae ?? "—"}</span> },
            { key: "rmse", header: "RMSE", render: (m) => <span className="font-mono">{m.rmse ?? "—"}</span> },
            { key: "lat", header: "Latency", render: (m) => <span className="font-mono">{m.inference_latency_ms ?? "—"} ms</span> },
            {
              key: "int8",
              header: "INT8 Size",
              render: (m) => (
                <span className="font-mono">
                  {m.quantized_size_bytes ? `${Math.round(m.quantized_size_bytes / 1024)} KB` : "Not exported"}
                </span>
              ),
            },
            {
              key: "gates",
              header: "Quality Gates",
              render: (m) =>
                m.quality_gate_results?.all_passed ? (
                  <Badge variant="healthy">Passed</Badge>
                ) : (
                  <Badge variant="warning">Check</Badge>
                ),
            },
          ]}
        />
      </Card>
    </div>
  );
}

export function ModelDetailPage() {
  const { id } = useParams();
  const { data, isLoading } = useQuery<any>({
    queryKey: ["registry-model", id],
    queryFn: () => apiRequest(`/registry/${id}`),
    enabled: !!id,
  });

  if (isLoading || !data) return <Skeleton className="h-64 w-full" />;
  const m: ModelVersion = data.model;

  return (
    <div className="space-y-5">
      <PageHeader
        title={`Model ${m.version}`}
        subtitle={`Architecture: ${m.architecture} · Target: ${m.target_column} · SHA-256: ${m.dataset_fingerprint || "N/A"}`}
        actions={
          <div className="flex items-center gap-2">
            <StatusBadge status={m.status} />
            <Link to="/governance/approval-room">
              <Button size="sm">Review in Approval Room</Button>
            </Link>
          </div>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4 space-y-2 text-xs">
          <h3 className="font-semibold uppercase tracking-wider text-[var(--text-secondary)]">Metrics & Footprint</h3>
          <div className="grid grid-cols-2 gap-2 font-mono">
            <div>MAE: {m.mae ?? "Unavailable"}</div>
            <div>RMSE: {m.rmse ?? "Unavailable"}</div>
            <div>Baseline MAE: {m.baseline_mae ?? "Unavailable"}</div>
            <div>Latency: {m.inference_latency_ms ?? "Unavailable"} ms</div>
            <div>FP32 Size: {m.model_size_bytes ?? "Unavailable"} B</div>
            <div>INT8 Size: {m.quantized_size_bytes ?? "Not exported"}</div>
            <div>Est RAM: {m.estimated_ram_bytes ?? "Unavailable"} B</div>
            <div>Est Flash: {m.estimated_flash_bytes ?? "Unavailable"} B</div>
          </div>
        </Card>

        <Card className="p-4 space-y-2 text-xs">
          <h3 className="font-semibold uppercase tracking-wider text-[var(--text-secondary)]">Release Quality Gates</h3>
          <div className="space-y-1.5">
            {(data.quality_gates?.checks || []).map((c: any) => (
              <div key={c.name} className="flex items-center justify-between border-b border-[var(--border-default)] pb-1">
                <span>{c.name}</span>
                <span className="flex items-center gap-2 font-mono text-[11px]">
                  <span>{String(c.actual ?? "N/A")}</span>
                  <Badge variant={c.passed ? "healthy" : "danger"}>{c.passed ? "PASS" : "FAIL"}</Badge>
                </span>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}

export function ApprovalRoomPage() {
  const { user, addToast } = useAppStore();
  const qc = useQueryClient();

  const { data, isLoading } = useQuery<any>({
    queryKey: ["registry"],
    queryFn: () => apiRequest("/registry"),
  });

  const models: ModelVersion[] = data?.models || [];
  const deployed = models.find((m) => m.status === "deployed") || null;
  const candidates = models.filter((m) => m.id !== deployed?.id);

  const [selectedId, setSelectedId] = useState<string>("");
  const [reason, setReason] = useState("");
  const [rollbackOpen, setRollbackOpen] = useState(false);

  React.useEffect(() => {
    if (!selectedId && candidates.length > 0) {
      const pending = candidates.find((c) => ["pending_review", "candidate", "approved"].includes(c.status));
      setSelectedId((pending || candidates[0]).id);
    }
  }, [candidates.length]);

  const candidate = models.find((m) => m.id === selectedId) || candidates[0] || null;

  const { data: candidateDetail } = useQuery<any>({
    queryKey: ["registry-model", candidate?.id],
    queryFn: () => apiRequest(`/registry/${candidate?.id}`),
    enabled: !!candidate?.id,
  });

  const refreshAll = () => {
    qc.invalidateQueries({ queryKey: ["registry"] });
    qc.invalidateQueries({ queryKey: ["registry-model", candidate?.id] });
    qc.invalidateQueries({ queryKey: ["dashboard-summary"] });
  };

  const approveMut = useMutation({
    mutationFn: () =>
      apiRequest(`/registry/${candidate?.id}/approve`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
    onSuccess: () => {
      addToast({ title: `Approved ${candidate?.version}`, variant: "success" });
      setReason("");
      refreshAll();
    },
    onError: (e: any) => addToast({ title: "Approval blocked", description: e.message, variant: "error" }),
  });

  const rejectMut = useMutation({
    mutationFn: () =>
      apiRequest(`/registry/${candidate?.id}/reject`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
    onSuccess: () => {
      addToast({ title: `Rejected ${candidate?.version}`, variant: "warning" });
      setReason("");
      refreshAll();
    },
    onError: (e: any) => addToast({ title: "Rejection failed", description: e.message, variant: "error" }),
  });

  const deployMut = useMutation({
    mutationFn: () =>
      apiRequest(`/registry/${candidate?.id}/deploy`, {
        method: "POST",
        body: JSON.stringify({ target_mode: "simulator", notes: reason || "Promoted from Approval Room" }),
      }),
    onSuccess: () => {
      addToast({ title: `Deployed ${candidate?.version} to simulator fleet`, variant: "success" });
      setReason("");
      refreshAll();
    },
    onError: (e: any) => addToast({ title: "Deploy failed", description: e.message, variant: "error" }),
  });

  const rollbackMut = useMutation({
    mutationFn: () =>
      apiRequest(`/registry/${deployed?.id}/rollback`, {
        method: "POST",
        body: JSON.stringify({ reason: reason || "Manual governance rollback to previous approved release." }),
      }),
    onSuccess: (res: any) => {
      addToast({ title: `Rolled back to ${res.version}`, variant: "info" });
      setRollbackOpen(false);
      setReason("");
      refreshAll();
    },
    onError: (e: any) => addToast({ title: "Rollback failed", description: e.message, variant: "error" }),
  });

  const canReview = user && ["admin", "reviewer"].includes(user.role);
  const canDeploy = user && ["admin", "reviewer", "ml_engineer"].includes(user.role);

  if (isLoading) return <Skeleton className="h-72 w-full" />;

  const gateChecks = candidateDetail?.quality_gates?.checks || candidate?.quality_gate_results?.checks || [];
  const allGatesPassed = candidateDetail?.quality_gates?.all_passed ?? candidate?.quality_gate_results?.all_passed;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Model Governance Approval Room"
        subtitle="Compare candidate TCN models against the currently deployed baseline, enforce release quality gates, and govern promotion or rollback."
        actions={
          deployed && canReview ? (
            <Button variant="danger" size="sm" onClick={() => setRollbackOpen(true)}>
              <RotateCcw className="w-3.5 h-3.5" /> Rollback Deployed ({deployed.version})
            </Button>
          ) : undefined
        }
      />

      {/* Candidate Selector */}
      <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 text-xs">
          <span className="font-medium text-[var(--text-secondary)]">Candidate Under Review:</span>
          <select
            value={candidate?.id || ""}
            onChange={(e) => setSelectedId(e.target.value)}
            className="px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)] font-mono"
          >
            {candidates.map((c) => (
              <option key={c.id} value={c.id}>
                {c.version} [{c.status}] — MAE {c.mae ?? "N/A"}
              </option>
            ))}
          </select>
          {candidate && <StatusBadge status={candidate.status} />}
        </div>
        <div className="text-xs text-[var(--text-muted)]">
          Production Baseline: <span className="font-mono font-medium text-[var(--text-primary)]">{deployed?.version || "None"}</span>
        </div>
      </Card>

      {/* Side-by-Side Comparison */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="p-4 lg:col-span-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3 flex items-center gap-1.5">
            <Boxes className="w-3.5 h-3.5" /> Candidate vs Deployed Model Comparison
          </h3>
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)] bg-[var(--bg-subtle)] text-left">
                <th className="px-3 py-2 text-[11px] text-[var(--text-muted)]">Metric / Attribute</th>
                <th className="px-3 py-2 text-[11px] text-[var(--text-muted)]">Deployed ({deployed?.version || "None"})</th>
                <th className="px-3 py-2 text-[11px] text-[var(--text-muted)]">Candidate ({candidate?.version || "None"})</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)] font-mono">
              {[
                ["Status", deployed?.status || "—", candidate?.status || "—"],
                ["Parent Version", deployed?.parent_model_id || "Root", candidate?.parent_model_id || "Root"],
                ["Target Variable", deployed?.target_column || "—", candidate?.target_column || "—"],
                ["Test MAE", deployed?.mae ?? "Unavailable", candidate?.mae ?? "Unavailable"],
                ["Test RMSE", deployed?.rmse ?? "Unavailable", candidate?.rmse ?? "Unavailable"],
                ["Post-Drift MAE", deployed?.post_drift_mae ?? "N/A", candidate?.post_drift_mae ?? "N/A"],
                ["Retention Forgetting Δ", "0.0 (baseline)", candidate?.retention_forgetting_delta ?? "N/A"],
                ["Inference Latency (ms)", deployed?.inference_latency_ms ?? "N/A", candidate?.inference_latency_ms ?? "N/A"],
                ["Keras Size (bytes)", deployed?.model_size_bytes ?? "N/A", candidate?.model_size_bytes ?? "N/A"],
                ["Quantized INT8 (bytes)", deployed?.quantized_size_bytes ?? "Not exported", candidate?.quantized_size_bytes ?? "Not exported"],
                ["Est. ESP32 RAM (B)", deployed?.estimated_ram_bytes ?? "N/A", candidate?.estimated_ram_bytes ?? "N/A"],
              ].map(([label, dVal, cVal]) => (
                <tr key={String(label)}>
                  <td className="px-3 py-1.5 font-sans text-[var(--text-secondary)]">{label}</td>
                  <td className="px-3 py-1.5">{String(dVal)}</td>
                  <td className="px-3 py-1.5 font-semibold">{String(cVal)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        {/* Quality Gates & Decision Controls */}
        <Card className="p-4 space-y-4">
          <div className="flex items-center justify-between border-b border-[var(--border-default)] pb-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Mandatory Release Gates
            </h3>
            <Badge variant={allGatesPassed ? "healthy" : "danger"}>
              {allGatesPassed ? "ALL PASSED" : "BLOCKED"}
            </Badge>
          </div>

          <div className="space-y-1.5 text-xs">
            {gateChecks.map((g: any) => (
              <div key={g.name} className="flex items-center justify-between py-1 border-b border-[var(--border-default)]">
                <div>
                  <div className="font-medium">{g.name}</div>
                  <div className="text-[10px] font-mono text-[var(--text-muted)]">Limit: {g.limit}</div>
                </div>
                <Badge variant={g.passed ? "healthy" : "danger"}>{g.passed ? "PASS" : "FAIL"}</Badge>
              </div>
            ))}
          </div>

          {candidate && (
            <div className="space-y-2.5 pt-2 border-t border-[var(--border-default)]">
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                Governance Decision Reason (Required for audit trail)
              </label>
              <textarea
                rows={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Document MAE improvement, post-drift behaviour, or rejection rationale..."
                className="w-full px-2.5 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
              <div className="flex flex-wrap gap-2">
                {canReview && (
                  <>
                    <Button
                      size="sm"
                      disabled={!allGatesPassed || reason.trim().length < 5 || approveMut.isPending}
                      onClick={() => approveMut.mutate()}
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      disabled={reason.trim().length < 5 || rejectMut.isPending}
                      onClick={() => rejectMut.mutate()}
                    >
                      <XCircle className="w-3.5 h-3.5" /> Reject
                    </Button>
                  </>
                )}
                {canDeploy && candidate.status === "approved" && (
                  <Button size="sm" variant="primary" onClick={() => deployMut.mutate()} disabled={deployMut.isPending}>
                    <Rocket className="w-3.5 h-3.5" /> Deploy Approved Model
                  </Button>
                )}
              </div>
              {!canReview && (
                <p className="text-[11px] text-[var(--text-muted)]">
                  Only Reviewer / Faculty or Administrator accounts may approve or reject candidates.
                </p>
              )}
            </div>
          )}
        </Card>
      </div>

      {/* Review & Deployment Lineage History */}
      <Card className="p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3">
          Governance Decision & Deployment Audit History
        </h3>
        <DataTable
          data={data?.reviews || []}
          pageSize={8}
          columns={[
            { key: "dec", header: "Decision", render: (r: any) => <StatusBadge status={r.decision} /> },
            { key: "mdl", header: "Model ID", render: (r: any) => <span className="font-mono">{r.model_version_id}</span> },
            { key: "rsn", header: "Reason", render: (r: any) => <span>{r.reason}</span> },
            { key: "qr", header: "Channel", render: (r: any) => (r.via_qr_token_id ? <Badge variant="accent">QR Signed Review</Badge> : <Badge>Console</Badge>) },
            { key: "ts", header: "Timestamp", render: (r: any) => <span className="font-mono text-[11px]">{new Date(r.created_at).toLocaleString()}</span> },
          ]}
        />
      </Card>

      <ConfirmDialog
        open={rollbackOpen}
        title="Confirm Model Rollback"
        message={`Roll back active production model ${deployed?.version} to the previous approved release?`}
        confirmLabel="Confirm Rollback"
        danger
        onConfirm={() => rollbackMut.mutate()}
        onCancel={() => setRollbackOpen(false)}
      />
    </div>
  );
}
