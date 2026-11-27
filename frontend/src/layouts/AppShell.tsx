import React, { useEffect, useMemo, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  Archive,
  Bell,
  Boxes,
  ChevronRight,
  Cpu,
  Database,
  FileBarChart2,
  FlaskConical,
  GitBranch,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  QrCode,
  Radio,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  Sliders,
  Sun,
  Terminal,
  User as UserIcon,
  Users,
  X,
} from "lucide-react";

import { apiRequest } from "@/services/api";
import { useAppStore } from "@/store/useAppStore";
import { Badge, ToastContainer, cn } from "@/components/ui/Primitives";
import type { Device, DriftEvent, UserRole } from "@/types";

interface NavItem {
  label: string;
  path: string;
  icon: React.ComponentType<{ className?: string }>;
  roles?: UserRole[];
}

interface NavGroup {
  heading: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    heading: "WORKSPACE",
    items: [
      { label: "Overview", path: "/dashboard", icon: LayoutDashboard },
      { label: "Devices", path: "/devices", icon: Cpu },
      { label: "Telemetry", path: "/telemetry", icon: Radio },
      { label: "Datasets", path: "/datasets", icon: Database },
    ],
  },
  {
    heading: "INTELLIGENCE",
    items: [
      { label: "Model Studio", path: "/model-studio", icon: Sliders },
      { label: "Drift Monitor", path: "/drift-monitor", icon: Activity },
      { label: "Simulation Lab", path: "/simulator", icon: Terminal },
      { label: "Replay Buffer", path: "/replay-buffer", icon: Archive },
      { label: "Adaptation Jobs", path: "/adaptation", icon: RefreshCw },
    ],
  },
  {
    heading: "GOVERNANCE",
    items: [
      { label: "Model Registry", path: "/model-registry", icon: Boxes },
      { label: "Approval Room", path: "/governance/approval-room", icon: ShieldCheck },
      { label: "Edge Deployment", path: "/edge-export", icon: Cpu },
      { label: "QR Center", path: "/qr-center", icon: QrCode },
    ],
  },
  {
    heading: "RESEARCH",
    items: [
      { label: "Experiments", path: "/experiments", icon: FlaskConical },
      { label: "Reproducibility", path: "/experiments/reproducibility", icon: GitBranch },
      { label: "Reports & Evidence", path: "/reports", icon: FileBarChart2 },
    ],
  },
  {
    heading: "ADMINISTRATION",
    items: [
      { label: "Audit Logs", path: "/audit", icon: History },
      { label: "Team & Users", path: "/users", icon: Users, roles: ["admin"] },
      { label: "Settings", path: "/settings", icon: Settings },
    ],
  },
];

