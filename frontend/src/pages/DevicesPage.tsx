import React, { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Cpu, Plus, Power, Send, Trash2 } from "lucide-react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { apiRequest } from "@/services/api";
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
  StatusBadge,
} from "@/components/ui/Primitives";
import type { Device } from "@/types";

export function DevicesPage() {
  const { user, addToast } = useAppStore();
  const qc = useQueryClient();
  const [filterMode, setFilterMode] = useState<"all" | "sim" | "hw">("all");
  const [showAdd, setShowAdd] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Device | null>(null);

  const [deviceUid, setDeviceUid] = useState("");
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const [isSimulated, setIsSimulated] = useState(true);
  const [firmwareVersion, setFirmwareVersion] = useState("1.2.0-sim");

  const { data: devices = [], isLoading, error, refetch } = useQuery<Device[]>({
    queryKey: ["devices"],
    queryFn: () => apiRequest<Device[]>("/devices"),
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiRequest("/devices", {
        method: "POST",
        body: JSON.stringify({
          device_uid: deviceUid,
          name,
          location,
          is_simulated: isSimulated,
          firmware_version: firmwareVersion,
          hardware_profile: "ESP32-WROOM-32",
        }),
      }),
    onSuccess: () => {
      addToast({ title: "Device registered", variant: "success" });
      qc.invalidateQueries({ queryKey: ["devices"] });
      setShowAdd(false);
      setDeviceUid("");
      setName("");
      setLocation("");
    },
    onError: (e: any) => addToast({ title: "Registration failed", description: e.message, variant: "error" }),
  });

  const toggleMut = useMutation({
    mutationFn: (d: Device) =>
      apiRequest(`/devices/${d.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_enabled: !d.is_enabled }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["devices"] });
      addToast({ title: "Device state updated", variant: "info" });
    },
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/devices/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["devices"] });
      addToast({ title: "Device deleted", variant: "success" });
      setDeleteTarget(null);
    },
    onError: (e: any) => addToast({ title: "Delete failed", description: e.message, variant: "error" }),
  });

  const canManage = user && ["admin", "device_operator", "ml_engineer"].includes(user.role);
  const canDelete = user && ["admin", "device_operator"].includes(user.role);

  const filtered = devices.filter((d) => {
    if (filterMode === "sim") return d.is_simulated;
    if (filterMode === "hw") return !d.is_simulated;
    return true;
  });

  if (isLoading) return <Skeleton className="h-64 w-full" />;
  if (error) return <ErrorState message={(error as Error).message} onRetry={() => refetch()} />;

  return (
    <div className="space-y-5">
      <PageHeader
        title="ESP32 Device Fleet & Provisioning"
        subtitle="Manage virtual ESP32 simulators and hardware ESP32-WROOM-32 nodes with strict source labeling."
        actions={
          <>
            <div className="flex rounded border border-[var(--border-default)] overflow-hidden text-xs">
              {(["all", "sim", "hw"] as const).map((m) => (
                <button
                  key={m}
                  onClick={() => setFilterMode(m)}
                  className={`px-2.5 py-1 cursor-pointer ${
                    filterMode === m
                      ? "bg-[var(--accent)] text-white"
                      : "bg-[var(--bg-surface)] text-[var(--text-secondary)]"
                  }`}
                >
                  {m === "all" ? "All" : m === "sim" ? "Simulated" : "Hardware"}
                </button>
              ))}
            </div>
            {canManage && (
              <Button size="sm" onClick={() => setShowAdd(!showAdd)}>
                <Plus className="w-3.5 h-3.5" /> Register Device
              </Button>
            )}
          </>
        }
      />

      {showAdd && (
        <Card className="p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider mb-3">Register New ESP32-WROOM-32 Node</h3>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              createMut.mutate();
            }}
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end"
          >
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Device UID</label>
              <input
                required
                value={deviceUid}
                onChange={(e) => setDeviceUid(e.target.value)}
                placeholder="ESP32-SIM-03"
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Display Name</label>
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Lab Zone C Node"
                className="w-full px-2.5 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Location</label>
              <input
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                placeholder="Building A · Room 204"
                className="w-full px-2.5 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-muted)] mb-1">Operating Mode</label>
              <select
                value={isSimulated ? "sim" : "hw"}
                onChange={(e) => {
                  const sim = e.target.value === "sim";
                  setIsSimulated(sim);
                  setFirmwareVersion(sim ? "1.2.0-sim" : "1.0.0-tflm-ready");
                }}
                className="w-full px-2.5 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
              >
                <option value="sim">Virtual Simulator (SIMULATED)</option>
                <option value="hw">Physical Hardware (ESP32-WROOM-32)</option>
              </select>
            </div>
            <div className="flex gap-2">
              <Button type="submit" disabled={createMut.isPending}>
                {createMut.isPending ? "Saving..." : "Create"}
              </Button>
              <Button type="button" variant="secondary" onClick={() => setShowAdd(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      <DataTable
        data={filtered}
        searchPlaceholder="Search device UID, name, or location..."
        searchFilter={(d, q) =>
          d.device_uid.toLowerCase().includes(q) ||
          d.name.toLowerCase().includes(q) ||
          (d.location || "").toLowerCase().includes(q)
        }
        columns={[
          {
            key: "uid",
            header: "Device UID",
            render: (d) => (
              <Link to={`/devices/${d.id}`} className="font-mono font-medium text-[var(--accent)] hover:underline">
                {d.device_uid}
              </Link>
            ),
          },
          { key: "name", header: "Name", render: (d) => <span className="font-medium">{d.name}</span> },
          {
            key: "mode",
            header: "Type",
            render: (d) =>
              d.is_simulated ? <Badge variant="simulated">SIMULATED</Badge> : <Badge variant="info">HARDWARE</Badge>,
          },
          { key: "status", header: "Status", render: (d) => <StatusBadge status={d.connection_status} /> },
          { key: "pairing", header: "QR Pairing", render: (d) => <StatusBadge status={d.pairing_status} /> },
          { key: "model", header: "Active Model", render: (d) => <span className="font-mono">{d.active_model_version || "Default"}</span> },
          { key: "records", header: "Records", render: (d) => <span className="font-mono">{d.total_telemetry_records ?? 0}</span> },
          {
            key: "actions",
            header: "Actions",
            render: (d) => (
              <div className="flex items-center gap-1">
                {canManage && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => toggleMut.mutate(d)}
                    title={d.is_enabled ? "Disable device" : "Enable device"}
                  >
                    <Power className="w-3.5 h-3.5" />
                  </Button>
                )}
                {canDelete && (
                  <Button size="sm" variant="ghost" onClick={() => setDeleteTarget(d)} title="Delete device">
                    <Trash2 className="w-3.5 h-3.5 text-[var(--danger)]" />
                  </Button>
                )}
              </div>
            ),
          },
        ]}
      />

      <ConfirmDialog
        open={!!deleteTarget}
        title="Delete Device"
        message={`Delete ${deleteTarget?.device_uid} and all associated telemetry history? This cannot be undone.`}
        confirmLabel="Delete Device"
        danger
        onConfirm={() => deleteTarget && deleteMut.mutate(deleteTarget.id)}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}

export function DeviceDetailPage() {
  const { id } = useParams();
  const { addToast } = useAppStore();
  const qc = useQueryClient();

  const [temp, setTemp] = useState("23.4");
  const [hum, setHum] = useState("48.2");
  const [pres, setPres] = useState("1012.8");
  const [gas, setGas] = useState("235.0");
  const [lux, setLux] = useState("310.0");
  const [motion, setMotion] = useState("0.12");

  const { data: device, isLoading } = useQuery<Device>({
    queryKey: ["device", id],
    queryFn: () => apiRequest<Device>(`/devices/${id}`),
    enabled: !!id,
  });

  const { data: health } = useQuery<any>({
    queryKey: ["device-health", id],
    queryFn: () => apiRequest(`/devices/${id}/health`),
    enabled: !!id,
    refetchInterval: 10_000,
  });

  const { data: telemetry = [] } = useQuery<any[]>({
    queryKey: ["device-telemetry", id],
    queryFn: () => apiRequest(`/devices/${id}/telemetry?limit=80&include_invalid=true`),
    enabled: !!id,
    refetchInterval: 5_000,
  });

  const ingestMut = useMutation({
    mutationFn: () =>
      apiRequest(`/devices/${id}/telemetry`, {
        method: "POST",
        body: JSON.stringify({
          temperature: Number(temp),
          humidity: Number(hum),
          pressure: Number(pres),
          gas_resistance: Number(gas),
          light_lux: Number(lux),
          motion_accel: Number(motion),
          is_simulated: device?.is_simulated ?? true,
        }),
      }),
    onSuccess: (res: any) => {
      addToast({
        title: "Telemetry ingested",
        description: res.predicted_value != null ? `TCN pred=${res.predicted_value}, err=${res.prediction_error}` : "Stored reading",
        variant: "success",
      });
      qc.invalidateQueries({ queryKey: ["device-telemetry", id] });
      qc.invalidateQueries({ queryKey: ["device-health", id] });
    },
    onError: (e: any) => addToast({ title: "Telemetry rejected", description: e.message, variant: "error" }),
  });

  if (isLoading || !device) return <Skeleton className="h-64 w-full" />;

  const validSeries = telemetry
    .filter((t) => t.is_valid)
    .map((t) => ({
      ...t,
      timeLabel: new Date(t.timestamp).toLocaleTimeString([], { hour12: false }),
    }));

  return (
    <div className="space-y-5">
      <PageHeader
        title={`${device.device_uid} — ${device.name}`}
        subtitle={`${device.hardware_profile} · ${device.location || "No location"} · Firmware ${device.firmware_version}`}
        actions={
          <div className="flex items-center gap-2">
            {device.is_simulated ? <Badge variant="simulated">SIMULATED</Badge> : <Badge variant="info">HARDWARE</Badge>}
            <StatusBadge status={device.connection_status} />
            <StatusBadge status={device.pairing_status} />
          </div>
        }
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatTile label="Total Telemetry" value={health?.total_records ?? 0} />
        <StatTile label="Validity Rate" value={`${health?.validity_rate_pct ?? 100}%`} meta={`${health?.invalid_records ?? 0} rejected`} />
        <StatTile label="Mean Pred Error" value={health?.mean_prediction_error ?? "N/A"} />
        <StatTile label="Active Model" value={device.active_model_version || "Default"} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="p-4 lg:col-span-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-3">
            Device Sensor & TCN Prediction History
          </h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={validSeries}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-default)" />
                <XAxis dataKey="timeLabel" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 10 }} />
                <Tooltip />
                <Line type="monotone" dataKey="temperature" name="Temperature (°C)" stroke="#4f46e5" dot={false} />
                <Line type="monotone" dataKey="predicted_value" name="TCN Prediction" stroke="#0d9488" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-4 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5" /> Send Manual JSON Telemetry
          </h3>
          <div className="grid grid-cols-2 gap-2 text-xs">
            {[
              ["Temp (°C)", temp, setTemp],
              ["Humidity (%)", hum, setHum],
              ["Pressure (hPa)", pres, setPres],
              ["Gas (kOhm)", gas, setGas],
              ["Light (lux)", lux, setLux],
              ["Motion (g)", motion, setMotion],
            ].map(([lbl, val, setter]: any) => (
              <div key={lbl}>
                <label className="block text-[11px] text-[var(--text-muted)] mb-0.5">{lbl}</label>
                <input
                  type="number"
                  step="any"
                  value={val}
                  onChange={(e) => setter(e.target.value)}
                  className="w-full px-2 py-1 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
                />
              </div>
            ))}
          </div>
          <Button className="w-full" onClick={() => ingestMut.mutate()} disabled={ingestMut.isPending}>
            <Send className="w-3.5 h-3.5" /> {ingestMut.isPending ? "Ingesting..." : "Ingest Telemetry Reading"}
          </Button>
        </Card>
      </div>
    </div>
  );
}
