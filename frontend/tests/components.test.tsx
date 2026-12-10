import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Badge, Button, EmptyState, ErrorState } from "@/components/ui";
import { checkCopy, DEFAULT_VOICE } from "@/dashboard/creative";
import { CiBar } from "@/dashboard/experiments";
import { ImpactRange } from "@/dashboard/hypotheses";
import { GrowthLoop } from "@/dashboard/overview";
import { ApiError } from "@/lib/api";
import type { Creative } from "@/types";

vi.mock("next/navigation", () => ({ usePathname: () => "/" }));

describe("UI primitives", () => {
  it("renders status badges with readable text", () => {
    render(<Badge>not_supported</Badge>);
    expect(screen.getByText("not supported")).toBeInTheDocument();
  });
  it("disables a loading button", () => {
    render(<Button loading>Save</Button>);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });
  it("shows an actionable error with retry", async () => {
    const retry = vi.fn();
    render(<ErrorState error={new ApiError(0, "network_error", "Can't reach the API.")} onRetry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("docker compose up");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
  });
  it("renders an empty state with an action", () => {
    render(<EmptyState title="No campaigns" action={<button>Upload</button>}>Upload a CSV.</EmptyState>);
    expect(screen.getByText("No campaigns")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload" })).toBeInTheDocument();
  });
});

describe("growth loop", () => {
  it("shows every stage and marks the next step", () => {
    const stages = ["data", "analyze", "hypothesize", "approve", "simulate", "evaluate", "learn"].map((k, i) => ({
      key: k, label: k, value: i, detail: "d", href: "/" }));
    render(<GrowthLoop stages={stages} nextKey="approve" />);
    expect(screen.getByRole("list", { name: "Growth loop" }).children).toHaveLength(7);
    expect(screen.getAllByLabelText("Next step")).toHaveLength(1);
    expect(screen.getByText(/feed the next analysis/)).toBeInTheDocument();
  });
});

describe("experiment and hypothesis visuals", () => {
  it("labels the confidence interval", () => {
    render(<CiBar low={-0.005} high={0.033} point={0.014} />);
    expect(screen.getByRole("img")).toHaveAccessibleName(/from -0.005 to 0.033/);
  });
  it("presents impact as an estimate range", () => {
    render(<ImpactRange low={8} high={30} />);
    expect(screen.getByText(/\+8% to \+30% \(estimate, not a forecast\)/)).toBeInTheDocument();
  });
});

describe("creative compliance (client mirror of server rules)", () => {
  const base: Creative = {
    hooks: ["a", "b", "c", "d", "e"], headlines: ["Short headline", "Another", "Third"], ctas: ["Start", "Go", "Try"],
    ad_copies: [{ headline: "h", body: "Includes a free trial", cta: "c" }, { headline: "h2", body: "b", cta: "c" }],
    landing_page: { headline: "h", subheadline: "s", bullets: ["1", "2", "3"], cta: "c" }, messaging_improvements: [],
  };
  it("passes clean copy", () => {
    expect(checkCopy(base, { ...DEFAULT_VOICE, must_include: ["free trial"] })).toEqual([]);
  });
  it("flags banned words, claims, long headlines and missing phrases", () => {
    const bad = { ...base, hooks: ["Guaranteed wins", "b", "c", "d", "#1 tool"],
      headlines: ["x".repeat(70), "b", "c"] };
    const issues = checkCopy(bad, { ...DEFAULT_VOICE, must_include: ["14-day trial"] });
    expect(issues.join("\n")).toMatch(/banned word "guaranteed"/);
    expect(issues.join("\n")).toMatch(/unverifiable claim \("#1"\)/);
    expect(issues.join("\n")).toMatch(/70 characters/);
    expect(issues.join("\n")).toMatch(/Missing the required phrase "14-day trial"/);
  });
});
