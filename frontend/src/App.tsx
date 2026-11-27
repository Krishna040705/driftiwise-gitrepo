import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { useAppStore } from "@/store/useAppStore";
import { AppShell } from "@/layouts/AppShell";
import { LoginPage } from "@/pages/LoginPage";
import { ProfilePage } from "@/pages/ProfilePage";
import { DashboardPage } from "@/pages/DashboardPage";
import { DeviceDetailPage, DevicesPage } from "@/pages/DevicesPage";
import { TelemetryPage } from "@/pages/TelemetryPage";
import { DatasetDetailPage, DatasetsPage } from "@/pages/DatasetsPage";
import { ModelStudioPage } from "@/pages/ModelStudioPage";
import { DriftEventDetailPage, DriftMonitorPage } from "@/pages/DriftMonitorPage";
import { SimulatorLabPage } from "@/pages/SimulatorLabPage";
import { AdaptationJobsPage, ReplayBufferPage } from "@/pages/ReplayAdaptationPage";
import { ApprovalRoomPage, ModelDetailPage, ModelRegistryPage } from "@/pages/GovernancePages";
import { EdgeExportPage } from "@/pages/EdgeExportPage";
import { QRCenterPage } from "@/pages/QRCenterPage";
import { ExperimentDetailPage, ExperimentsPage } from "@/pages/ExperimentsPage";
import { AuditLogsPage, ReportsPage, SettingsPage, UsersPage } from "@/pages/ReportsAuditAdminPages";
import type { UserRole } from "@/types";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function ProtectedRoute({ children, roles }: { children: React.ReactNode; roles?: UserRole[] }) {
  const { accessToken, user } = useAppStore();
  if (!accessToken || !user) {
    return <Navigate to="/login" replace />;
  }
  if (roles && !roles.includes(user.role)) {
    return <Navigate to="/dashboard" replace />;
  }
  return <>{children}</>;
}

class ErrorBoundary extends React.Component<{ children: React.ReactNode }, { hasError: boolean; message: string }> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }
  static getDerivedStateFromError(error: Error) {
    return { hasError: true, message: error.message };
  }
  render() {
    if (this.state.hasError) {
      return (
        <div className="p-8 max-w-lg mx-auto text-center space-y-3">
          <h1 className="text-base font-semibold">Application Render Error</h1>
          <p className="text-xs text-[var(--text-muted)] font-mono">{this.state.message}</p>
          <button
            onClick={() => window.location.reload()}
            className="px-3 py-1.5 text-xs bg-indigo-600 text-white rounded"
          >
            Reload Console
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <ProtectedRoute>
            <AppShell />
          </ProtectedRoute>
        }
      >
        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/devices" element={<DevicesPage />} />
        <Route path="/devices/:id" element={<DeviceDetailPage />} />
        <Route path="/telemetry" element={<TelemetryPage />} />
        <Route path="/datasets" element={<DatasetsPage />} />
        <Route path="/datasets/:id" element={<DatasetDetailPage />} />
        <Route path="/model-studio" element={<ModelStudioPage />} />
        <Route path="/training-runs" element={<ModelStudioPage />} />
        <Route path="/drift-monitor" element={<DriftMonitorPage />} />
        <Route path="/drift-events/:id" element={<DriftEventDetailPage />} />
        <Route path="/simulator" element={<SimulatorLabPage />} />
        <Route path="/replay-buffer" element={<ReplayBufferPage />} />
        <Route path="/adaptation" element={<AdaptationJobsPage />} />
        <Route path="/model-registry" element={<ModelRegistryPage />} />
        <Route path="/models/:id" element={<ModelDetailPage />} />
        <Route path="/model-governance" element={<ApprovalRoomPage />} />
        <Route path="/governance/approval-room" element={<ApprovalRoomPage />} />
        <Route path="/edge-export" element={<EdgeExportPage />} />
        <Route path="/esp32" element={<EdgeExportPage />} />
        <Route path="/qr-center" element={<QRCenterPage />} />
        <Route path="/experiments" element={<ExperimentsPage />} />
        <Route path="/experiments/reproducibility" element={<ExperimentsPage />} />
        <Route path="/experiments/:id" element={<ExperimentDetailPage />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/audit" element={<AuditLogsPage />} />
        <Route
          path="/users"
          element={
            <ProtectedRoute roles={["admin"]}>
              <UsersPage />
            </ProtectedRoute>
          }
        />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/profile" element={<ProfilePage />} />
      </Route>
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
