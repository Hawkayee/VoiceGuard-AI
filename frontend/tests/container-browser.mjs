// Exercise the built container UI against its real same-origin API.
import { chromium } from "playwright";

const base = process.env.VOICEGUARD_SMOKE_URL;
const token = process.env.VOICEGUARD_SMOKE_TOKEN;
if (!base || !token) throw new Error("Smoke URL and credential required");
const chrome = process.env.VOICEGUARD_BROWSER_PATH || "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const browser = await chromium.launch({ headless: true, executablePath: chrome });
try {
  const page = await browser.newPage();
  await page.goto(base, { waitUntil: "networkidle" });
  await page.getByLabel("Bearer credential").fill(token);
  await page.getByRole("button", { name: "Continue to workspace" }).click();
  await page.getByText("Your safety operations, at a glance.").waitFor();
  await page.getByText("SYSTEM ONLINE").waitFor();
  console.log("Built container dashboard authenticated through same-origin API");
} finally {
  await browser.close();
}
