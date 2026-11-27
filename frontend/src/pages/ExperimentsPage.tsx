import React, { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, FlaskConical, GitBranch } from "lucide-react";

import { apiRequest, downloadAuthorizedFile } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  DataTable,
  PageHeader,
  Skeleton,
  StatusBadge,
} from "@/components/ui/Primitives";
import type { Experiment } from "@/types";

export function ExperimentsPage() {
  const [typeFilter, setTypeFilter] = useState("");
  const [compareA, setCompareA] = useState("");
  const [compareB, setCompareB] = useState("");

  const { data: experiments = [], isLoading } = useQuery<Experiment[]>({
    queryKey: ["experiments", typeFilter],
    queryFn: () => apiRequest(`/experiments${typeFilter ? `?experiment_type=${typeFilter}` : ""}`),
  });

  if (isLoading) return <Skeleton className="h-64 w-full" />;

  const expA = experiments.find((e) => e.id === compareA);
  const expB = experiments.find((e) => e.id === compareB);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Experiment Reproducibility Centre"
        subtitle="Traceable record of dataset SHA-256 fingerprints, split boundaries, TCN hyperparameters, seeds, drift events, and adaptation lineage."
        actions={
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="px-2.5 py-1 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
          >
            <option value="">All Experiment Types</option>
            <option value="training">Training</option>
            <option value="adaptation">Adaptation</option>
            <option value="simulation">Simulation</option>
          </select>
        }
      />

      {/* Side-by-side comparison */}
      <Card className="p-4 space-y-3">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
          <GitBranch className="w-3.5 h-3.5 text-[var(--accent)]" /> Compare Two Experiments
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <select
            value={compareA}
            onChange={(e) => setCompareA(e.target.value)}
            className="px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
          >
            <option value="">Select Experiment A...</option>
            {experiments.map((e) => (
              <option key={e.id} value={e.id}>{e.name} ({e.model_version || e.id})</option>
            ))}
          </select>
          <select
            value={compareB}
            onChange={(e) => setCompareB(e.target.value)}
            className="px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
          >
            <option value="">Select Experiment B...</option>
            {experiments.map((e) => (
              <option key={e.id} value={e.id}>{e.name} ({e.model_version || e.id})</option>
            ))}
          </select>
        </div>

        {expA && expB && (
          <table className="w-full text-xs font-mono border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)] bg-[var(--bg-subtle)] text-left">
                <th className="px-3 py-1.5">Field</th>
                <th className="px-3 py-1.5">{expA.name}</th>
                <th className="px-3 py-1.5">{expB.name}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              <tr><td className="px-3 py-1">Model Version</td><td className="px-3 py-1">{expA.model_version || "N/A"}</td><td className="px-3 py-1">{expB.model_version || "N/A"}</td></tr>
              <tr><td className="px-3 py-1">Random Seed</td><td className="px-3 py-1">{expA.random_seed}</td><td className="px-3 py-1">{expB.random_seed}</td></tr>
              <tr><td className="px-3 py-1">Dataset SHA-256</td><td className="px-3 py-1">{expA.dataset_fingerprint?.slice(0, 14) || "N/A"}</td><td className="px-3 py-1">{expB.dataset_fingerprint?.slice(0, 14) || "N/A"}</td></tr>
              <tr><td className="px-3 py-1">MAE</td><td className="px-3 py-1">{String(expA.metrics?.mae ?? expA.metrics?.candidate_mae ?? "Unavailable")}</td><td className="px-3 py-1">{String(expB.metrics?.mae ?? expB.metrics?.candidate_mae ?? "Unavailable")}</td></tr>
              <tr><td className="px-3 py-1">Latency (ms)</td><td className="px-3 py-1">{String(expA.resource_metrics?.inference_latency_ms ?? "N/A")}</td><td className="px-3 py-1">{String(expB.resource_metrics?.inference_latency_ms ?? "N/A")}</td></tr>
            </tbody>
          </table>
        )}
      </Card>

      <Card className="p-4">
        <DataTable
          data={experiments}
          pageSize={10}
          searchPlaceholder="Search experiment name, model, or scenario..."
          searchFilter={(e, q) =>
            e.name.toLowerCase().includes(q) ||
            (e.model_version || "").toLowerCase().includes(q) ||
            (e.scenario || "").toLowerCase().includes(q)
          }
          columns={[
            {
              key: "name",
              header: "Experiment",
              render: (e) => (
                <Link to={`/experiments/${e.id}`} className="font-medium text-[var(--accent)] hover:underline">
                  {e.name}
                </Link>
              ),
            },
            { key: "type", header: "Type", render: (e) => <Badge variant="info">{e.experiment_type}</Badge> },
            { key: "sim", header: "Source", render: (e) => (e.is_simulated ? <Badge variant="simulated">SIMULATED</Badge> : <Badge>DATASET</Badge>) },
            { key: "mdl", header: "Model", render: (e) => <span className="font-mono">{e.model_version || "—"}</span> },
            { key: "seed", header: "Seed", render: (e) => <span className="font-mono">{e.random_seed}</span> },
            { key: "status", header: "Status", render: (e) => <StatusBadge status={e.status} /> },
            { key: "date", header: "Started", render: (e) => <span className="font-mono text-[11px]">{new Date(e.started_at).toLocaleString()}</span> },
          ]}
        />
      </Card>
    </div>
  );
}

