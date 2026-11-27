import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Cpu, Download, PackageCheck, Zap } from "lucide-react";

import { apiRequest, downloadAuthorizedFile } from "@/services/api";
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

export function EdgeExportPage() {
  const { user, addToast } = useAppStore();
  const qc = useQueryClient();
  const [selectedModelId, setSelectedModelId] = useState("");

  const { data: models = [] } = useQuery<ModelVersion[]>({
    queryKey: ["models"],
    queryFn: () => apiRequest("/models"),
  });
  const { data: exportsList = [] } = useQuery<any[]>({
    queryKey: ["edge-exports"],
    queryFn: () => apiRequest("/edge/exports"),
  });
  const { data: edgeInfo } = useQuery<any>({
    queryKey: ["edge-devices"],
    queryFn: () => apiRequest("/edge/devices"),
  });

  React.useEffect(() => {
    if (!selectedModelId && models.length > 0) {
      setSelectedModelId(models[0].id);
    }
  }, [models.length]);

  const exportMut = useMutation({
    mutationFn: () =>
      apiRequest("/edge/export", {
        method: "POST",
        body: JSON.stringify({ model_version_id: selectedModelId }),
      }),
    onSuccess: (res: any) => {
      addToast({
        title: `INT8 TFLite Export Complete (${res.version})`,
        description: `Compression ratio: ${res.manifest.compression_ratio}x`,
        variant: "success",
      });
      qc.invalidateQueries({ queryKey: ["edge-exports"] });
      qc.invalidateQueries({ queryKey: ["models"] });
    },
    onError: (e: any) => addToast({ title: "INT8 export failed", description: e.message, variant: "error" }),
  });

  const canExport = user && ["admin", "ml_engineer"].includes(user.role);
  const latestExport = exportsList[0];
  const manifest = latestExport?.export_metadata || {};

  return (
    <div className="space-y-5">
      <PageHeader
        title="INT8 Quantization & ESP32 Edge Deployment"
        subtitle="Full-integer TFLite quantization with representative calibration, equivalence verification, C++ byte-array header generation, and ESP32-WROOM-32 integration."
      />

      {canExport && (
        <Card className="p-4 flex flex-wrap items-end gap-3 text-xs">
          <div className="flex-1 min-w-[240px]">
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Select Trained TCN Model for INT8 Export</label>
            <select
              value={selectedModelId}
              onChange={(e) => setSelectedModelId(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)] font-mono"
            >
              {models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.version} [{m.status}] — MAE {m.mae ?? "N/A"}
                </option>
              ))}
            </select>
          </div>
          <Button onClick={() => exportMut.mutate()} disabled={!selectedModelId || exportMut.isPending}>
            <Zap className="w-3.5 h-3.5" /> {exportMut.isPending ? "Quantizing INT8..." : "Export Full-Integer INT8 Package"}
          </Button>
        </Card>
      )}

      {latestExport && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <StatTile label="Latest INT8 Export" value={latestExport.version} meta={manifest.quantization_type || "FULL_INT8"} />
          <StatTile
            label="Quantized Size"
            value={`${Math.round((latestExport.quantized_size_bytes || 0) / 1024)} KB`}
            meta={`Original: ${Math.round((latestExport.model_size_bytes || 0) / 1024)} KB (${manifest.compression_ratio ?? "?"}x)`}
          />
          <StatTile
            label="FP32 vs INT8 MAE Δ"
            value={manifest.equivalence_check?.fp32_vs_int8_mae_diff ?? "N/A"}
            meta={`Max diff: ${manifest.equivalence_check?.fp32_vs_int8_max_diff ?? "N/A"}`}
            badge={<StatusBadge status={manifest.equivalence_check?.validation_passed ? "passed" : "warning"} />}
          />
          <StatTile
            label="Hardware Target"
            value="ESP32-WROOM-32"
            meta="TFLite CPU verified; flash board for on-chip test"
            mono={false}
          />
        </div>
      )}

      <Card className="p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3 flex items-center gap-1.5">
          <PackageCheck className="w-3.5 h-3.5" /> Exported INT8 Deployment Packages
        </h3>
        <DataTable
          data={exportsList}
          pageSize={8}
          columns={[
            { key: "ver", header: "Model Version", render: (e) => <span className="font-mono font-medium">{e.version}</span> },
            { key: "orig", header: "FP32 Size", render: (e) => <span className="font-mono">{e.model_size_bytes} B</span> },
            { key: "int8", header: "INT8 Size", render: (e) => <span className="font-mono">{e.quantized_size_bytes} B</span> },
            { key: "ratio", header: "Compression", render: (e) => <span className="font-mono">{e.export_metadata?.compression_ratio ?? "—"}x</span> },
            {
              key: "eq",
              header: "Equiv MAE Δ",
              render: (e) => <span className="font-mono">{e.export_metadata?.equivalence_check?.fp32_vs_int8_mae_diff ?? "—"}</span>,
            },
            {
              key: "dl",
              header: "Deployment Bundle",
              render: (e) => (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => downloadAuthorizedFile(`/edge/exports/${e.id}/download`, `driftwise_${e.version}_esp32.zip`)}
                >
                  <Download className="w-3.5 h-3.5" /> Download ZIP (.tflite + .h)
                </Button>
              ),
            },
          ]}
        />
      </Card>

      {/* Firmware & Hardware Validation Status */}
      <Card className="p-4 space-y-2 text-xs">
        <div className="flex items-center justify-between">
          <h3 className="font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5" /> ESP32-WROOM-32 Hardware Integration & Firmware Status
          </h3>
          <Badge variant="info">PlatformIO Project: firmware/esp32</Badge>
        </div>
        <p className="text-[var(--text-muted)]">
          Each ZIP package includes <code className="font-mono">model.tflite</code>, <code className="font-mono">model_data.h</code> C++ byte-array header, and <code className="font-mono">deployment_manifest.json</code>.
          Physical board flashing and on-device TFLite Micro execution must be verified on connected ESP32 hardware; virtual nodes run in clearly labelled SIMULATED mode.
        </p>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-2 pt-2">
          {(edgeInfo?.devices || []).map((d: any) => (
            <div key={d.id} className="p-2.5 rounded border border-[var(--border-default)]">
              <div className="flex items-center justify-between">
                <span className="font-mono font-medium">{d.device_uid}</span>
                {d.is_simulated ? <Badge variant="simulated">SIMULATED</Badge> : <Badge variant="info">HARDWARE</Badge>}
              </div>
              <div className="text-[11px] text-[var(--text-muted)] mt-1">
                FW: {d.firmware_version} · Status: {d.connection_status}
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
