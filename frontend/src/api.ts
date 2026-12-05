export type Role = "admin" | "reviewer" | "ingest";
export type Session = {
  tenant: string;
  principal: string;
  role: Role;
  demo_enabled: boolean;
};
export type Finding = {
  rule_id: string;
  event_id: string | null;
  evidence_event_ids: string[];
  finding_type: string;
  disposition: string;
  severity: string;
  error_code: string | null;
};
export type Coverage = {
  policy_id: string;
  outcome: string;
  event_ids: string[];
};
export type Audit = {
  audit_id: string;
  call_id: string;
  status: string;
  policy_id: string;
  policy_version: string;
  policy_fingerprint: string;
  complete: boolean;
  speech_coverage: string;
  started_at: string;
  finished_at: string;
  audit_trail_ref: string | null;
  findings: Finding[];
  policy_coverage: Coverage[];
  engine_errors: unknown[];
};
export type Page<T> = { items: T[]; next_offset: number | null };
export type Job = {
  job_id: string;
  state: string;
  attempt: number;
  audit_id: string | null;
  last_error_code: string | null;
};
export type Metrics = {
  persistent: {
    accepted_jobs: number;
    completed_audits: number;
    failed_jobs: number;
    processing_jobs: number;
    queue_depth: number;
    retries: number;
    verdicts: Record<string, number>;
    latency_seconds: Record<string, number | null>;
    recent_audits_per_second: number;
    human_review_rate: number | null;
  };
  process_local: { active_workers: number };
};
export type Review = {
  review_id: string;
  reviewer: string;
  decision: string;
  created_at: string;
};
export type Policy = {
  policy_id: string;
  version: string;
  fingerprint: string;
  policy?: {
    rules: Array<{
      id: string;
      name: string;
      kind: string;
      severity: string;
      categories: string[];
      description: string;
      enabled: boolean;
    }>;
  };
};
export type Violation = {
  audit_id: string;
  rule_id: string;
  event_id: string;
  disposition: string;
};
export type DemoOptions = {
  profiles: string[];
  scenarios: string[];
  max_count: number;
};
export type DemoResult = {
  requested: number;
  accepted: number;
  duplicates: number;
  rejected: number;
  backpressure: number;
  job_ids: string[];
};
export type BenchmarkRun = {
  configuration?: {
    count: number;
    workers: number;
    capacity: number;
    concurrency: number;
    namespace: string;
    seed: number;
    weights: Record<string, number>;
    policy_fingerprint: string;
  };
  summary?: {
    dataset_sha256: string;
    elapsed_seconds: number;
    completed: number;
    unique_accepted: number;
    rejected: number;
    duplicate_submissions: number;
    backpressure_retries: number;
    pending: number;
    failed: number;
    mismatches: number;
  };
  database?: {
    reports: number;
    file_bytes: Record<string, number>;
    end_to_end_seconds: Record<string, number>;
    first_queue_wait_seconds: Record<string, number>;
  };
  rates_per_second?: { completed_audits: number };
  memory?: { peak_working_set_bytes: number };
  cpu?: { one_core_percent: number };
  human_review_rate?: number;
  environment?: {
    cpu_model: string;
    logical_cpus: number;
    os: string;
    python: string;
    sqlite: string;
  };
  accepted?: number;
  completed?: number;
  failed?: number;
  recovery_seconds_after_pool_start?: number;
  injected_failure_attempts?: number;
};
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export class ApiClient {
  constructor(private token: string) {}
  async request<T>(path: string, options: RequestInit = {}): Promise<T> {
    const headers = new Headers(options.headers);
    if (this.token) headers.set("Authorization", `Bearer ${this.token}`);
    if (options.body) headers.set("Content-Type", "application/json");
    let response: Response;
    try {
      response = await fetch(path, { ...options, headers, cache: "no-store" });
    } catch (error) {
      if ((error as Error).name === "AbortError") throw error;
      throw new ApiError(
        0,
        "Cannot reach the local API. Check that the backend is running.",
      );
    }
    if (!response.ok)
      throw new ApiError(
        response.status,
        response.status === 401
          ? "Your credential was rejected. Sign in again."
          : response.status === 403
            ? "Your role does not have access to this action."
            : response.status === 429
              ? "The queue is at capacity. Wait and try again."
              : `Request failed (${response.status}).`,
      );
    return response.json() as Promise<T>;
  }
  session = (signal?: AbortSignal) =>
    this.request<Session>("/v1/session", { signal });
  metrics = (signal?: AbortSignal) =>
    this.request<Metrics>("/metrics", { signal });
  audits = (query: URLSearchParams, signal?: AbortSignal) =>
    this.request<Page<Audit>>(`/v1/audits?${query}`, { signal });
  audit = (id: string, signal?: AbortSignal) =>
    this.request<Audit>(`/v1/audits/${encodeURIComponent(id)}`, { signal });
  evidence = (id: string, signal?: AbortSignal) =>
    this.request<{
      references: Array<{ finding_ordinal: number; event_id: string }>;
    }>(`/v1/audits/${encodeURIComponent(id)}/evidence`, { signal });
  reviews = (id: string, signal?: AbortSignal) =>
    this.request<{ reviews: Review[]; next_offset: number | null }>(
      `/v1/audits/${encodeURIComponent(id)}/reviews`,
      { signal },
    );
  review = (id: string, decision: string) =>
    this.request<{ review_id: string }>(
      `/v1/audits/${encodeURIComponent(id)}/reviews`,
      { method: "POST", body: JSON.stringify({ decision }) },
    );
  policies = (signal?: AbortSignal) =>
    this.request<Page<Policy>>("/v1/policies", { signal });
  activePolicy = (signal?: AbortSignal) =>
    this.request<Policy>("/v1/policies/active", { signal });
  policy = (id: string, version: string, signal?: AbortSignal) =>
    this.request<Policy>(
      `/v1/policies/${encodeURIComponent(id)}/versions/${encodeURIComponent(version)}`,
      { signal },
    );
  violations = (offset: number, signal?: AbortSignal) =>
    this.request<Page<Violation>>(`/v1/violations?limit=20&offset=${offset}`, {
      signal,
    });
  benchmarks = (signal?: AbortSignal) =>
    this.request<{ runs: Record<string, BenchmarkRun> }>("/v1/benchmarks", {
      signal,
    });
  options = (signal?: AbortSignal) =>
    this.request<DemoOptions>("/v1/demo/options", { signal });
  run = (body: {
    count: number;
    seed: number;
    profile: string;
    scenario: string | null;
  }) =>
    this.request<DemoResult>("/v1/demo/run", {
      method: "POST",
      body: JSON.stringify(body),
    });
  job = (id: string, signal?: AbortSignal) =>
    this.request<Job>(`/v1/jobs/${encodeURIComponent(id)}`, { signal });
  health = (signal?: AbortSignal) =>
    this.request<{ status: string }>("/health/ready", { signal });
}
