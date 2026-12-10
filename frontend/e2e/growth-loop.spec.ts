import { expect, test, type Page } from "@playwright/test";

// End-to-end: the complete human-in-the-loop growth workflow through the UI.
// Requires a seeded backend (python -m app.seed) and a fresh-ish database.
const shots = process.env.E2E_SCREENSHOTS;
async function snap(page: Page, name: string) {
  if (shots) await page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });
}

test.beforeAll(async ({ request }) => {
  await request.put("/api/settings/autonomy", { data: { level: 1 } });
  await request.post("/api/settings/emergency-stop", { data: { active: false } });
});

test("every page renders without errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  for (const [path, heading] of [["/", "Overview"], ["/campaigns", "Campaigns"], ["/agents", "AI Agent Center"],
    ["/hypotheses", "Growth Hypotheses"], ["/experiments", "Experiment Hub"], ["/creative", "Creative Studio"],
    ["/knowledge", "Knowledge Center"], ["/settings", "Settings"]]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  }
  await expect(page.getByText("Synthetic demo data").first()).toBeVisible();
  expect(errors).toEqual([]);
});

test("analyze, hypothesize, approve, simulate, evaluate and learn", async ({ page }) => {
  // 1. Agents: run the analyst, then the strategist
  await page.goto("/agents");
  await page.getByRole("button", { name: "Run analysis" }).click();
  await expect(page.getByText(/Campaign Analyst finished/)).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Generate hypotheses" }).click();
  await expect(page.getByText(/Growth Strategist finished/)).toBeVisible({ timeout: 30_000 });
  await page.getByRole("row").nth(1).click();
  await expect(page.getByRole("dialog", { name: "Agent run detail" })).toBeVisible();
  await snap(page, "agents");
  await page.getByRole("button", { name: "Close" }).click();

  // 2. Hypotheses: inspect evidence, approve the top one
  await page.goto("/hypotheses");
  await page.getByRole("button", { name: "Evidence and validation plan" }).first().click();
  await expect(page.getByText("Evidence from the data").first()).toBeVisible();
  await snap(page, "hypotheses");
  await page.getByRole("button", { name: "Approve and create experiment" }).first().click();
  await expect(page.getByText("Approved. A draft experiment was created.")).toBeVisible();

  // 3. Experiment Hub at level 1: approval is blocked by the autonomy guard
  await page.goto("/experiments");
  await expect(page.getByText(/Autonomy is at level 1/)).toBeVisible();
  await page.getByRole("button", { name: "Approve experiment" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "does not allow execution" })).toBeVisible();

  // 4. Settings: switch to level 2
  await page.goto("/settings");
  await page.getByRole("radio", { name: /Level 2: Human approval/ }).click();
  await expect(page.getByText("Autonomy set to level 2")).toBeVisible();
  await snap(page, "settings");

  // 5. Edit the variant, approve, simulate, evaluate
  await page.goto("/experiments");
  const headline = page.getByLabel("headline").first();
  await headline.fill("Fresh creative for returning visitors");
  await page.getByRole("button", { name: "Save variant" }).click();
  await expect(page.getByText("Variant saved")).toBeVisible();
  await page.getByRole("button", { name: "Approve experiment" }).click();
  await expect(page.getByRole("button", { name: "Run simulation" })).toBeVisible();
  await page.getByRole("button", { name: "Run simulation" }).click();
  await expect(page.getByRole("button", { name: "Evaluate results" })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Evaluate results" }).click();
  await expect(page.getByText("Statistical evaluation")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Evaluator report")).toBeVisible();
  await snap(page, "experiments");

  // 6. The lesson is in the knowledge base
  await page.goto("/knowledge");
  await expect(page.getByText(/source: experiment/).first()).toBeVisible();
  await snap(page, "knowledge");
});

test("creative studio generates editable, checked copy", async ({ page }) => {
  await page.goto("/creative");
  await page.getByLabel("Must include (comma separated)").fill("free 14-day trial");
  await page.getByRole("button", { name: "Generate copy" }).click();
  await expect(page.getByText("Ad copy comparison")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Copy follows the brand voice rules")).toBeVisible();
  await page.getByLabel("Hooks 1").fill("Guaranteed results for every agency");
  await expect(page.getByText(/banned word "guaranteed"/)).toBeVisible();
  await snap(page, "creative");
});

test("campaign upload, filtering and comparison", async ({ page }) => {
  await page.goto("/campaigns");
  await page.getByLabel("Campaign CSV file").setInputFiles({ name: "bad.txt", mimeType: "text/plain", buffer: Buffer.from("x") });
  await expect(page.getByRole("alert").filter({ hasText: "Choose a .csv file" })).toBeVisible();
  const csv = "campaign_id,campaign_name,channel,date,impressions,clicks,spend,leads,conversions,revenue\n" +
    "E2E-1,E2E Test Campaign,meta,2026-11-01,1000,20,10,4,1,50\nE2E-1,E2E Test Campaign,meta,2026-11-02,1000,30,12,5,2,90\n";
  await page.getByLabel("Campaign CSV file").setInputFiles({ name: "e2e.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await expect(page.getByText("Imported 2 rows")).toBeVisible();
  await page.getByLabel("Search campaigns").fill("E2E");
  await expect(page.getByRole("link", { name: "E2E Test Campaign" })).toBeVisible();
  await page.getByLabel("Search campaigns").fill("");
  await page.getByLabel(/Compare Search - Brand Terms/).check();
  await page.getByLabel(/Compare TikTok - Awareness Push/).check();
  await expect(page.getByText("Campaign comparison")).toBeVisible();
  await snap(page, "campaigns");
  await page.getByLabel("Delete E2E Test Campaign").click();
  await page.getByRole("button", { name: "Delete campaign" }).click();
  await expect(page.getByText("Deleted E2E Test Campaign")).toBeVisible();
});
