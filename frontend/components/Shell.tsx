"use client";
import clsx from "clsx";
import {
  Bot, FlaskConical, Gauge, Lightbulb, Library, Megaphone, Menu, OctagonAlert, PenLine, Settings, X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import type { Autonomy } from "@/types";
import { SyntheticNote } from "./ui";

export const NAV = [
  { href: "/", label: "Overview", icon: Gauge },
  { href: "/campaigns", label: "Campaigns", icon: Megaphone },
  { href: "/agents", label: "AI Agent Center", icon: Bot },
  { href: "/hypotheses", label: "Growth Hypotheses", icon: Lightbulb },
  { href: "/experiments", label: "Experiment Hub", icon: FlaskConical },
  { href: "/creative", label: "Creative Studio", icon: PenLine },
  { href: "/knowledge", label: "Knowledge Center", icon: Library },
  { href: "/settings", label: "Settings", icon: Settings },
];

const LEVEL_NAME = { 1: "Suggest", 2: "Human approval", 3: "Controlled autonomy" } as const;

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const [autonomy, setAutonomy] = useState<Autonomy | null>(null);

  useEffect(() => {
    setOpen(false);
    api.autonomy().then(setAutonomy).catch(() => setAutonomy(null));
  }, [path]);

  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = href === "/" ? path === "/" : path.startsWith(href);
        return (
          <Link key={href} href={href} aria-current={active ? "page" : undefined}
            className={clsx("flex items-center gap-3 rounded-control px-3 py-2 text-sm",
              active ? "bg-panel-raised text-ink" : "text-ink-muted hover:bg-panel hover:text-ink")}>
            <Icon className={clsx("h-4 w-4", active && "text-signal")} aria-hidden />
            {label}
          </Link>
        );
      })}
    </nav>
  );

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[232px_1fr]">
      <aside className="hidden border-r border-line bg-navy-deep lg:flex lg:flex-col">
        <div className="sticky top-0 flex h-screen flex-col gap-6 p-4">
          <Brand />
          {nav}
          <div className="mt-auto space-y-2 text-xs text-ink-faint">
            <SyntheticNote />
            <p>Simulated execution only. No ad accounts are connected and no money is spent.</p>
          </div>
        </div>
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 bg-black/60 lg:hidden" onClick={() => setOpen(false)}>
          <aside className="h-full w-64 border-r border-line bg-navy-deep p-4" onClick={(e) => e.stopPropagation()}>
            <div className="mb-6 flex items-center justify-between"><Brand />
              <button onClick={() => setOpen(false)} aria-label="Close menu"><X className="h-5 w-5" /></button></div>
            {nav}
          </aside>
        </div>
      )}

      <div className="min-w-0">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-navy/90 px-4 backdrop-blur md:px-8">
          <button className="lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu"><Menu className="h-5 w-5" /></button>
          <div className="lg:hidden"><Brand compact /></div>
          <div className="ml-auto flex items-center gap-3 text-sm">
            {autonomy?.emergency_stop && (
              <Link href="/settings" className="flex items-center gap-1.5 rounded border border-bad/50 bg-bad/10 px-2 py-1 text-xs text-bad">
                <OctagonAlert className="h-3.5 w-3.5" aria-hidden /> Emergency stop active
              </Link>
            )}
            {autonomy && (
              <Link href="/settings" className="flex items-center gap-2 rounded border border-line px-2 py-1 text-xs text-ink-muted hover:text-ink"
                title={autonomy.level_descriptions[String(autonomy.level)]}>
                <span className="flex gap-0.5" aria-hidden>
                  {[1, 2, 3].map((l) => (
                    <span key={l} className={clsx("h-2.5 w-1.5 rounded-sm", l <= autonomy.level ? "bg-signal" : "bg-line-strong")} />
                  ))}
                </span>
                Level {autonomy.level}: {LEVEL_NAME[autonomy.level]}
              </Link>
            )}
            {autonomy && (
              <span className="hidden rounded border border-line px-2 py-1 text-xs text-ink-muted sm:inline">
                Model: {autonomy.llm_provider === "mock" ? "mock (no API key)" : autonomy.llm_model}
              </span>
            )}
          </div>
        </header>
        <main className="mx-auto max-w-[1280px] px-4 py-8 md:px-8">{children}</main>
      </div>
    </div>
  );
}

function Brand({ compact }: { compact?: boolean }) {
  return (
    <Link href="/" className="flex items-center gap-2.5">
      <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden>
        <circle cx="13" cy="13" r="10" fill="none" stroke="#27304A" strokeWidth="3" />
        <path d="M13 3a10 10 0 0 1 10 10" fill="none" stroke="#5B8CFF" strokeWidth="3" strokeLinecap="round" />
        <path d="M23 13a10 10 0 0 1-7 9.5" fill="none" stroke="#8B7CF6" strokeWidth="3" strokeLinecap="round" />
        <circle cx="13" cy="13" r="2.5" fill="#E6EAF2" />
      </svg>
      {!compact && <span className="font-semibold tracking-tight">GrowthPilot AI</span>}
    </Link>
  );
}
