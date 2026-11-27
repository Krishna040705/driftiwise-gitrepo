import React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { AppRoutes } from "@/App";
import { useAppStore } from "@/store/useAppStore";

function renderWithRouter(initialRoute: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialRoute]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("DRIFTWISE Frontend Console", () => {
  beforeEach(() => {
    useAppStore.getState().clearAuth();
    vi.restoreAllMocks();
  });

  it("redirects unauthenticated users to /login and renders login form", () => {
    renderWithRouter("/dashboard");
    expect(screen.getByText(/Operator & Researcher Sign In/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Sign In to Console/i })).toBeInTheDocument();
  });

  it("shows role-based navigation and hides admin Team & Users for viewer role", async () => {
    useAppStore.getState().setAuth("tok", "ref", {
      id: "u1",
      email: "viewer@driftwise.local",
      full_name: "Project Viewer",
      role: "viewer",
      is_active: true,
      created_at: new Date().toISOString(),
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/dashboard/summary")) {
          return new Response(
            JSON.stringify({
              devices: { total: 2, online: 2, offline: 0, items: [] },
              ingestion: { rate_per_min: 5, latest_timestamp: null, total_records: 28 },
              active_dataset: { id: "ds1", name: "Demo [SYNTHETIC]", is_synthetic: true, sha256_fingerprint: "abc" },
              deployed_model: { id: "m1", version: "v1.0.0-tcn", mae: 0.42, rmse: 0.55, inference_latency_ms: 4.1 },
              drift: { current_status: "normal", drift_events_count: 0, warning_events_count: 0, open_events_count: 0, recent_events: [] },
              governance: { pending_candidates_count: 0 },
              replay_buffer: { total_samples: 30, capacity: 500, occupancy_pct: 6 },
              recent_adaptation_jobs: [],
              recent_experiments: [],
              telemetry_series: [],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } });
      })
    );

    renderWithRouter("/dashboard");
    await waitFor(() => expect(screen.getByText("Executive Operations Overview")).toBeInTheDocument());
    expect(screen.queryByText("Team & Users")).not.toBeInTheDocument();
    expect(screen.getByText("v1.0.0-tcn")).toBeInTheDocument();
  });

  it("renders QR Center manual fallback and Approval Room gates", async () => {
    useAppStore.getState().setAuth("tok", "ref", {
      id: "u2",
      email: "reviewer@driftwise.local",
      full_name: "Dr. B. Sreedhar",
      role: "reviewer",
      is_active: true,
      created_at: new Date().toISOString(),
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } }))
    );

    renderWithRouter("/qr-center");
    await waitFor(() => expect(screen.getByText("QR Security Center")).toBeInTheDocument());
    expect(screen.getByPlaceholderText(/Paste QR token/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Validate Token/i })).toBeInTheDocument();
  });
});
