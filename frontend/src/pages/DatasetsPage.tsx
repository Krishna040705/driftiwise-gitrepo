import React, { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Database, Download, FileSpreadsheet, Play, Trash2, Upload } from "lucide-react";

import { apiRequest, downloadAuthorizedFile } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  DataTable,
  ErrorState,
  PageHeader,
  Skeleton,
  StatTile,
} from "@/components/ui/Primitives";

export function DatasetsPage() {
  const { user, addToast } = useAppStore();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [isSynthetic, setIsSynthetic] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [deleteId, setDeleteId] = useState<string | null>(null);

  const { data: datasets = [], isLoading, error, refetch } = useQuery<any[]>({
    queryKey: ["datasets"],
    queryFn: () => apiRequest("/datasets"),
  });

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || !name.trim()) return;
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("name", name.trim());
      if (description) form.append("description", description);
      form.append("is_synthetic", String(isSynthetic));
      await apiRequest("/datasets/upload", { method: "POST", body: form });
      addToast({ title: "CSV dataset uploaded and fingerprinted", variant: "success" });
      qc.invalidateQueries({ queryKey: ["datasets"] });
      setName("");
      setDescription("");
      setFile(null);
    } catch (err: any) {
      addToast({ title: "Upload failed", description: err.message, variant: "error" });
    } finally {
      setUploading(false);
    }
  };

  const deleteMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/datasets/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      addToast({ title: "Dataset deleted", variant: "success" });
      qc.invalidateQueries({ queryKey: ["datasets"] });
      setDeleteId(null);
    },
  });

  const canEdit = user && ["admin", "ml_engineer"].includes(user.role);

  if (isLoading) return <Skeleton className="h-64 w-full" />;
  if (error) return <ErrorState message={(error as Error).message} onRetry={() => refetch()} />;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Sensor Dataset Lab"
        subtitle="Upload CSV sensor recordings, inspect quality metrics, configure chronological splits, and generate SHA-256 dataset versions."
      />

      {canEdit && (
        <Card className="p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider mb-3 flex items-center gap-1.5">
            <Upload className="w-3.5 h-3.5 text-[var(--accent)]" /> Upload New Sensor CSV
          </h3>
          <form onSubmit={handleUpload} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Dataset Name</label>
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Smart Building Week 1"
                className="w-full px-2.5 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Description</label>
              <input
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="10s multi-sensor measurements"
                className="w-full px-2.5 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">CSV File</label>
              <input
                type="file"
                accept=".csv"
                required
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                className="w-full text-xs"
              />
            </div>
            <label className="flex items-center gap-2 text-xs pb-1.5">
              <input type="checkbox" checked={isSynthetic} onChange={(e) => setIsSynthetic(e.target.checked)} />
              <span>Mark as SYNTHETIC</span>
            </label>
            <Button type="submit" disabled={uploading || !file}>
              {uploading ? "Uploading & Hashing..." : "Upload CSV"}
            </Button>
          </form>
        </Card>
      )}

      <DataTable
        data={datasets}
        searchPlaceholder="Search datasets..."
        searchFilter={(d, q) => d.name.toLowerCase().includes(q)}
        columns={[
          {
            key: "name",
            header: "Dataset",
            render: (d) => (
              <Link to={`/datasets/${d.id}`} className="font-medium text-[var(--accent)] hover:underline">
                {d.name}
              </Link>
            ),
          },
          {
            key: "type",
            header: "Source",
            render: (d) => (d.is_synthetic ? <Badge variant="simulated">SYNTHETIC</Badge> : <Badge variant="info">CSV UPLOAD</Badge>),
          },
          { key: "ver", header: "Latest Version", render: (d) => <span className="font-mono">{d.latest_version?.version_tag || "—"}</span> },
          { key: "rows", header: "Rows", render: (d) => <span className="font-mono">{d.latest_version?.row_count ?? 0}</span> },
          {
            key: "quality",
            header: "Quality Score",
            render: (d) => <span className="font-mono">{d.latest_version?.quality_report?.quality_score ?? "N/A"}%</span>,
          },
          {
            key: "sha",
            header: "SHA-256",
            render: (d) => <span className="font-mono text-[11px]">{d.latest_version?.sha256_fingerprint?.slice(0, 14)}...</span>,
          },
          {
            key: "actions",
            header: "Actions",
            render: (d) => (
              <div className="flex items-center gap-1.5">
                <Link to={`/datasets/${d.id}`}>
                  <Button size="sm" variant="secondary">Inspect & Preprocess</Button>
                </Link>
                {canEdit && (
                  <Button size="sm" variant="ghost" onClick={() => setDeleteId(d.id)}>
                    <Trash2 className="w-3.5 h-3.5 text-[var(--danger)]" />
                  </Button>
                )}
              </div>
            ),
          },
        ]}
      />

      <ConfirmDialog
        open={!!deleteId}
        title="Delete Dataset"
        message="Remove this dataset and its preprocessing versions?"
        confirmLabel="Delete"
        danger
        onConfirm={() => deleteId && deleteMut.mutate(deleteId)}
        onCancel={() => setDeleteId(null)}
      />
    </div>
  );
}

