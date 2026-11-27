import React, { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { QRCodeSVG } from "qrcode.react";
import { Camera, CheckCircle2, QrCode, ShieldCheck, XCircle } from "lucide-react";

import { apiRequest } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  DataTable,
  PageHeader,
  StatusBadge,
} from "@/components/ui/Primitives";
import type { Device, ModelVersion } from "@/types";

export function QRCenterPage() {
  const { user, addToast } = useAppStore();
  const qc = useQueryClient();
  const [searchParams] = useSearchParams();

  const [selectedDeviceId, setSelectedDeviceId] = useState("");
  const [selectedModelId, setSelectedModelId] = useState("");
  const [activeQR, setActiveQR] = useState<any | null>(null);
  const [manualToken, setManualToken] = useState(searchParams.get("token") || "");
  const [validatedInfo, setValidatedInfo] = useState<any | null>(null);
  const [reviewReason, setReviewReason] = useState("");
  const [cameraActive, setCameraActive] = useState(false);
  const scannerRef = useRef<any>(null);

  const { data: devices = [] } = useQuery<Device[]>({
    queryKey: ["devices"],
    queryFn: () => apiRequest("/devices"),
  });
  const { data: models = [] } = useQuery<ModelVersion[]>({
    queryKey: ["models"],
    queryFn: () => apiRequest("/models"),
  });
  const { data: qrTokens = [] } = useQuery<any[]>({
    queryKey: ["qr-tokens"],
    queryFn: () => apiRequest("/qr/tokens"),
    refetchInterval: 10_000,
  });

  useEffect(() => {
    if (!selectedDeviceId && devices.length > 0) setSelectedDeviceId(devices[0].id);
  }, [devices.length]);

  useEffect(() => {
    if (!selectedModelId && models.length > 0) setSelectedModelId(models[0].id);
  }, [models.length]);

  const validateMut = useMutation({
    mutationFn: (tokenToCheck: string) =>
      apiRequest("/qr/validate", {
        method: "POST",
        body: JSON.stringify({ token: tokenToCheck }),
      }),
    onSuccess: (res: any) => {
      setValidatedInfo(res);
      addToast({ title: `Valid ${res.qr.purpose} token loaded`, variant: "success" });
    },
    onError: (e: any) => {
      setValidatedInfo(null);
      addToast({ title: "Token validation failed", description: e.message, variant: "error" });
    },
  });

  useEffect(() => {
    const urlToken = searchParams.get("token");
    if (urlToken) {
      setManualToken(urlToken);
      validateMut.mutate(urlToken);
    }
  }, [searchParams]);

  const createPairMut = useMutation({
    mutationFn: () =>
      apiRequest("/qr/device-pairing", {
        method: "POST",
        body: JSON.stringify({ device_id: selectedDeviceId, expires_minutes: 15 }),
      }),
    onSuccess: (res: any) => {
      setActiveQR(res);
      setManualToken(res.token);
      qc.invalidateQueries({ queryKey: ["qr-tokens"] });
      addToast({ title: "Single-use device pairing QR generated", variant: "success" });
    },
    onError: (e: any) => addToast({ title: "Failed to create QR", description: e.message, variant: "error" }),
  });

  const createReviewMut = useMutation({
    mutationFn: () =>
      apiRequest("/qr/model-review", {
        method: "POST",
        body: JSON.stringify({ model_version_id: selectedModelId, expires_minutes: 30 }),
      }),
    onSuccess: (res: any) => {
      setActiveQR(res);
      setManualToken(res.token);
      qc.invalidateQueries({ queryKey: ["qr-tokens"] });
      addToast({ title: "Signed model review QR generated", variant: "success" });
    },
    onError: (e: any) => addToast({ title: "Failed to create QR", description: e.message, variant: "error" }),
  });

  const consumeMut = useMutation({
    mutationFn: (args: { decision?: string }) =>
      apiRequest("/qr/consume", {
        method: "POST",
        body: JSON.stringify({
          token: manualToken.trim(),
          decision: args.decision || null,
          reason: reviewReason.trim() || null,
        }),
      }),
    onSuccess: (res: any) => {
      addToast({ title: `QR Action Completed: ${res.status}`, variant: "success" });
      setValidatedInfo(null);
      setReviewReason("");
      qc.invalidateQueries({ queryKey: ["qr-tokens"] });
      qc.invalidateQueries({ queryKey: ["devices"] });
      qc.invalidateQueries({ queryKey: ["registry"] });
    },
    onError: (e: any) => addToast({ title: "QR action rejected", description: e.message, variant: "error" }),
  });

  const startCameraScanner = async () => {
    setCameraActive(true);
    try {
      const { Html5Qrcode } = await import("html5-qrcode");
      const scanner = new Html5Qrcode("qr-camera-reader");
      scannerRef.current = scanner;
      await scanner.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: { width: 200, height: 200 } },
        (decodedText: string) => {
          let token = decodedText;
          try {
            const parsed = new URL(decodedText, window.location.origin);
            const t = parsed.searchParams.get("token");
            if (t) token = t;
          } catch {
            // raw token
          }
          setManualToken(token);
          validateMut.mutate(token);
          stopCameraScanner();
        },
        () => {}
      );
    } catch (err: any) {
      addToast({
        title: "Camera unavailable — use manual token fallback",
        description: err?.message || "Browser camera permission denied or no camera attached.",
        variant: "warning",
      });
      setCameraActive(false);
    }
  };

  const stopCameraScanner = async () => {
    if (scannerRef.current) {
      try {
        await scannerRef.current.stop();
      } catch {
        // ignore
      }
      scannerRef.current = null;
    }
    setCameraActive(false);
  };

  useEffect(() => {
    return () => {
      stopCameraScanner();
    };
  }, []);

  const canPairGen = user && ["admin", "device_operator"].includes(user.role);
  const canRevGen = user && ["admin", "ml_engineer"].includes(user.role);

  const qrValue = activeQR
    ? `${window.location.origin}${activeQR.pairing_url || activeQR.review_url}`
    : "";

  return (
    <div className="space-y-5">
      <PageHeader
        title="QR Security Center"
        subtitle="Short-lived, single-use cryptographic tokens for ESP32 device pairing and authenticated model governance reviews. No secrets embedded."
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Generators */}
        <Card className="p-4 space-y-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
            <QrCode className="w-3.5 h-3.5 text-[var(--accent)]" /> Generate QR Token
          </h3>

          <div className="space-y-2 text-xs pb-3 border-b border-[var(--border-default)]">
            <label className="block font-medium">1. Device Pairing QR (15m TTL)</label>
            <select
              value={selectedDeviceId}
              onChange={(e) => setSelectedDeviceId(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)] font-mono"
            >
              {devices.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.device_uid} ({d.pairing_status})
                </option>
              ))}
            </select>
            <Button size="sm" className="w-full" disabled={!canPairGen || createPairMut.isPending} onClick={() => createPairMut.mutate()}>
              Generate Device Pairing QR
            </Button>
          </div>

          <div className="space-y-2 text-xs">
            <label className="block font-medium">2. Candidate Model Review QR (30m TTL)</label>
            <select
              value={selectedModelId}
              onChange={(e) => setSelectedModelId(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)] font-mono"
            >
              {models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.version} [{m.status}]
                </option>
              ))}
            </select>
            <Button size="sm" variant="secondary" className="w-full" disabled={!canRevGen || createReviewMut.isPending} onClick={() => createReviewMut.mutate()}>
              Generate Model Review QR
            </Button>
          </div>

          {activeQR && (
            <div className="pt-3 border-t border-[var(--border-default)] flex flex-col items-center gap-2 text-center">
              <div className="p-3 bg-white rounded border border-slate-200">
                <QRCodeSVG value={qrValue} size={148} />
              </div>
              <Badge variant="accent">{activeQR.purpose}</Badge>
              <div className="text-[10px] font-mono break-all text-[var(--text-muted)]">{activeQR.token}</div>
              <div className="text-[11px] text-[var(--text-muted)]">
                Expires: {new Date(activeQR.expires_at).toLocaleTimeString()}
              </div>
            </div>
          )}
        </Card>

        {/* Scanner & Manual Fallback */}
        <Card className="p-4 lg:col-span-2 space-y-4">
          <div className="flex items-center justify-between border-b border-[var(--border-default)] pb-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-[var(--accent)]" /> Scan QR or Manual Token Fallback
            </h3>
            {!cameraActive ? (
              <Button size="sm" variant="secondary" onClick={startCameraScanner}>
                <Camera className="w-3.5 h-3.5" /> Start Camera Scan
              </Button>
            ) : (
              <Button size="sm" variant="danger" onClick={stopCameraScanner}>
                Stop Camera
              </Button>
            )}
          </div>

          <div id="qr-camera-reader" className={cameraActive ? "w-full max-w-sm mx-auto" : "hidden"} />

          <div className="flex gap-2">
            <input
              value={manualToken}
              onChange={(e) => setManualToken(e.target.value)}
              placeholder="Paste QR token or pairing/review token..."
              className="flex-1 px-3 py-1.5 text-xs font-mono rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
            />
            <Button size="sm" onClick={() => validateMut.mutate(manualToken)} disabled={!manualToken.trim()}>
              Validate Token
            </Button>
          </div>

          {validatedInfo && (
            <div className="p-4 rounded border border-[var(--border-default)] bg-[var(--bg-subtle)] space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold uppercase">Verified {validatedInfo.qr.purpose.replace("_", " ")}</span>
                <StatusBadge status={validatedInfo.qr.status} />
              </div>

              {validatedInfo.qr.purpose === "device_pairing" ? (
                <div className="space-y-2">
                  <div className="font-mono">
                    Device: {validatedInfo.target.device_uid} ({validatedInfo.target.name})
                  </div>
                  <Button size="sm" onClick={() => consumeMut.mutate({})} disabled={consumeMut.isPending}>
                    <CheckCircle2 className="w-3.5 h-3.5" /> Complete Device Pairing
                  </Button>
                </div>
              ) : (
                <div className="space-y-2.5">
                  <div className="font-mono">
                    Candidate: {validatedInfo.target.version} · MAE={validatedInfo.target.mae} · RMSE={validatedInfo.target.rmse}
                  </div>
                  <textarea
                    rows={2}
                    value={reviewReason}
                    onChange={(e) => setReviewReason(e.target.value)}
                    placeholder="Enter mandatory approval/rejection reason (min 5 chars)..."
                    className="w-full px-2.5 py-1.5 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-surface)]"
                  />
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      disabled={reviewReason.trim().length < 5 || consumeMut.isPending}
                      onClick={() => consumeMut.mutate({ decision: "approved" })}
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Approve Candidate
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      disabled={reviewReason.trim().length < 5 || consumeMut.isPending}
                      onClick={() => consumeMut.mutate({ decision: "rejected" })}
                    >
                      <XCircle className="w-3.5 h-3.5" /> Reject Candidate
                    </Button>
                  </div>
                </div>
              )}
            </div>
          )}

          <div>
            <h4 className="text-xs font-semibold text-[var(--text-secondary)] mb-2">Recent QR Token Audit</h4>
            <DataTable
              data={qrTokens}
              pageSize={6}
              columns={[
                { key: "purpose", header: "Purpose", render: (t: any) => <Badge variant="accent">{t.purpose}</Badge> },
                { key: "target", header: "Target", render: (t: any) => <span className="font-mono">{t.payload_meta?.device_uid || t.payload_meta?.model_version || t.target_id}</span> },
                { key: "st", header: "Status", render: (t: any) => <StatusBadge status={t.status} /> },
                { key: "exp", header: "Expires", render: (t: any) => <span className="font-mono text-[11px]">{new Date(t.expires_at).toLocaleTimeString()}</span> },
              ]}
            />
          </div>
        </Card>
      </div>
    </div>
  );
}
