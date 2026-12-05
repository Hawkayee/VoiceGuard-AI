import test, { afterEach } from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";

const dom = new JSDOM("<!doctype html><html><body></body></html>", {
  url: "http://localhost/",
});
Object.defineProperty(globalThis, "window", {
  value: dom.window,
  configurable: true,
});
Object.defineProperty(globalThis, "document", {
  value: dom.window.document,
  configurable: true,
});
Object.defineProperty(globalThis, "navigator", {
  value: dom.window.navigator,
  configurable: true,
});
Object.defineProperty(globalThis, "HTMLElement", {
  value: dom.window.HTMLElement,
  configurable: true,
});
Object.defineProperty(globalThis, "SVGElement", {
  value: dom.window.SVGElement,
  configurable: true,
});
Object.defineProperty(globalThis, "ResizeObserver", {
  value: class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
  configurable: true,
});
const React = await import("react");
const { render, fireEvent, waitFor, cleanup } =
  await import("@testing-library/react");
const { App } = await import("../src/App");
const { ApiClient, ApiError } = await import("../src/api");
afterEach(() => cleanup());

const audit = {
  audit_id: "audit-123",
  call_id: "ref-call-123",
  status: "REVIEW_REQUIRED",
  policy_id: "policy",
  policy_version: "1.0.0",
  policy_fingerprint: "sha256:test",
  complete: true,
  speech_coverage: "VERIFIED_TRANSCRIPT",
  started_at: "2026-01-01T00:00:00Z",
  finished_at: "2026-01-01T00:01:00Z",
  audit_trail_ref: "trail",
  findings: [
    {
      rule_id: "SEM-ABUSE",
      event_id: "ref-event",
      evidence_event_ids: [],
      finding_type: "SEMANTIC_UNKNOWN",
      disposition: "REVIEW",
      severity: "high",
      error_code: "SEMANTIC_UNKNOWN",
    },
  ],
  policy_coverage: [],
  engine_errors: [],
};
const metrics = {
  persistent: {
    accepted_jobs: 1,
    completed_audits: 1,
    failed_jobs: 0,
    processing_jobs: 0,
    queue_depth: 0,
    retries: 0,
    verdicts: { REVIEW_REQUIRED: 1 },
    latency_seconds: { p50: 0.1, p95: 0.2, p99: 0.3 },
    recent_audits_per_second: 0,
    human_review_rate: 0,
  },
  process_local: { active_workers: 0 },
};
function setupFetch() {
  const calls: Array<{ path: string; init?: RequestInit }> = [];
  globalThis.fetch = async (url, init) => {
    const path = String(url);
    calls.push({ path, init });
    let value: unknown = {};
    if (path === "/v1/session")
      value = {
        tenant: "tenant_demo",
        principal: "operator",
        role: "admin",
        demo_enabled: true,
      };
    else if (path === "/health/ready") value = { status: "ready" };
    else if (path === "/metrics") value = metrics;
    else if (path.startsWith("/v1/audits?"))
      value = { items: [audit], next_offset: null };
    else if (path === "/v1/audits/audit-123") value = audit;
    else if (path === "/v1/audits/audit-123/evidence")
      value = { references: [] };
    else if (path === "/v1/audits/audit-123/reviews" && init?.method === "POST")
      value = { review_id: "review-1" };
    else if (path === "/v1/audits/audit-123/reviews")
      value = { reviews: [], next_offset: null };
    else if (path === "/v1/demo/options")
      value = {
        profiles: ["normal"],
        scenarios: ["baseline", "consent_revoked", "threatening"],
        max_count: 20,
      };
    else if (path === "/v1/demo/run")
      value = {
        requested: 1,
        accepted: 1,
        duplicates: 0,
        rejected: 0,
        backpressure: 0,
        job_ids: ["job-1"],
      };
    else if (path === "/v1/jobs/job-1")
      value = {
        job_id: "job-1",
        state: "COMPLETED",
        attempt: 1,
        audit_id: "audit-123",
      };
    else if (path === "/v1/benchmarks")
      value = {
        runs: {
          distinct_100k: {
            summary: { completed: 100000, dataset_sha256: "fixture" },
            database: {
              end_to_end_seconds: { p95: 0.131 },
              file_bytes: { database: 1000 },
            },
            rates_per_second: { completed_audits: 16.9 },
            configuration: {
              seed: 1,
              capacity: 8,
              workers: 2,
              policy_fingerprint: "fixture",
            },
            cpu: { one_core_percent: 50 },
            memory: { peak_working_set_bytes: 1000 },
            human_review_rate: 0.7,
          },
        },
      };
    else throw new Error(`Unexpected request: ${path}`);
    return new Response(JSON.stringify(value), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };
  return calls;
}
async function signIn() {
  const ui = render(<App />);
  fireEvent.change(ui.getByLabelText("Bearer credential"), {
    target: { value: "local-token" },
  });
  fireEvent.click(ui.getByText("Continue to workspace"));
  await waitFor(() =>
    assert.ok(ui.getByText("Your safety operations, at a glance.")),
  );
  return ui;
}

test("API client sends bearer token and reports auth and backpressure errors", async () => {
  const calls = setupFetch();
  const api = new ApiClient("secret-token");
  await api.session();
  assert.equal(
    new Headers(calls[0].init?.headers).get("Authorization"),
    "Bearer secret-token",
  );
  globalThis.fetch = async () => new Response("{}", { status: 401 });
  await assert.rejects(
    () => api.session(),
    (e: unknown) => e instanceof ApiError && e.status === 401,
  );
  globalThis.fetch = async () => new Response("{}", { status: 429 });
  await assert.rejects(
    () => api.session(),
    (e: unknown) => e instanceof ApiError && e.status === 429,
  );
});
test("dashboard signs in and renders live metrics", async () => {
  setupFetch();
  const ui = await signIn();
  await waitFor(() => assert.ok(ui.getByText("Unique durable jobs")));
  assert.ok(ui.getByText("Completed audits"));
  assert.ok(ui.getByText("Needs review"));
});
test("audit filtering and review use actual API routes", async () => {
  const calls = setupFetch();
  const ui = await signIn();
  fireEvent.click(ui.getByRole("button", { name: "Call explorer" }));
  await waitFor(() => assert.ok(ui.getByLabelText("Search current page")));
  fireEvent.change(ui.getByLabelText("Verdict filter"), {
    target: { value: "REVIEW_REQUIRED" },
  });
  await waitFor(() =>
    assert.ok(calls.some((c) => c.path.includes("verdict=REVIEW_REQUIRED"))),
  );
  fireEvent.change(ui.getByLabelText("To date"), {target:{value:"2026-01-01"}});
  await waitFor(() => assert.ok(calls.some((c) => c.path.includes("23%3A59%3A59.999Z"))));
  await waitFor(() => assert.ok(ui.getByText("ref-call-123")));
  fireEvent.click(ui.getByText("ref-call-123"));
  await waitFor(() => assert.ok(ui.getByText("Record decision")));
  fireEvent.click(ui.getByText("Record decision"));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (c) =>
          c.path === "/v1/audits/audit-123/reviews" &&
          c.init?.method === "POST",
      ),
    ),
  );
});
test("workload lab submits bounded request and displays committed result", async () => {
  const calls = setupFetch();
  const ui = await signIn();
  fireEvent.click(ui.getByRole("button", { name: "Workload lab" }));
  await waitFor(() => assert.ok(ui.getByText("Run synthetic workload")));
  await waitFor(() =>
    assert.equal(
      (ui.getByText("Run synthetic workload") as HTMLButtonElement).disabled,
      false,
    ),
  );
  fireEvent.change(ui.getByLabelText("Number of calls"), {
    target: { value: "1" },
  });
  fireEvent.click(ui.getByText("Run synthetic workload"));
  await waitFor(() =>
    assert.ok(
      calls.some((c) => c.path === "/v1/demo/run" && c.init?.method === "POST"),
    ),
  );
  await waitFor(() => assert.ok(ui.getByText("View report")));
  assert.ok(ui.getByText("completed audits"));
});
test("historical benchmark page loads saved-data endpoint", async () => {
  const calls = setupFetch();
  const ui = await signIn();
  fireEvent.click(ui.getByRole("button", { name: "Performance" }));
  await waitFor(() => assert.ok(ui.getByText("Distinct audits")));
  assert.ok(calls.some((c) => c.path === "/v1/benchmarks"));
  assert.ok(ui.getByText("100,000"));
});
test("sign-in failure is visible without opening workspace", async () => {
  globalThis.fetch = async () => new Response("{}", { status: 401 });
  const ui = render(<App />);
  fireEvent.change(ui.getByLabelText("Bearer credential"), {
    target: { value: "invalid" },
  });
  fireEvent.click(ui.getByText("Continue to workspace"));
  await waitFor(() => assert.ok(ui.getByText(/credential was rejected/)));
  assert.equal(ui.queryByText("Your safety operations, at a glance."), null);
});
