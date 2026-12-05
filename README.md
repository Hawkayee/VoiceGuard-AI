# VoiceGuard AI

VoiceGuard is a synthetic local prototype for auditing autonomous voice-agent calls against safety policies. It combines authenticated event histories, deterministic invariants, conservative semantic review, durable workers and a reviewer dashboard. It is not a production compliance system; the included signing keys and data are public synthetic fixtures.

## Start the local application

Install Docker Desktop and enable its Linux engine. From the repository root, run:

```powershell
python -m examples.compose_start
```

The launcher generates a fresh local credential, prints it in the terminal and invokes `docker compose up --build`. Open **http://127.0.0.1:8000/** and paste the credential. Protect the terminal and local process environment; the credential is not stored in the image or application logs. Press Ctrl+C to stop. The named Docker volume retains the synthetic SQLite database across starts; the credential changes. If port 8000 is occupied, set `VOICEGUARD_PORT` before launching, e.g. `$env:VOICEGUARD_PORT='8001'`. The server is bound to loopback only.

For a port 8000 conflict, use the following PowerShell commands and open `http://127.0.0.1:8001/`:

```powershell
$env:VOICEGUARD_PORT = '8001'
python -m examples.compose_start
```

Alternatively, configure `VOICEGUARD_API_CREDENTIALS` externally as a JSON array of `{token, tenant, principal, role}` objects and run `docker compose up --build`. Tokens must be at least 32 ASCII URL-safe characters. This synthetic service refuses production mode. Do not use real customer data.

## One-command assessment

```powershell
docker compose run --build --rm assessment
```

This builds the application and executes three real synthetic audits over HTTP, checks authentication, the deterministic consent BLOCK, signed speech coverage, replay rejection, durable report retrieval after server restart, and database reconciliation. It exits nonzero on failure. On this Windows 11 machine with Docker 29.2.1 and Compose 5.0.2, the first image build including downloaded base images and dependency installs plus the assessment took **67.745 seconds**. That run used the same image digests subsequently pinned in the Dockerfile; later harness cleanup and port-configuration changes were separately verified. Download speed, Docker initialization and host conditions can change the result. See [deployment measurements](docs/DEPLOYMENT_VERIFICATION.md) for timing boundaries and final rebuilds.

To run the assessment with dependencies and frontend already built locally, use `.\.venv\Scripts\python.exe -m examples.assessment_demo`; this excludes installation and build time and does not establish the three-minute build requirement.

## Evaluator walkthrough

1. Start the application and sign in with the generated local credential.
2. In **Workload lab**, run `baseline`, `consent_revoked` and `threatening`; wait for completion.
3. Open the violation report to inspect `CONSENT-002` and its BLOCK disposition; inspect the report's speech-capture coverage.
4. Open the review-required report and record a human review. The decision is append-only and does not replace the automated verdict.
5. Open **Performance** to view saved 100,000-call synthetic results, and **System health** for current readiness and worker metrics.

See the [dashboard guide](docs/DASHBOARD_USER_GUIDE.md) for roles, views and limitations. No paid external API is used for auditing; the first image build downloads pinned packages.

![Dashboard overview](docs/screenshots/dashboard-overview.png)

[Performance screenshot](docs/screenshots/dashboard-performance.png) · [Mobile screenshot](docs/screenshots/dashboard-mobile.png)

## Architecture and safety

```mermaid
flowchart LR
  UI[React dashboard] -->|same-origin bearer API| API[FastAPI]
  API --> W[Bounded durable workers]
  W --> V[Signature, capture and replay checks]
  V --> P[Deterministic policies and semantic review]
  P --> DB[(SQLite WAL: jobs, reports, replay)]
  DB --> API
```

SQLite transactions bind replay records and completed reports, while leases and fencing prevent stale worker finalization. Policy snapshots are pinned per accepted job. A confirmed deterministic violation takes precedence; missing, incomplete or unverified speech capture requires review. A no-speech result needs an authenticated separate capture claim. Signatures establish provenance only to the extent the configured issuers are trustworthy; the lexical semantic detector does not prove absence of harmful speech. Human review remains necessary.

The stack is Python 3.12, FastAPI, Pydantic, SQLite, React, TypeScript, Vite and Docker. The multi-stage image uses digest-pinned Python and Node bases, `npm ci` and hash-locked Python dependencies; it runs as UID 10001. `src/` holds audit, policy, storage, workers and API modules; `frontend/` holds the UI; `examples/` contains synthetic launchers; `tests/` contains automated tests; `benchmarks/results/` contains sanitized measurements.

## Observed performance

On Windows 11, Intel i5-13500H and Python 3.12.13, a controlled run completed **100,000 distinct synthetic audits in 5,903.594 s** (16.939 audits/s), with p95 **131 ms**, p99 **171 ms** and no expected-outcome mismatches. The timer excludes setup, final database analysis and shutdown. This accelerated synthetic result is not a 24-hour endurance, real-data, independent semantic-accuracy or production-capacity claim. See the [performance report](docs/PERFORMANCE_BENCHMARK_REPORT.md) and [scalability limits](docs/SCALABILITY_LIMITS.md).

## Tests and local development

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
cd frontend
npm ci --no-audit --no-fund
npm test
npm run typecheck
npm run build
```

The latest full backend run passed 360 tests; frontend tests passed 6. The React build reports a large-chunk warning. For the Vite two-process development launcher, run `.\.venv\Scripts\python.exe -m examples.dashboard_start` from the root after installing frontend dependencies. Browser checks are described in the guide. The container persistence smoke check is `.\.venv\Scripts\python.exe -m examples.container_smoke`; it uses a randomly named disposable Compose project and volume. Set `VOICEGUARD_BROWSER_SMOKE=1` to additionally test the container with local Chrome and installed frontend dependencies.

## Limitations and documentation

SQLite stores unencrypted input; production identity, TLS, key lifecycle, retention, backups and independent evidence anchoring are absent. The capture attestation depends on a truthful upstream issuer. The model's semantic coverage and labels lack independent human validation, and high review rates can overwhelm reviewers. A stuck detector can delay graceful shutdown. The UI has the pagination and history limitations described in the guide. Do not expose this local prototype publicly.

[Implementation status](docs/IMPLEMENTATION_STATUS.md) · [Roadmap](docs/PROJECT_ROADMAP.md) · [Requirements](docs/REQUIREMENTS.md) · [Architecture](docs/ARCHITECTURE.md) · [Invariants](docs/INVARIANTS.md) · [Security review](docs/SECURITY_REVIEW.md) · [AI assistance log](docs/AI_ASSISTANCE_LOG.md) · [Submission](SUBMISSION.md)

For submission preparation, consult the [official-requirement checklist](docs/ASSESSMENT_CHECKLIST.md), [proposed file manifest](docs/PROPOSED_COMMIT_MANIFEST.md) and [private GitHub publishing guide](docs/GITHUB_PUBLISHING.md). Evaluator access, candidate commit creation and exact-commit verification remain outstanding. The previously measured cold-image and cached timings are working-tree observations, not proof for a frozen checkout.
