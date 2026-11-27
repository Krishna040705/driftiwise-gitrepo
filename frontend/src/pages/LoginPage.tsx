import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ShieldCheck, Lock, Mail, AlertCircle } from "lucide-react";
import { apiRequest } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import { Button, Card } from "@/components/ui/Primitives";
import type { User } from "@/types";

export function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const { setAuth, addToast } = useAppStore();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const data = await apiRequest<{
        access_token: string;
        refresh_token: string;
        user: User;
      }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setAuth(data.access_token, data.refresh_token, data.user);
      addToast({ title: `Signed in as ${data.user.full_name}`, variant: "success" });
      navigate("/dashboard");
    } catch (err: any) {
      setError(err.message || "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[var(--bg-app)] p-4">
      <div className="w-full max-w-md space-y-5">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded bg-indigo-600 flex items-center justify-center text-white font-mono text-sm font-bold">
            DW
          </div>
          <div>
            <h1 className="text-base font-semibold tracking-tight text-[var(--text-primary)]">
              DRIFTWISE
            </h1>
            <p className="text-xs text-[var(--text-muted)]">
              Edge Intelligence & Model Governance Console
            </p>
          </div>
        </div>

        <Card className="p-6 shadow-sm">
          <div className="flex items-center gap-2 pb-4 border-b border-[var(--border-default)]">
            <ShieldCheck className="w-4 h-4 text-[var(--accent)]" />
            <h2 className="text-sm font-semibold">Operator & Researcher Sign In</h2>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4 mt-4">
            {error && (
              <div className="flex items-center gap-2 p-2.5 rounded bg-[var(--danger-soft)] border border-red-500/30 text-xs text-[var(--danger)]">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                Institutional / Account Email
              </label>
              <div className="relative">
                <Mail className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="user@driftwise.local"
                  className="w-full pl-9 pr-3 py-2 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)] focus:outline-none focus:border-[var(--accent)]"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                Password
              </label>
              <div className="relative">
                <Lock className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••••••"
                  className="w-full pl-9 pr-3 py-2 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)] focus:outline-none focus:border-[var(--accent)]"
                />
              </div>
            </div>

            <Button type="submit" className="w-full py-2" disabled={loading}>
              {loading ? "Authenticating..." : "Sign In to Console"}
            </Button>
          </form>

          <div className="mt-5 pt-4 border-t border-[var(--border-default)] text-[11px] text-[var(--text-muted)] space-y-1">
            <p className="font-medium text-[var(--text-secondary)]">
              Continual Multi-Sensor Edge Intelligence for ESP32 with Drift-Aware Model Governance
            </p>
            <p>KLEF · Department of Computer Science & Engineering · Cluster A</p>
            <p className="text-[10px]">
              Use your configured bootstrap administrator or assigned role credentials from your environment setup.
            </p>
          </div>
        </Card>
      </div>
    </div>
  );
}
