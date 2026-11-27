import React, { useMemo, useState } from "react";
import { AlertCircle, CheckCircle2, Info, Search, X, AlertTriangle, ChevronLeft, ChevronRight } from "lucide-react";
import { useAppStore } from "@/store/useAppStore";

export function cn(...classes: Array<string | false | null | undefined>) {
  return classes.filter(Boolean).join(" ");
}

type BadgeVariant = "neutral" | "healthy" | "warning" | "danger" | "info" | "accent" | "simulated";

export function Badge({
  children,
  variant = "neutral",
  className,
}: {
  children: React.ReactNode;
  variant?: BadgeVariant;
  className?: string;
}) {
  const styles: Record<BadgeVariant, string> = {
    neutral: "bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-[var(--border-default)]",
    healthy: "bg-[var(--healthy-soft)] text-[var(--healthy)] border-teal-500/25",
    warning: "bg-[var(--warning-soft)] text-[var(--warning)] border-amber-500/25",
    danger: "bg-[var(--danger-soft)] text-[var(--danger)] border-red-500/25",
    info: "bg-[var(--info-soft)] text-[var(--info)] border-blue-500/25",
    accent: "bg-[var(--accent-soft)] text-[var(--accent)] border-indigo-500/25",
    simulated: "bg-amber-500/10 text-amber-700 dark:text-amber-400 border-amber-500/30 font-mono uppercase tracking-wider",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-medium rounded border",
        styles[variant],
        className
      )}
    >
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status?: string | null }) {
  const s = (status || "unknown").toLowerCase();
  if (["online", "deployed", "approved", "completed", "paired", "normal", "ok", "passed"].includes(s)) {
    return <Badge variant="healthy">{status}</Badge>;
  }
  if (["warning", "pending_review", "candidate", "running", "acknowledged", "adapted"].includes(s)) {
    return <Badge variant="warning">{status}</Badge>;
  }
  if (["drift", "rejected", "failed", "offline", "expired", "rolled_back", "disabled"].includes(s)) {
    return <Badge variant="danger">{status}</Badge>;
  }
  return <Badge variant="neutral">{status || "unknown"}</Badge>;
}

export function Card({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-md",
        className
      )}
    >
      {children}
    </div>
  );
}

export function Button({
  children,
  variant = "primary",
  size = "md",
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "danger" | "ghost";
  size?: "sm" | "md";
}) {
  const vClass = {
    primary: "bg-[var(--accent)] hover:bg-[var(--accent-hover)] text-white border-transparent",
    secondary: "bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] text-[var(--text-primary)] border-[var(--border-default)]",
    danger: "bg-[var(--danger)] hover:opacity-90 text-white border-transparent",
    ghost: "bg-transparent hover:bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-transparent",
  }[variant];
  const sClass = size === "sm" ? "px-2.5 py-1 text-xs" : "px-3.5 py-1.5 text-xs";

  return (
    <button
      {...props}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 font-medium rounded border transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed",
        vClass,
        sClass,
        className
      )}
    >
      {children}
    </button>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-4 border-b border-[var(--border-default)]">
      <div>
        <h1 className="text-lg font-semibold tracking-tight text-[var(--text-primary)]">{title}</h1>
        {subtitle && <p className="text-xs text-[var(--text-muted)] mt-0.5">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function StatTile({
  label,
  value,
  meta,
  badge,
  mono = true,
}: {
  label: string;
  value: string | number;
  meta?: string;
  badge?: React.ReactNode;
  mono?: boolean;
}) {
  return (
    <Card className="p-3.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
          {label}
        </span>
        {badge}
      </div>
      <div className={cn("text-xl font-semibold mt-1.5 text-[var(--text-primary)]", mono && "font-mono")}>
        {value}
      </div>
      {meta && <div className="text-[11px] text-[var(--text-muted)] mt-1 truncate">{meta}</div>}
    </Card>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse bg-[var(--bg-subtle)] rounded", className)} />;
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="border border-dashed border-[var(--border-strong)] rounded-md p-8 text-center">
      <p className="text-sm font-medium text-[var(--text-primary)]">{title}</p>
      <p className="text-xs text-[var(--text-muted)] mt-1 max-w-md mx-auto">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="border border-red-500/30 bg-[var(--danger-soft)] rounded-md p-4 flex items-center justify-between gap-3">
      <div className="flex items-center gap-2.5 text-xs text-[var(--danger)]">
        <AlertCircle className="w-4 h-4 shrink-0" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  );
}

export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel = "Confirm",
  danger = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <Card className="w-full max-w-md p-5 shadow-lg">
        <h3 className="text-sm font-semibold text-[var(--text-primary)]">{title}</h3>
        <p className="text-xs text-[var(--text-secondary)] mt-2">{message}</p>
        <div className="flex justify-end gap-2 mt-5">
          <Button variant="secondary" onClick={onCancel}>
            Cancel
          </Button>
          <Button variant={danger ? "danger" : "primary"} onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </div>
      </Card>
    </div>
  );
}