const EXP_TABS = ["Summary", "Dataset", "Configuration", "Model", "Metrics", "Drift Events", "Adaptation", "Artefacts", "Logs"] as const;

export function ExperimentDetailPage() {
  const { id } = useParams();
  const { addToast } = useAppStore();
  const [tab, setTab] = useState<(typeof EXP_TABS)[number]>("Summary");

  const { data: exp, isLoading } = useQuery<Experiment>({
    queryKey: ["experiment", id],
    queryFn: () => apiRequest(`/experiments/${id}`),
    enabled: !!id,
  });

  const pdfMut = useMutation({
    mutationFn: () =>
      apiRequest("/reports/generate", {
        method: "POST",
        body: JSON.stringify({ report_type: "experiment_pdf", experiment_id: id }),
      }),
    onSuccess: (rpt: any) => {
      addToast({ title: "PDF Summary Generated", variant: "success" });
      downloadAuthorizedFile(`/reports/${rpt.id}/download`, `experiment_${id}.pdf`);
    },
  });

  if (isLoading || !exp) return <Skeleton className="h-64 w-full" />;

  const downloadJson = () => {
    const blob = new Blob([JSON.stringify(exp, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `experiment_${exp.id}_config.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title={exp.name}
        subtitle={`Experiment ID: ${exp.id} · Seed: ${exp.random_seed} · SHA-256: ${exp.dataset_fingerprint || "Unavailable"}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {exp.is_simulated && <Badge variant="simulated">SIMULATED</Badge>}
            <Button size="sm" variant="secondary" onClick={downloadJson}>
              <Download className="w-3.5 h-3.5" /> Export JSON
            </Button>
            <Button size="sm" onClick={() => pdfMut.mutate()} disabled={pdfMut.isPending}>
              <FlaskConical className="w-3.5 h-3.5" /> Export PDF Summary
            </Button>
          </div>
        }
      />

      <div className="flex flex-wrap gap-1 border-b border-[var(--border-default)] pb-2">
        {EXP_TABS.map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-3 py-1.5 text-xs rounded cursor-pointer ${
              tab === t
                ? "bg-[var(--accent)] text-white font-medium"
                : "text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      <Card className="p-4 text-xs">
        {tab === "Summary" && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 font-mono">
            <div>Type: {exp.experiment_type}</div>
            <div>Status: {exp.status}</div>
            <div>Scenario: {exp.scenario || "N/A"}</div>
            <div>Random Seed: {exp.random_seed}</div>
            <div>Model Version: {exp.model_version || "N/A"}</div>
            <div>Dataset Version: {exp.dataset_version_tag || "N/A"}</div>
          </div>
        )}
        {tab === "Dataset" && <pre className="font-mono overflow-x-auto">{JSON.stringify(exp.linked_dataset || { note: "Unavailable" }, null, 2)}</pre>}
        {tab === "Configuration" && <pre className="font-mono overflow-x-auto">{JSON.stringify(exp.parameters, null, 2)}</pre>}
        {tab === "Model" && <pre className="font-mono overflow-x-auto">{JSON.stringify(exp.linked_model || { note: "Unavailable" }, null, 2)}</pre>}
        {tab === "Metrics" && <pre className="font-mono overflow-x-auto">{JSON.stringify(exp.metrics, null, 2)}</pre>}
        {tab === "Drift Events" && <pre className="font-mono overflow-x-auto">{JSON.stringify({ summary: exp.drift_summary, events: exp.recent_drift_events }, null, 2)}</pre>}
        {tab === "Adaptation" && <pre className="font-mono overflow-x-auto">{JSON.stringify(exp.linked_adaptation || { note: "No adaptation linked" }, null, 2)}</pre>}
        {tab === "Artefacts" && <pre className="font-mono overflow-x-auto">{JSON.stringify(exp.resource_metrics, null, 2)}</pre>}
        {tab === "Logs" && (
          <div className="font-mono space-y-1 bg-[var(--bg-subtle)] p-3 rounded">
            {(exp.logs || []).map((l, i) => (
              <div key={i}>{l}</div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
