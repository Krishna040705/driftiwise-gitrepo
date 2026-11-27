import React, { useState } from "react";
import { KeyRound, User as UserIcon } from "lucide-react";
import { apiRequest } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import { Badge, Button, Card, PageHeader } from "@/components/ui/Primitives";

export function ProfilePage() {
  const { user, addToast } = useAppStore();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [saving, setSaving] = useState(false);

  const handleReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      addToast({ title: "Password updated successfully", variant: "success" });
      setCurrentPassword("");
      setNewPassword("");
    } catch (err: any) {
      addToast({ title: "Password update failed", description: err.message, variant: "error" });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-5 max-w-3xl">
      <PageHeader title="Account & Security Profile" subtitle="Manage your identity, role permissions, and password." />
      <Card className="p-5 space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <UserIcon className="w-4 h-4 text-[var(--accent)]" />
          <span>Identity Details</span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div>
            <div className="text-[var(--text-muted)]">Full Name</div>
            <div className="font-medium mt-0.5">{user?.full_name}</div>
          </div>
          <div>
            <div className="text-[var(--text-muted)]">Email</div>
            <div className="font-mono mt-0.5">{user?.email}</div>
          </div>
          <div>
            <div className="text-[var(--text-muted)]">Assigned Role</div>
            <div className="mt-0.5">
              <Badge variant="accent">{user?.role_label || user?.role}</Badge>
            </div>
          </div>
          <div>
            <div className="text-[var(--text-muted)]">Department</div>
            <div className="mt-0.5">{user?.department || "Not specified"}</div>
          </div>
        </div>
      </Card>

      <Card className="p-5">
        <div className="flex items-center gap-2 text-sm font-semibold pb-3 border-b border-[var(--border-default)]">
          <KeyRound className="w-4 h-4 text-[var(--accent)]" />
          <span>Change Password</span>
        </div>
        <form onSubmit={handleReset} className="space-y-3 mt-4 max-w-sm">
          <div>
            <label className="block text-xs text-[var(--text-secondary)] mb-1">Current Password</label>
            <input
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              className="w-full px-3 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            />
          </div>
          <div>
            <label className="block text-xs text-[var(--text-secondary)] mb-1">New Password (min 8 chars)</label>
            <input
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full px-3 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            />
          </div>
          <Button type="submit" disabled={saving}>
            {saving ? "Updating..." : "Update Password"}
          </Button>
        </form>
      </Card>
    </div>
  );
}
