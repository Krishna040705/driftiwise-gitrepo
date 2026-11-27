import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Cpu, Play, Sliders } from "lucide-react";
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
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  DataTable,
  PageHeader,
  StatTile,
  StatusBadge,
} from "@/components/ui/Primitives";
import type { ModelVersion } from "@/types";

export function ModelStudioPage() {
  const { user, addToast } = useAppStore();
  const qc = useQueryClient();

  const { data: datasets = [] } = useQuery<any[]>({
    queryKey: ["datasets"],
    queryFn: () => apiRequest("/datasets"),
  });
  const { data: models = [] } = useQuery<ModelVersion[]>({
    queryKey: ["models"],
    queryFn: () => apiRequest("/models"),
  });
  const { data: runs = [] } = useQuery<any[]>({
    queryKey: ["training-runs"],
    queryFn: () => apiRequest("/training-runs"),
  });

  const preprocessedVersions = datasets.flatMap((ds) =>
    (ds.versions || [])
      .filter((v: any) => v.has_processed_artifact)
      .map((v: any) => ({ ...v, dataset_name: ds.name, is_synthetic: ds.is_synthetic }))
  );

  const [dsVersionId, setDsVersionId] = useState("");
  const [channelsStr, setChannelsStr] = useState("24,24,16");
  const [dilationsStr, setDilationsStr] = useState("1,2,4");
  const [kernelSize, setKernelSize] = useState(3);
  const [epochs, setEpochs] = useState(12);
  const [batchSize, setBatchSize] = useState(32);
  const [learningRate, setLearningRate] = useState(0.0015);
  const [randomSeed, setRandomSeed] = useState(42);
  const [selectedModelId, setSelectedModelId] = useState<string | null>(null);

  React.useEffect(() => {
    if (!dsVersionId && preprocessedVersions.length > 0) {
      setDsVersionId(preprocessedVersions[0].id);
    }
  }, [preprocessedVersions.length]);

  React.useEffect(() => {
    if (!selectedModelId && models.length > 0) {
      setSelectedModelId(models[0].id);
    }
  }, [models.length]);

  const trainMut = useMutation({
    mutationFn: () =>
      apiRequest("/models/train", {
        method: "POST",
        body: JSON.stringify({
          dataset_version_id: dsVersionId,
          channels: channelsStr.split(",").map((s) => Number(s.trim())).filter(Boolean),
          dilation_rates: dilationsStr.split(",").map((s) => Number(s.trim())).filter(Boolean),
          kernel_size: Number(kernelSize),
          epochs: Number(epochs),
          batch_size: Number(batchSize),
          learning_rate: Number(learningRate),
          random_seed: Number(randomSeed),
        }),
      }),
    onSuccess: (res: any) => {
      addToast({
        title: `Trained ${res.model.version}`,
        description: `MAE=${res.model.mae}, RMSE=${res.model.rmse}`,
        variant: "success",
      });
      setSelectedModelId(res.model.id);
      qc.invalidateQueries({ queryKey: ["models"] });
      qc.invalidateQueries({ queryKey: ["training-runs"] });
      qc.invalidateQueries({ queryKey: ["experiments"] });
    },
    onError: (e: any) => addToast({ title: "Training failed", description: e.message, variant: "error" }),
  });

  const activeModel = models.find((m) => m.id === selectedModelId) || models[0];
  const activeRun = runs.find((r) => r.model_version_id === activeModel?.id);
  const canTrain = user && ["admin", "ml_engineer"].includes(user.role);

  return (
    <div className="space-y-5">
      <PageHeader
        title="TCN Model Studio"
        subtitle="Train causal, dilated residual Temporal Convolutional Networks with chronological splits and baseline comparison."
      />

      {canTrain && (
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between border-b border-[var(--border-default)] pb-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider flex items-center gap-1.5">
              <Sliders className="w-3.5 h-3.5 text-[var(--accent)]" /> TCN Architecture & Training Pipeline
            </h3>
            <span className="text-[11px] font-mono text-[var(--text-muted)]">TensorFlow/Keras Causal Dilated Conv1D</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <div className="lg:col-span-2">
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Preprocessed Dataset Version</label>
              <select
                value={dsVersionId}
                onChange={(e) => setDsVersionId(e.target.value)}
                className="w-full px-2.5 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              >
                {preprocessedVersions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.dataset_name} ({v.version_tag}) — Target: {v.target_column}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Residual Channels</label>
              <input
                value={channelsStr}
                onChange={(e) => setChannelsStr(e.target.value)}
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Dilation Rates</label>
              <input
                value={dilationsStr}
                onChange={(e) => setDilationsStr(e.target.value)}
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Kernel Size</label>
              <input
                type="number"
                min={2}
                max={7}
                value={kernelSize}
                onChange={(e) => setKernelSize(Number(e.target.value))}
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Epochs</label>
              <input
                type="number"
                min={1}
                max={100}
                value={epochs}
                onChange={(e) => setEpochs(Number(e.target.value))}
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Learning Rate</label>
              <input
                type="number"
                step="0.0001"
                value={learningRate}
                onChange={(e) => setLearningRate(Number(e.target.value))}
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Random Seed</label>
              <input
                type="number"
                value={randomSeed}
                onChange={(e) => setRandomSeed(Number(e.target.value))}
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
          </div>
          <div className="flex justify-end">
            <Button onClick={() => trainMut.mutate()} disabled={trainMut.isPending || !dsVersionId}>
              <Play className="w-3.5 h-3.5" /> {trainMut.isPending ? "Training TCN..." : "Train Candidate TCN"}
            </Button>
          </div>
        </Card>
      )}

      {activeModel && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <StatTile label="Selected Model" value={activeModel.version} meta={`Target: ${activeModel.target_column}`} badge={<StatusBadge status={activeModel.status} />} />
            <StatTile label="Test MAE / RMSE" value={`${activeModel.mae ?? "N/A"} / ${activeModel.rmse ?? "N/A"}`} meta={`Persistence MAE: ${activeModel.baseline_mae ?? "N/A"}`} />
            <StatTile label="Inference Latency" value={`${activeModel.inference_latency_ms ?? "N/A"} ms`} meta={`Size: ${activeModel.model_size_bytes ? Math.round(activeModel.model_size_bytes / 1024) + " KB" : "N/A"}`} />
            <StatTile label="Calibrated HDDM Thresh" value={activeModel.error_threshold_calibration ?? "N/A"} meta="Computed from validation split" />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card className="p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3">
                Training & Validation Loss Curve ({activeModel.version})
              </h3>
              <div className="h-60">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={activeRun?.loss_history || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-default)" />
                    <XAxis dataKey="epoch" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line type="monotone" dataKey="loss" name="Train MSE" stroke="#4f46e5" strokeWidth={2} />
                    <Line type="monotone" dataKey="val_loss" name="Val MSE" stroke="#0d9488" strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3">
                Held-Out Evaluation: Prediction vs Actual
              </h3>
              <div className="h-60">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={activeModel.evaluation_samples || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-default)" />
                    <XAxis dataKey="index" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line type="monotone" dataKey="actual" name="Actual" stroke="#0f172a" dot={false} strokeWidth={1.75} />
                    <Line type="monotone" dataKey="predicted" name="TCN Pred" stroke="#4f46e5" dot={false} strokeWidth={1.75} />
                    <Line type="monotone" dataKey="persistence" name="Persistence" stroke="#94a3b8" dot={false} strokeDasharray="4 4" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>
        </>
      )}

      <Card className="p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3 flex items-center gap-1.5">
          <Cpu className="w-3.5 h-3.5" /> Trained TCN Models & Runs
        </h3>
        <DataTable
          data={models}
          pageSize={8}
          onRowClick={(m) => setSelectedModelId(m.id)}
          columns={[
            { key: "ver", header: "Version", render: (m) => <span className="font-mono font-medium text-[var(--accent)]">{m.version}</span> },
            { key: "st", header: "Status", render: (m) => <StatusBadge status={m.status} /> },
            { key: "tgt", header: "Target", render: (m) => <span className="font-mono">{m.target_column}</span> },
            { key: "mae", header: "MAE", render: (m) => <span className="font-mono">{m.mae ?? "—"}</span> },
            { key: "rmse", header: "RMSE", render: (m) => <span className="font-mono">{m.rmse ?? "—"}</span> },
            { key: "base", header: "Baseline MAE", render: (m) => <span className="font-mono">{m.baseline_mae ?? "—"}</span> },
            { key: "lat", header: "Latency", render: (m) => <span className="font-mono">{m.inference_latency_ms ?? "—"} ms</span> },
          ]}
        />
      </Card>
    </div>
  );
}