export function DatasetDetailPage() {
  const { id } = useParams();
  const { addToast } = useAppStore();
  const qc = useQueryClient();

  const { data: dataset, isLoading } = useQuery<any>({
    queryKey: ["dataset", id],
    queryFn: () => apiRequest(`/datasets/${id}`),
    enabled: !!id,
  });

  const { data: preview } = useQuery<any>({
    queryKey: ["dataset-preview", id],
    queryFn: () => apiRequest(`/datasets/${id}/preview?rows=15`),
    enabled: !!id,
  });

  const latest = dataset?.latest_version;
  const [tsCol, setTsCol] = useState("");
  const [targetCol, setTargetCol] = useState("");
  const [selectedFeatures, setSelectedFeatures] = useState<string[]>([]);
  const [missingStrategy, setMissingStrategy] = useState("linear");
  const [normalization, setNormalization] = useState("standard");
  const [windowSize, setWindowSize] = useState(24);
  const [horizon, setHorizon] = useState(1);

  React.useEffect(() => {
    if (latest) {
      setTsCol(latest.timestamp_column || latest.inferred_schema?.timestamp_candidates?.[0] || "");
      setTargetCol(latest.target_column || latest.inferred_schema?.numeric_columns?.[0] || "");
      setSelectedFeatures(latest.feature_columns || latest.inferred_schema?.numeric_columns || []);
    }
  }, [latest?.id]);

  const preprocessMut = useMutation({
    mutationFn: () =>
      apiRequest(`/datasets/${id}/preprocess`, {
        method: "POST",
        body: JSON.stringify({
          timestamp_column: tsCol,
          device_id_column: latest?.device_id_column || null,
          target_column: targetCol,
          feature_columns: selectedFeatures,
          missing_strategy: missingStrategy,
          normalization,
          window_size: Number(windowSize),
          horizon: Number(horizon),
          train_ratio: 0.7,
          val_ratio: 0.15,
        }),
      }),
    onSuccess: () => {
      addToast({ title: "Chronological preprocessing & windowing completed", variant: "success" });
      qc.invalidateQueries({ queryKey: ["dataset", id] });
    },
    onError: (e: any) => addToast({ title: "Preprocessing failed", description: e.message, variant: "error" }),
  });

  if (isLoading || !dataset) return <Skeleton className="h-64 w-full" />;

  const q = latest?.quality_report || {};
  const splits = latest?.split_boundaries || {};

  return (
    <div className="space-y-5">
      <PageHeader
        title={dataset.name}
        subtitle={`Version ${latest?.version_tag} · SHA-256: ${latest?.sha256_fingerprint}`}
        actions={
          <>
            {dataset.is_synthetic && <Badge variant="simulated">SYNTHETIC DATA</Badge>}
            {latest?.has_processed_artifact && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => downloadAuthorizedFile(`/datasets/${id}/download-processed`, `${dataset.id}_processed.csv`)}
              >
                <Download className="w-3.5 h-3.5" /> Download Processed CSV
              </Button>
            )}
          </>
        }
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatTile label="Rows" value={latest?.row_count ?? 0} meta={`${latest?.column_count ?? 0} columns`} />
        <StatTile label="Quality Score" value={`${q.quality_score ?? "N/A"}%`} meta={`Missing cells: ${q.total_missing_cells ?? 0}`} />
        <StatTile label="Duplicates / Out-of-order" value={`${q.duplicate_rows ?? 0} / ${q.out_of_order_timestamps ?? 0}`} />
        <StatTile label="Chrono Windows" value={splits.train_windows ? `${splits.train_windows}/${splits.val_windows}/${splits.test_windows}` : "Not windowed"} meta="Train / Val / Test" />
      </div>

      {/* Preprocessing Config */}
      <Card className="p-4 space-y-4">
        <div className="flex items-center justify-between border-b border-[var(--border-default)] pb-2.5">
          <h3 className="text-xs font-semibold uppercase tracking-wider flex items-center gap-1.5">
            <Database className="w-3.5 h-3.5 text-[var(--accent)]" /> Chronological Preprocessing & Sliding Windows
          </h3>
          <span className="text-[11px] text-[var(--text-muted)]">No future-data shuffling · Scaler fit on train split only</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Timestamp Column</label>
            <select
              value={tsCol}
              onChange={(e) => setTsCol(e.target.value)}
              className="w-full px-2 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            >
              {(preview?.columns || []).map((c: any) => (
                <option key={c.name} value={c.name}>{c.name}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Target Variable</label>
            <select
              value={targetCol}
              onChange={(e) => setTargetCol(e.target.value)}
              className="w-full px-2 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            >
              {(preview?.numeric_columns || []).map((col: string) => (
                <option key={col} value={col}>{col}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Missing Strategy</label>
            <select
              value={missingStrategy}
              onChange={(e) => setMissingStrategy(e.target.value)}
              className="w-full px-2 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            >
              <option value="linear">Linear Interpolation</option>
              <option value="ffill">Forward Fill</option>
              <option value="bfill">Backward Fill</option>
              <option value="mean">Column Mean</option>
              <option value="drop">Drop Missing Rows</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Normalization</label>
            <select
              value={normalization}
              onChange={(e) => setNormalization(e.target.value)}
              className="w-full px-2 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            >
              <option value="standard">StandardScaler (Z-score)</option>
              <option value="minmax">MinMax [0, 1]</option>
              <option value="none">None</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Window Size</label>
            <input
              type="number"
              min={4}
              max={128}
              value={windowSize}
              onChange={(e) => setWindowSize(Number(e.target.value))}
              className="w-full px-2 py-1.5 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            />
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Forecast Horizon</label>
            <input
              type="number"
              min={1}
              max={24}
              value={horizon}
              onChange={(e) => setHorizon(Number(e.target.value))}
              className="w-full px-2 py-1.5 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            />
          </div>
        </div>

        <div>
          <label className="block text-[11px] text-[var(--text-muted)] mb-1.5">Selected Input Features</label>
          <div className="flex flex-wrap gap-2">
            {(preview?.numeric_columns || []).map((col: string) => {
              const checked = selectedFeatures.includes(col);
              return (
                <label
                  key={col}
                  className="flex items-center gap-1.5 px-2.5 py-1 rounded border border-[var(--border-default)] text-xs cursor-pointer bg-[var(--bg-subtle)]"
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() =>
                      setSelectedFeatures((prev) =>
                        checked ? prev.filter((f) => f !== col) : [...prev, col]
                      )
                    }
                  />
                  <span className="font-mono">{col}</span>
                </label>
              );
            })}
          </div>
        </div>

        <div className="flex justify-end">
          <Button onClick={() => preprocessMut.mutate()} disabled={preprocessMut.isPending || selectedFeatures.length === 0}>
            <Play className="w-3.5 h-3.5" /> {preprocessMut.isPending ? "Processing..." : "Run Preprocessing & Save Version"}
          </Button>
        </div>
      </Card>

      {/* Preview Table */}
      <Card className="p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider mb-3 flex items-center gap-1.5">
          <FileSpreadsheet className="w-3.5 h-3.5" /> Raw Dataset Preview (First 15 Rows)
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)] bg-[var(--bg-subtle)]">
                {(preview?.columns || []).map((c: any) => (
                  <th key={c.name} className="px-2.5 py-1.5 font-mono text-[11px] text-[var(--text-muted)]">
                    {c.name} <span className="text-[10px]">({c.inferred_type})</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {(preview?.preview || []).map((row: any, idx: number) => (
                <tr key={idx}>
                  {(preview?.columns || []).map((c: any) => (
                    <td key={c.name} className="px-2.5 py-1 font-mono text-[11px] whitespace-nowrap">
                      {row[c.name] !== null && row[c.name] !== undefined ? String(row[c.name]) : "NULL"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
