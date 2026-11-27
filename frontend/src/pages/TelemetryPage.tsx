import React, { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Radio } from "lucide-react";

import { apiRequest } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import { Badge, Card, DataTable, PageHeader, StatusBadge } from "@/components/ui/Primitives";
import type { Device } from "@/types";

export function TelemetryPage() {
  const { selectedDeviceId } = useAppStore();
  const qc = useQueryClient();
  const [wsConnected, setWsConnected] = useState(false);

  const { data: devices = [] } = useQuery<Device[]>({
    queryKey: ["devices"],
    queryFn: () => apiRequest<Device[]>("/devices"),
  });

  const targetId = selectedDeviceId || devices[0]?.id;

  const { data: telemetry = [] } = useQuery<any[]>({
    queryKey: ["telemetry-stream", targetId],
    queryFn: () => apiRequest(`/devices/${targetId}/telemetry?limit=150&include_invalid=true`),
    enabled: !!targetId,
    refetchInterval: 4_000,
  });

  useEffect(() => {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/live`);
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onmessage = () => {
      qc.invalidateQueries({ queryKey: ["telemetry-stream", targetId] });
    };
    return () => ws.close();
  }, [qc, targetId]);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Live Telemetry Inspector"
        subtitle="Validated and rejected sensor ingestion records with TCN predictions and HDDM error states."
        actions={
          <Badge variant={wsConnected ? "healthy" : "warning"}>
            <Radio className="w-3 h-3" /> {wsConnected ? "WebSocket Live" : "Polling Mode"}
          </Badge>
        }
      />

      <Card className="p-4">
        <DataTable
          data={[...telemetry].reverse()}
          pageSize={15}
          searchPlaceholder="Filter by source, drift status, or validation error..."
          searchFilter={(r, q) =>
            (r.source || "").toLowerCase().includes(q) ||
            (r.drift_status || "").toLowerCase().includes(q) ||
            (r.validation_error || "").toLowerCase().includes(q)
          }
          columns={[
            { key: "ts", header: "Timestamp", render: (r) => <span className="font-mono text-[11px]">{new Date(r.timestamp).toLocaleTimeString([], { hour12: false })}</span> },
            { key: "src", header: "Source", render: (r) => <span className="font-mono">{r.source}</span> },
            { key: "sim", header: "Label", render: (r) => (r.is_simulated ? <Badge variant="simulated">SIM</Badge> : <Badge variant="info">HW</Badge>) },
            { key: "valid", header: "Valid", render: (r) => <StatusBadge status={r.is_valid ? "ok" : "failed"} /> },
            { key: "temp", header: "Temp °C", render: (r) => <span className="font-mono">{r.temperature ?? "—"}</span> },
            { key: "hum", header: "Hum %", render: (r) => <span className="font-mono">{r.humidity ?? "—"}</span> },
            { key: "gas", header: "Gas", render: (r) => <span className="font-mono">{r.gas_resistance ?? "—"}</span> },
            { key: "pred", header: "Pred", render: (r) => <span className="font-mono">{r.predicted_value ?? "—"}</span> },
            { key: "err", header: "|Error|", render: (r) => <span className="font-mono">{r.prediction_error ?? "—"}</span> },
            { key: "drift", header: "HDDM", render: (r) => (r.drift_status ? <StatusBadge status={r.drift_status} /> : "—") },
          ]}
        />
      </Card>
    </div>
  );
}