export interface ColumnDef<T> {
  key: string;
  header: string;
  render: (row: T) => React.ReactNode;
  className?: string;
}

export function DataTable<T>({
  data,
  columns,
  searchPlaceholder = "Search...",
  searchFilter,
  pageSize = 10,
  emptyTitle = "No records found",
  emptyDescription = "Adjust filters or create a new item.",
  onRowClick,
}: {
  data: T[];
  columns: ColumnDef<T>[];
  searchPlaceholder?: string;
  searchFilter?: (row: T, query: string) => boolean;
  pageSize?: number;
  emptyTitle?: string;
  emptyDescription?: string;
  onRowClick?: (row: T) => void;
}) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);

  const filtered = useMemo(() => {
    if (!query.trim() || !searchFilter) return data;
    const q = query.toLowerCase().trim();
    return data.filter((r) => searchFilter(r, q));
  }, [data, query, searchFilter]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const pageRows = filtered.slice((safePage - 1) * pageSize, safePage * pageSize);

  return (
    <div className="space-y-2.5">
      {searchFilter && (
        <div className="flex items-center justify-between gap-2">
          <div className="relative w-full max-w-xs">
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
              placeholder={searchPlaceholder}
              className="w-full pl-8 pr-3 py-1.5 text-xs bg-[var(--bg-surface)] border border-[var(--border-default)] rounded text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)]"
            />
          </div>
          <span className="text-[11px] font-mono text-[var(--text-muted)]">
            {filtered.length} records
          </span>
        </div>
      )}

      {pageRows.length === 0 ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <div className="border border-[var(--border-default)] rounded-md overflow-x-auto bg-[var(--bg-surface)]">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)] bg-[var(--bg-subtle)]">
                {columns.map((c) => (
                  <th
                    key={c.key}
                    className={cn(
                      "px-3 py-2 text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)] whitespace-nowrap",
                      c.className
                    )}
                  >
                    {c.header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {pageRows.map((row, idx) => (
                <tr
                  key={idx}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  className={cn(
                    "text-xs text-[var(--text-primary)]",
                    onRowClick && "hover:bg-[var(--bg-subtle)] cursor-pointer"
                  )}
                >
                  {columns.map((c) => (
                    <td key={c.key} className={cn("px-3 py-2 align-middle", c.className)}>
                      {c.render(row)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {totalPages > 1 && (
        <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)]">
          <span>
            Page {safePage} of {totalPages}
          </span>
          <div className="flex items-center gap-1">
            <Button
              variant="secondary"
              size="sm"
              disabled={safePage <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              <ChevronLeft className="w-3.5 h-3.5" />
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={safePage >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              <ChevronRight className="w-3.5 h-3.5" />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

export function ToastContainer() {
  const { toasts, removeToast } = useAppStore();
  if (toasts.length === 0) return null;
  return (
    <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 w-80 max-w-[calc(100vw-2rem)]">
      {toasts.map((t) => {
        const icon =
          t.variant === "success" ? (
            <CheckCircle2 className="w-4 h-4 text-[var(--healthy)] shrink-0" />
          ) : t.variant === "error" ? (
            <AlertCircle className="w-4 h-4 text-[var(--danger)] shrink-0" />
          ) : t.variant === "warning" ? (
            <AlertTriangle className="w-4 h-4 text-[var(--warning)] shrink-0" />
          ) : (
            <Info className="w-4 h-4 text-[var(--info)] shrink-0" />
          );
        return (
          <Card key={t.id} className="p-3 shadow-md flex items-start gap-2.5">
            {icon}
            <div className="flex-1 min-w-0">
              <div className="text-xs font-medium text-[var(--text-primary)]">{t.title}</div>
              {t.description && (
                <div className="text-[11px] text-[var(--text-muted)] mt-0.5 break-words">{t.description}</div>
              )}
            </div>
            <button
              onClick={() => removeToast(t.id)}
              className="text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </Card>
        );
      })}
    </div>
  );
}
