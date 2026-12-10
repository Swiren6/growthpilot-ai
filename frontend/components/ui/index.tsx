"use client";
import clsx from "clsx";
import { AlertTriangle, Inbox, Loader2, Sparkles } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { ApiError } from "@/lib/api";

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode;
  actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-2xl">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-base text-ink-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

/** Panels: "flat" for primary surfaces, "raised" for nested content. */
export function Panel({ title, action, children, className, tone = "flat", id }: {
  title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; tone?: "flat" | "raised" | "agent";
  id?: string;
}) {
  return (
    <section id={id} className={clsx(
      "rounded-panel border",
      tone === "flat" && "border-line bg-panel",
      tone === "raised" && "border-line bg-panel-raised",
      tone === "agent" && "border-agent/40 bg-panel",
      className,
    )}>
      {(title || action) && (
        <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-3">
          <h2 className="text-base font-medium">{title}</h2>
          {action}
        </div>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

type Variant = "primary" | "secondary" | "ghost" | "danger" | "agent";
export function Button({ variant = "secondary", loading, children, className, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; loading?: boolean }) {
  return (
    <button
      {...rest}
      disabled={rest.disabled || loading}
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-control px-3.5 py-2 text-sm font-medium transition-colors",
        "disabled:cursor-not-allowed disabled:opacity-50",
        variant === "primary" && "bg-signal text-white hover:bg-[#4a7af0]",
        variant === "agent" && "bg-agent text-white hover:bg-[#7a6ae8]",
        variant === "secondary" && "border border-line-strong bg-panel-raised text-ink hover:bg-panel-hover",
        variant === "ghost" && "text-ink-muted hover:bg-panel-hover hover:text-ink",
        variant === "danger" && "border border-bad/50 bg-bad/10 text-bad hover:bg-bad/20",
        className,
      )}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

const STATUS_TONE: Record<string, string> = {
  succeeded: "good", validated: "good", supported: "good", approved: "signal", evaluated: "good", completed: "signal",
  running: "agent", proposed: "neutral", draft: "neutral", pending: "warn", inconclusive: "warn",
  failed: "bad", rejected: "bad", invalidated: "bad", not_supported: "bad", cancelled: "neutral", denied: "bad",
  allowed: "neutral", executed: "signal", success: "good", failure: "bad", insight: "signal", feedback: "warn",
  recommendation: "agent", blocked: "bad", skipped: "neutral",
};
export function Badge({ children, tone }: { children: ReactNode; tone?: string }) {
  const t = tone ?? STATUS_TONE[String(children)] ?? "neutral";
  return (
    <span className={clsx(
      "inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-xs font-medium",
      t === "good" && "bg-good/15 text-good",
      t === "bad" && "bg-bad/15 text-bad",
      t === "warn" && "bg-warn/15 text-warn",
      t === "signal" && "bg-signal-soft text-signal",
      t === "agent" && "bg-agent-soft text-agent",
      t === "neutral" && "bg-line text-ink-muted",
    )}>
      {typeof children === "string" ? children.replace(/_/g, " ") : children}
    </span>
  );
}

/** Marks content written by an AI agent (violet is reserved for this). */
export function AgentMark({ label = "AI generated" }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-1 text-xs text-agent">
      <Sparkles className="h-3.5 w-3.5" aria-hidden /> {label}
    </span>
  );
}

export function SyntheticNote({ className }: { className?: string }) {
  return (
    <span className={clsx("inline-flex items-center gap-1.5 rounded border border-warn/40 px-2 py-0.5 text-xs text-warn",
      className)} title="All campaigns and outcomes in this demo are fictional.">
      Synthetic demo data
    </span>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx("animate-pulse rounded bg-panel-raised", className)} aria-hidden />;
}

export function LoadingBlock({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: ApiError | Error; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex items-start gap-3 rounded-panel border border-bad/40 bg-bad/5 p-4">
      <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-bad" aria-hidden />
      <div className="flex-1 text-sm">
        <p className="font-medium text-ink">{error.message}</p>
        {"code" in error && error.code === "network_error" && (
          <p className="mt-1 text-ink-muted">Start the stack with <code>docker compose up</code> and try again.</p>
        )}
      </div>
      {onRetry && <Button variant="ghost" onClick={onRetry}>Try again</Button>}
    </div>
  );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-10 text-center">
      <Inbox className="mb-3 h-8 w-8 text-ink-faint" aria-hidden />
      <p className="font-medium">{title}</p>
      {children && <p className="mt-1 max-w-md text-sm text-ink-muted">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="min-w-0">
      <p className="text-sm text-ink-muted">{label}</p>
      <p className="num mt-1 truncate text-xl font-semibold">{value}</p>
      {hint && <p className="mt-0.5 text-xs text-ink-faint">{hint}</p>}
    </div>
  );
}

export function Toast({ message, tone = "good", onClose }: { message: string; tone?: "good" | "bad";
  onClose: () => void }) {
  return (
    <div role="status" className={clsx("fixed bottom-5 right-5 z-50 flex max-w-md items-start gap-3 rounded-panel border px-4 py-3 text-sm shadow-lg",
      tone === "good" ? "border-good/40 bg-panel-raised" : "border-bad/40 bg-panel-raised")}>
      <span className={tone === "good" ? "text-good" : "text-bad"}>{tone === "good" ? "✓" : "!"}</span>
      <span className="line-clamp-3">{message}</span>
      <button className="ml-2 text-ink-faint hover:text-ink" onClick={onClose} aria-label="Dismiss">×</button>
    </div>
  );
}