export function AppShell() {
  const {
    user,
    clearAuth,
    theme,
    toggleTheme,
    sidebarCollapsed,
    setSidebarCollapsed,
    selectedDeviceId,
    setSelectedDeviceId,
    commandOpen,
    setCommandOpen,
  } = useAppStore();

  const location = useLocation();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [cmdQuery, setCmdQuery] = useState("");

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
  }, [theme]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandOpen(!commandOpen);
      }
      if (e.key === "Escape") {
        setCommandOpen(false);
        setNotifOpen(false);
        setProfileOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [commandOpen, setCommandOpen]);

  const { data: devices = [] } = useQuery<Device[]>({
    queryKey: ["devices"],
    queryFn: () => apiRequest<Device[]>("/devices"),
    enabled: !!user,
    staleTime: 15_000,
  });

  const { data: openDrifts = [] } = useQuery<DriftEvent[]>({
    queryKey: ["drift-events-open"],
    queryFn: () => apiRequest<DriftEvent[]>("/drift/events?status=open"),
    enabled: !!user,
    refetchInterval: 15_000,
  });

  useEffect(() => {
    if (!selectedDeviceId && devices.length > 0) {
      setSelectedDeviceId(devices[0].id);
    }
  }, [devices, selectedDeviceId, setSelectedDeviceId]);

  const visibleGroups = useMemo(() => {
    return NAV_GROUPS.map((g) => ({
      ...g,
      items: g.items.filter((it) => !it.roles || (user && it.roles.includes(user.role))),
    })).filter((g) => g.items.length > 0);
  }, [user]);

  const flatItems = useMemo(() => visibleGroups.flatMap((g) => g.items), [visibleGroups]);

  const filteredCommands = useMemo(() => {
    const q = cmdQuery.toLowerCase().trim();
    if (!q) return flatItems;
    return flatItems.filter((i) => i.label.toLowerCase().includes(q) || i.path.toLowerCase().includes(q));
  }, [flatItems, cmdQuery]);

  const currentBreadcrumb = useMemo(() => {
    const segs = location.pathname.split("/").filter(Boolean);
    if (segs.length === 0) return ["Overview"];
    return segs.map((s) => s.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()));
  }, [location.pathname]);

  const handleLogout = async () => {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
    } catch {
      // ignore network error on logout
    }
    clearAuth();
    navigate("/login");
  };

  const sidebarContent = (
    <div className="flex flex-col h-full bg-[var(--bg-sidebar)] text-slate-200 select-none">
      <div className="h-12 px-3 flex items-center justify-between border-b border-slate-800/80">
        <Link to="/dashboard" className="flex items-center gap-2 min-w-0">
          <div className="w-6 h-6 rounded bg-indigo-500 flex items-center justify-center text-white font-mono text-xs font-bold shrink-0">
            DW
          </div>
          {!sidebarCollapsed && (
            <div className="truncate">
              <div className="text-xs font-semibold tracking-wider text-white">DRIFTWISE</div>
              <div className="text-[10px] text-slate-400 truncate">Edge Governance</div>
            </div>
          )}
        </Link>
        <button
          onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
          className="hidden lg:flex p-1 text-slate-400 hover:text-white rounded cursor-pointer"
          title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          {sidebarCollapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
        </button>
        <button
          onClick={() => setMobileOpen(false)}
          className="lg:hidden p-1 text-slate-400 hover:text-white"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 py-3 space-y-4">
        {visibleGroups.map((group) => (
          <div key={group.heading}>
            {!sidebarCollapsed && (
              <div className="px-2.5 mb-1 text-[10px] font-semibold tracking-widest text-slate-500">
                {group.heading}
              </div>
            )}
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const Icon = item.icon;
                const active =
                  location.pathname === item.path ||
                  (item.path !== "/dashboard" && location.pathname.startsWith(item.path + "/"));
                return (
                  <Link
                    key={item.path}
                    to={item.path}
                    onClick={() => setMobileOpen(false)}
                    title={sidebarCollapsed ? item.label : undefined}
                    className={cn(
                      "flex items-center gap-2.5 px-2.5 py-1.5 rounded text-xs transition-colors",
                      active
                        ? "bg-indigo-600/20 text-white font-medium border border-indigo-500/30"
                        : "text-slate-400 hover:text-slate-100 hover:bg-[var(--bg-sidebar-hover)] border border-transparent"
                    )}
                  >
                    <Icon className="w-3.5 h-3.5 shrink-0" />
                    {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      {!sidebarCollapsed && (
        <div className="p-3 border-t border-slate-800/80 text-[10px] text-slate-400 space-y-0.5">
          <div className="font-medium text-slate-300 truncate">KLEF · Cluster A Capstone</div>
          <div className="truncate">ESP32 Continual Intelligence</div>
        </div>
      )}
    </div>
  );

  return (
    <div className="min-h-screen flex bg-[var(--bg-app)] text-[var(--text-primary)]">
      {/* Desktop sidebar */}
      <aside
        className={cn(
          "hidden lg:block shrink-0 border-r border-[var(--border-default)] transition-all duration-150",
          sidebarCollapsed ? "w-14" : "w-56"
        )}
      >
        <div className="sticky top-0 h-screen">{sidebarContent}</div>
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="w-60 h-full">{sidebarContent}</div>
          <div className="flex-1 bg-black/50" onClick={() => setMobileOpen(false)} />
        </div>
      )}

      {/* Main area */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="h-12 sticky top-0 z-30 bg-[var(--bg-surface)] border-b border-[var(--border-default)] px-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-1.5 rounded border border-[var(--border-default)] text-[var(--text-secondary)]"
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-1 text-xs text-[var(--text-muted)] truncate">
              <span className="font-medium text-[var(--text-primary)]">DRIFTWISE</span>
              {currentBreadcrumb.map((b, i) => (
                <React.Fragment key={i}>
                  <ChevronRight className="w-3.5 h-3.5 shrink-0" />
                  <span className={cn("truncate", i === currentBreadcrumb.length - 1 && "text-[var(--text-primary)] font-medium")}>
                    {b}
                  </span>
                </React.Fragment>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2">
            {/* Command / search */}
            <button
              onClick={() => setCommandOpen(true)}
              className="hidden md:flex items-center gap-2 px-2.5 py-1 text-xs rounded border border-[var(--border-default)] bg-[var(--bg-subtle)] text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <Search className="w-3.5 h-3.5" />
              <span>Jump to...</span>
              <kbd className="font-mono text-[10px] px-1 py-0.5 bg-[var(--bg-surface)] border border-[var(--border-default)] rounded">
                Ctrl K
              </kbd>
            </button>

            {/* Global device selector */}
            <select
              value={selectedDeviceId || ""}
              onChange={(e) => setSelectedDeviceId(e.target.value || null)}
              aria-label="Global Device Selector"
              className="hidden sm:block max-w-[180px] text-xs px-2 py-1 rounded border border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-primary)] font-mono"
            >
              <option value="">All Devices</option>
              {devices.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.device_uid} {d.is_simulated ? "(SIM)" : "(HW)"}
                </option>
              ))}
            </select>

            {/* Notifications */}
            <div className="relative">
              <button
                onClick={() => setNotifOpen(!notifOpen)}
                className="relative p-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                aria-label="Notifications"
              >
                <Bell className="w-3.5 h-3.5" />
                {openDrifts.length > 0 && (
                  <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-[var(--danger)] text-white text-[10px] flex items-center justify-center font-mono">
                    {openDrifts.length}
                  </span>
                )}
              </button>
              {notifOpen && (
                <div className="absolute right-0 mt-1.5 w-80 bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-md shadow-lg p-3 z-50">
                  <div className="flex items-center justify-between pb-2 border-b border-[var(--border-default)]">
                    <span className="text-xs font-semibold">Open Drift & System Alerts</span>
                    <button onClick={() => setNotifOpen(false)} className="text-[var(--text-muted)] cursor-pointer">
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                  <div className="max-h-64 overflow-y-auto divide-y divide-[var(--border-default)]">
                    {openDrifts.length === 0 ? (
                      <div className="py-4 text-center text-xs text-[var(--text-muted)]">
                        No unacknowledged drift events.
                      </div>
                    ) : (
                      openDrifts.slice(0, 8).map((ev) => (
                        <Link
                          key={ev.id}
                          to={`/drift-events/${ev.id}`}
                          onClick={() => setNotifOpen(false)}
                          className="block py-2 hover:bg-[var(--bg-subtle)] px-1 rounded"
                        >
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-medium flex items-center gap-1 text-[var(--danger)]">
                              <AlertTriangle className="w-3 h-3" />
                              {ev.event_type.toUpperCase()}
                            </span>
                            {ev.is_simulated && <Badge variant="simulated">SIM</Badge>}
                          </div>
                          <div className="text-[11px] text-[var(--text-muted)] font-mono mt-0.5">
                            Err {ev.error_value} &gt; {ev.threshold_used}
                          </div>
                        </Link>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Theme toggle */}
            <button
              onClick={toggleTheme}
              className="p-1.5 rounded border border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
              aria-label="Toggle Theme"
              title="Toggle Light / Dark Theme"
            >
              {theme === "light" ? <Moon className="w-3.5 h-3.5" /> : <Sun className="w-3.5 h-3.5" />}
            </button>

            {/* User profile menu */}
            <div className="relative">
              <button
                onClick={() => setProfileOpen(!profileOpen)}
                className="flex items-center gap-2 px-2 py-1 rounded border border-[var(--border-default)] bg-[var(--bg-surface)] text-xs hover:bg-[var(--bg-subtle)] cursor-pointer"
              >
                <UserIcon className="w-3.5 h-3.5 text-[var(--accent)]" />
                <span className="hidden md:inline max-w-[120px] truncate font-medium">{user?.full_name}</span>
                <Badge variant="accent" className="hidden sm:inline-flex">
                  {user?.role}
                </Badge>
              </button>
              {profileOpen && (
                <div className="absolute right-0 mt-1.5 w-56 bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-md shadow-lg py-1 z-50">
                  <div className="px-3 py-2 border-b border-[var(--border-default)]">
                    <div className="text-xs font-medium truncate">{user?.full_name}</div>
                    <div className="text-[11px] text-[var(--text-muted)] truncate font-mono">{user?.email}</div>
                  </div>
                  <Link
                    to="/profile"
                    onClick={() => setProfileOpen(false)}
                    className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--bg-subtle)]"
                  >
                    <UserIcon className="w-3.5 h-3.5" /> Profile & Password
                  </Link>
                  <Link
                    to="/settings"
                    onClick={() => setProfileOpen(false)}
                    className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--bg-subtle)]"
                  >
                    <Settings className="w-3.5 h-3.5" /> System Settings
                  </Link>
                  <button
                    onClick={handleLogout}
                    className="w-full flex items-center gap-2 px-3 py-2 text-xs text-[var(--danger)] hover:bg-[var(--bg-subtle)] cursor-pointer text-left"
                  >
                    <LogOut className="w-3.5 h-3.5" /> Sign Out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6 max-w-[1600px] w-full mx-auto">
          <Outlet />
        </main>
      </div>

      {/* Command Palette */}
      {commandOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/50 flex items-start justify-center pt-20 p-4"
          onClick={() => setCommandOpen(false)}
        >
          <div
            className="w-full max-w-lg bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-md shadow-xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2 px-3 py-2.5 border-b border-[var(--border-default)]">
              <Search className="w-4 h-4 text-[var(--text-muted)]" />
              <input
                autoFocus
                value={cmdQuery}
                onChange={(e) => setCmdQuery(e.target.value)}
                placeholder="Navigate to module or route..."
                className="flex-1 text-xs bg-transparent focus:outline-none text-[var(--text-primary)]"
              />
            </div>
            <div className="max-h-72 overflow-y-auto divide-y divide-[var(--border-default)]">
              {filteredCommands.map((item) => {
                const Icon = item.icon;
                return (
                  <button
                    key={item.path}
                    onClick={() => {
                      navigate(item.path);
                      setCommandOpen(false);
                      setCmdQuery("");
                    }}
                    className="w-full flex items-center justify-between px-3 py-2 text-xs hover:bg-[var(--bg-subtle)] cursor-pointer text-left"
                  >
                    <span className="flex items-center gap-2 font-medium">
                      <Icon className="w-3.5 h-3.5 text-[var(--accent)]" />
                      {item.label}
                    </span>
                    <span className="font-mono text-[11px] text-[var(--text-muted)]">{item.path}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}

      <ToastContainer />
    </div>
  );
}
