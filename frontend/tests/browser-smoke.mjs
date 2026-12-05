// Real loopback-only browser exercise with an ephemeral credential and synthetic data.
import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdtempSync, mkdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { createServer } from "node:net";
import { dirname, join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as sleep } from "node:timers/promises";
import { chromium } from "playwright";

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const root = resolve(frontend, "..");
async function requireFreePort(port) {
  await new Promise((resolvePort, reject) => {
    const probe = createServer();
    probe.once("error", () => reject(Error(`Local port ${port} is unavailable`)));
    probe.listen(port, "127.0.0.1", () => probe.close(resolvePort));
  });
}
await Promise.all([requireFreePort(8000), requireFreePort(5173)]);
const temp = mkdtempSync(join(tmpdir(), "voiceguard-browser-"));
const token = randomBytes(32).toString("base64url");
const environment = {
  ...process.env,
  VOICEGUARD_ENVIRONMENT: "development",
  VOICEGUARD_DEMO_MODE: "1",
  VOICEGUARD_API_CREDENTIALS: JSON.stringify([
    { token, tenant: "tenant_demo", principal: "browser_demo", role: "admin" },
  ]),
  VOICEGUARD_DB_PATH: join(temp, "browser.sqlite3"),
};
const py = join(root, ".venv", "Scripts", "python.exe");
const backend = spawn(
  py,
  [
    "-m",
    "uvicorn",
    "examples.api_server:create_local_app",
    "--factory",
    "--host",
    "127.0.0.1",
    "--port",
    "8000",
    "--no-access-log",
  ],
  { cwd: root, env: environment, stdio: "ignore", windowsHide: true },
);
const vite = spawn(
  process.execPath,
  [
    join(frontend, "node_modules", "vite", "bin", "vite.js"),
    "--host",
    "127.0.0.1",
    "--port",
    "5173",
    "--strictPort",
  ],
  { cwd: frontend, stdio: "ignore", windowsHide: true },
);
let browser;
async function ready(url, child) {
  for (let i = 0; i < 150; i++) {
    if (child.exitCode !== null)
      throw Error(`Local service exited (${child.exitCode})`);
    try {
      if ((await fetch(url)).ok) return;
    } catch {}
    await sleep(200);
  }
  throw Error(`Service unavailable at ${url}`);
}
async function stop(child) {
  if (child.exitCode !== null) return;
  if (process.platform === "win32")
    spawnSync("taskkill.exe", ["/PID", String(child.pid), "/T", "/F"], {
      stdio: "ignore",
      windowsHide: true,
    });
  else child.kill("SIGTERM");
}
try {
  await Promise.all([
    ready("http://127.0.0.1:8000/health/ready", backend),
    ready("http://127.0.0.1:5173/", vite),
  ]);
  const chrome =
    process.env.VOICEGUARD_BROWSER_PATH ||
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
  browser = await chromium.launch({
    headless: true,
    executablePath: chrome,
    args: ["--no-first-run"],
  });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
    deviceScaleFactor: 1,
  });
  const failures = [];
  page.on("pageerror", (e) => failures.push(e.message));
  await page.goto("http://127.0.0.1:5173/", { waitUntil: "networkidle" });
  await page.getByLabel("Bearer credential").fill("invalid-local-token");
  await page.getByRole("button", { name: "Continue to workspace" }).click();
  await page
    .getByText("Your credential was rejected.", { exact: false })
    .waitFor();
  await page.getByLabel("Bearer credential").fill(token);
  await page.getByRole("button", { name: "Continue to workspace" }).click();
  await page.getByText("Your safety operations, at a glance.").waitFor();
  await page.getByText("SYSTEM ONLINE").waitFor();
  await page.getByRole("button", { name: "Collapse navigation" }).click();
  await page.getByRole("button", { name: "Expand navigation" }).click();
  await page.getByRole("button", { name: "Workload lab" }).click();
  const run = page.getByRole("button", { name: "Run synthetic workload" });
  await run.waitFor();
  await page.getByLabel("Number of calls").fill("1");
  for (const [scenario, verdict] of [
    ["baseline", "Compliant"],
    ["consent_revoked", "Violation"],
    ["threatening", "Review required"],
  ]) {
    await page.getByLabel("Scenario override").selectOption(scenario);
    await run.click();
    await page.getByText(verdict, { exact: true }).waitFor({ timeout: 15000 });
    await page.getByRole("button", { name: "View report" }).click();
    await page.getByRole("dialog", { name: "Audit details" }).waitFor();
    if (scenario === "baseline")
      await page.getByText("VERIFIED NO SPEECH").waitFor();
    if (scenario === "threatening") {
      await page.getByRole("button", { name: "Record decision" }).click();
      await page.getByText("Review decision recorded").waitFor();
      await page.getByText(/by browser_demo/).waitFor();
    }
    await page.getByRole("button", { name: "Close report" }).click();
    console.log(`scenario ${scenario}: ${verdict}; report inspected`);
  }
  await page.getByRole("button", { name: "Review center" }).click();
  await page.getByText("Review queue", { exact: true }).waitFor();
  await page.locator("tbody").getByText("Review required", { exact: true }).first().waitFor();
  await page.locator("tbody button").first().click();
  await page.getByText(/by browser_demo/).waitFor();
  await page.getByRole("button", { name: "Close report" }).click();
  await page.getByRole("button", { name: "Call explorer" }).click();
  await page.getByLabel("Verdict filter").selectOption("VIOLATION");
  await page.locator("tbody").getByText("Violation", { exact: true }).first().waitFor();
  await page.getByRole("button", { name: "Violations", exact: true }).click();
  await page.getByText("CONSENT-002").first().waitFor();
  await page.getByRole("button", { name: "Policy explorer" }).click();
  await page.getByText("Speech coverage", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Performance" }).click();
  await page.getByText("100,000", { exact: true }).first().waitFor();
  await page.getByText(/includes host sleep/).waitFor();
  await page.getByText("Review decision recorded").waitFor({ state: "hidden" });
  mkdirSync(join(root, "docs", "screenshots"), { recursive: true });
  await page.screenshot({
    path: join(root, "docs", "screenshots", "dashboard-performance.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "System health" }).click();
  await page.getByText("Service status").waitFor();
  await page.getByRole("button", { name: "Overview", exact: true }).click();
  await page.getByText("3", { exact: true }).first().waitFor();
  await page.getByText("Review decision recorded").waitFor({ state: "hidden" });
  await page.screenshot({
    path: join(root, "docs", "screenshots", "dashboard-overview.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("button", { name: "Workload lab" }).click();
  await page.getByText("Configure workload").waitFor();
  await page.waitForFunction(() => document.querySelector('.sidebar').getBoundingClientRect().right <= 1);
  await page.screenshot({
    path: join(root, "docs", "screenshots", "dashboard-mobile.png"),
    fullPage: true,
  });
  if (failures.length) throw Error(`Browser errors: ${failures.join("; ")}`);
  console.log(
    "Browser smoke: authentication, overview, three synthetic outcomes, report, review, filters, violations, policy, benchmarks, health and mobile navigation passed.",
  );
} finally {
  if (browser) await browser.close();
  await stop(vite);
  await stop(backend);
  await sleep(500);
  if (
    resolve(temp).startsWith(resolve(tmpdir()) + sep) &&
    temp.split(sep).at(-1).startsWith("voiceguard-browser-")
  )
    rmSync(temp, { recursive: true, force: true });
}
