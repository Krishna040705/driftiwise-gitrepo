import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileBarChart2, History, Settings, UserPlus, Users } from "lucide-react";

import { apiRequest, downloadAuthorizedFile } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  DataTable,
  PageHeader,
  StatusBadge,
} from "@/components/ui/Primitives";

export function ReportsPage() {
  const { addToast } = useAppStore();
  const qc = useQueryClient();

  const { data: reports = [] } = useQuery<any[]>({
    queryKey: ["reports"],
    queryFn: () => apiRequest("/reports"),
  });

  const genMut = useMutation({
    mutationFn: (report_type: string) =>
      apiRequest("/reports/generate", {
        method: "POST",
        body: JSON.stringify({ report_type }),
      }),
    onSuccess: (rpt: any) => {
      addToast({ title: `Generated ${rpt.title}`, variant: "success" });
      qc.invalidateQueries({ queryKey: ["reports"] });
    },
    onError: (e: any) => addToast({ title: "Report failed", description: e.message, variant: "error" }),
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Reports & Evidence Center"
        subtitle="Generate downloadable experiment PDF summaries, model metrics CSVs, drift event logs, and audit exports from actual stored records."
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        {[
          ["experiment_pdf", "Experiment Summary PDF"],
          ["metrics_csv", "Model Metrics CSV"],
          ["drift_csv", "HDDM Drift Events CSV"],
          ["model_json", "Model Metadata JSON"],
          ["audit_csv", "Audit History CSV"],
        ].map(([rtype, label]) => (
          <Card key={rtype} className="p-3.5 flex flex-col justify-between gap-3">
            <div className="text-xs font-medium flex items-center gap-1.5">
              <FileBarChart2 className="w-3.5 h-3.5 text-[var(--accent)]" />
              {label}
            </div>
            <Button size="sm" onClick={() => genMut.mutate(rtype)} disabled={genMut.isPending}>
              Generate & Save
            </Button>
          </Card>
        ))}
      </div>

      <Card className="p-4">
        <DataTable
          data={reports}
          pageSize={10}
          columns={[
            { key: "title", header: "Report Title", render: (r: any) => <span className="font-medium">{r.title}</span> },
            { key: "type", header: "Format", render: (r: any) => <Badge variant="accent">{r.report_type}</Badge> },
            { key: "size", header: "Size", render: (r: any) => <span className="font-mono">{r.file_size_bytes} B</span> },
            { key: "ts", header: "Created", render: (r: any) => <span className="font-mono text-[11px]">{new Date(r.created_at).toLocaleString()}</span> },
            {
              key: "dl",
              header: "Download",
              render: (r: any) => (
                <Button size="sm" variant="secondary" onClick={() => downloadAuthorizedFile(`/reports/${r.id}/download`, r.title)}>
                  <Download className="w-3.5 h-3.5" /> Download
                </Button>
              ),
            },
          ]}
        />
      </Card>
    </div>
  );
}

export function AuditLogsPage() {
  const [actionFilter, setActionFilter] = useState("");
  const { data: logs = [] } = useQuery<any[]>({
    queryKey: ["audit-logs", actionFilter],
    queryFn: () => apiRequest(`/audit${actionFilter ? `?action=${encodeURIComponent(actionFilter)}` : ""}`),
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Immutable Governance & System Audit Trail"
        subtitle="Traceable log of authentication, dataset uploads, TCN training, drift events, QR pairing, approvals, deployments, and rollbacks."
        actions={
          <input
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
            placeholder="Filter action (e.g. governance)..."
            className="px-2.5 py-1 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
          />
        }
      />

      <Card className="p-4">
        <DataTable
          data={logs}
          pageSize={15}
          searchPlaceholder="Search actor, action, or target..."
          searchFilter={(l, q) =>
            (l.actor_email || "").toLowerCase().includes(q) ||
            l.action.toLowerCase().includes(q) ||
            (l.target_type || "").toLowerCase().includes(q)
          }
          columns={[
            { key: "ts", header: "Timestamp", render: (l: any) => <span className="font-mono text-[11px]">{new Date(l.created_at).toLocaleString()}</span> },
            { key: "actor", header: "Actor", render: (l: any) => <span className="font-mono text-[11px]">{l.actor_email || "system"}</span> },
            { key: "role", header: "Role", render: (l: any) => <Badge>{l.actor_role || "system"}</Badge> },
            { key: "act", header: "Action", render: (l: any) => <span className="font-mono font-medium">{l.action}</span> },
            { key: "tgt", header: "Target", render: (l: any) => <span className="font-mono text-[11px]">{l.target_type}:{l.target_id || "—"}</span> },
            { key: "det", header: "Details", render: (l: any) => <span className="font-mono text-[10px] text-[var(--text-muted)]">{JSON.stringify(l.details)}</span> },
          ]}
        />
      </Card>
    </div>
  );
}

export function UsersPage() {
  const { addToast } = useAppStore();
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState("viewer");
  const [password, setPassword] = useState("");
  const [department, setDepartment] = useState("");

  const { data: users = [] } = useQuery<any[]>({
    queryKey: ["users"],
    queryFn: () => apiRequest("/users"),
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiRequest("/users", {
        method: "POST",
        body: JSON.stringify({ email, full_name: fullName, role, password, department }),
      }),
    onSuccess: () => {
      addToast({ title: "User created", variant: "success" });
      qc.invalidateQueries({ queryKey: ["users"] });
      setEmail("");
      setFullName("");
      setPassword("");
    },
    onError: (e: any) => addToast({ title: "Creation failed", description: e.message, variant: "error" }),
  });

  const toggleActiveMut = useMutation({
    mutationFn: (u: any) =>
      apiRequest(`/users/${u.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !u.is_active }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
  });

  return (
    <div className="space-y-5">
      <PageHeader title="Team & Role Access Management" subtitle="Administrator-managed user provisioning and RBAC assignments." />

      <Card className="p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider mb-3 flex items-center gap-1.5">
          <UserPlus className="w-3.5 h-3.5 text-[var(--accent)]" /> Provision New User
        </h3>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5 items-end text-xs"
        >
          <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" className="px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)]" />
          <input required value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Full Name" className="px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)]" />
          <select value={role} onChange={(e) => setRole(e.target.value)} className="px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)]">
            <option value="admin">admin</option>
            <option value="ml_engineer">ml_engineer</option>
            <option value="reviewer">reviewer</option>
            <option value="device_operator">device_operator</option>
            <option value="viewer">viewer</option>
          </select>
          <input required type="password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password (min 8)" className="px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)]" />
          <input value={department} onChange={(e) => setDepartment(e.target.value)} placeholder="Department" className="px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)]" />
          <Button type="submit" disabled={createMut.isPending}>Create User</Button>
        </form>
      </Card>

      <Card className="p-4">
        <DataTable
          data={users}
          pageSize={10}
          columns={[
            { key: "name", header: "Name", render: (u: any) => <span className="font-medium">{u.full_name}</span> },
            { key: "email", header: "Email", render: (u: any) => <span className="font-mono">{u.email}</span> },
            { key: "role", header: "Role", render: (u: any) => <Badge variant="accent">{u.role}</Badge> },
            { key: "dept", header: "Department", render: (u: any) => <span>{u.department || "—"}</span> },
            { key: "st", header: "Active", render: (u: any) => <StatusBadge status={u.is_active ? "ok" : "disabled"} /> },
            {
              key: "act",
              header: "Toggle",
              render: (u: any) => (
                <Button size="sm" variant="secondary" onClick={() => toggleActiveMut.mutate(u)}>
                  {u.is_active ? "Disable" : "Enable"}
                </Button>
              ),
            },
          ]}
        />
      </Card>
    </div>
  );
}

export function SettingsPage() {
  const { user, addToast } = useAppStore();
  const qc = useQueryClient();

  const { data: settingsData } = useQuery<any>({
    queryKey: ["system-settings"],
    queryFn: () => apiRequest("/settings"),
  });

  const [replayCap, setReplayCap] = useState("500");
  const [maxMae, setMaxMae] = useState("2.5");
  const [maxLatency, setMaxLatency] = useState("50");

  React.useEffect(() => {
    if (settingsData) {
      if (settingsData.replay_capacity?.value?.capacity) setReplayCap(String(settingsData.replay_capacity.value.capacity));
      if (settingsData.governance_gates?.value?.max_mae) setMaxMae(String(settingsData.governance_gates.value.max_mae));
      if (settingsData.governance_gates?.value?.max_latency_ms) setMaxLatency(String(settingsData.governance_gates.value.max_latency_ms));
    }
  }, [settingsData]);

  const saveMut = useMutation({
    mutationFn: () =>
      apiRequest("/settings", {
        method: "PATCH",
        body: JSON.stringify({
          settings: {
            replay_capacity: {
              ...(settingsData?.replay_capacity?.value || {}),
              capacity: Number(replayCap),
            },
            governance_gates: {
              ...(settingsData?.governance_gates?.value || {}),
              max_mae: Number(maxMae),
              max_latency_ms: Number(maxLatency),
            },
          },
        }),
      }),
    onSuccess: () => {
      addToast({ title: "System settings updated", variant: "success" });
      qc.invalidateQueries({ queryKey: ["system-settings"] });
    },
    onError: (e: any) => addToast({ title: "Update failed", description: e.message, variant: "error" }),
  });

  const isAdmin = user?.role === "admin";

  return (
    <div className="space-y-5 max-w-4xl">
      <PageHeader title="System Configuration & Governance Thresholds" subtitle="Non-sensitive operational settings for replay buffer, governance gates, MQTT, and simulator defaults." />

      <Card className="p-5 space-y-4 text-xs">
        <div className="flex items-center gap-2 font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
          <Settings className="w-4 h-4 text-[var(--accent)]" /> Editable Operational Parameters
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Replay Buffer Capacity</label>
            <input
              type="number"
              value={replayCap}
              onChange={(e) => setReplayCap(e.target.value)}
              disabled={!isAdmin}
              className="w-full px-2.5 py-1.5 font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            />
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Governance Gate Max MAE</label>
            <input
              type="number"
              step="0.1"
              value={maxMae}
              onChange={(e) => setMaxMae(e.target.value)}
              disabled={!isAdmin}
              className="w-full px-2.5 py-1.5 font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            />
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Governance Max Latency (ms)</label>
            <input
              type="number"
              value={maxLatency}
              onChange={(e) => setMaxLatency(e.target.value)}
              disabled={!isAdmin}
              className="w-full px-2.5 py-1.5 font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            />
          </div>
        </div>
        {isAdmin && (
          <Button onClick={() => saveMut.mutate()} disabled={saveMut.isPending}>
            Save Settings
          </Button>
        )}
      </Card>

      <Card className="p-5 space-y-2 text-xs">
        <h3 className="font-semibold uppercase tracking-wider text-[var(--text-secondary)]">Current Configuration Snapshot</h3>
        <pre className="font-mono p-3 rounded bg-[var(--bg-subtle)] overflow-x-auto">
          {JSON.stringify(settingsData || {}, null, 2)}
        </pre>
      </Card>
    </div>
  );
}
