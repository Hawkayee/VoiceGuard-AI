# AI assistance audit log

## Candidate clean-checkout verification corrections

The assistant's first Windows subprocess wrapper decoded Docker output using the default cp1252 encoding and raised `UnicodeDecodeError` despite the assessment subprocess exiting 0. It was corrected to explicitly decode UTF-8 with replacement, and the exact commit was rerun with verified results. The assistant then attempted `docker compose run --no-build`, which Compose 5.0.2 rejected as an unknown flag after a successful no-cache build. Checking `docker compose run --help` showed that omitting `--build` runs the built image; the no-cache build and assessment were repeated successfully. Neither failed wrapper result is presented as a verified assessment.

## Approved candidate: staged whitespace correction

The earlier `git diff --check` did not inspect the then-untracked `SUBMISSION.md`. Once staged, `git diff --cached --check` found trailing spaces in its Markdown header. The assistant replaced them with blank lines and repeated the staged check. The candidate details and assertions were preserved.

## Phase 9: architecture-status correction

The earlier assistant-authored architecture overview continued to say the project was unimplemented and described YAML policies and a Streamlit dashboard. The Phase 9 review compared it with the JSON policy catalogue, React frontend and actual deployment, then labeled the original design as historical and linked to the implemented architecture and status. This corrects documentation; no safety behavior changed. Exact prior-session model identities were not recorded and are not inferred.

## Phase 8: deployment corrections

The first assistant-written assessment used SQLite's connection context manager as though it closed the connection. Windows then failed temporary-directory cleanup with `WinError 32`. `contextlib.closing` now closes it, and the Windows and Linux assessments passed. The first container-volume smoke test assumed host port 8000 was free and failed to bind; Compose now allows `VOICEGUARD_PORT` and the smoke test uses an unused port, after which restart persistence passed. An initial sandboxed frontend test returned `spawn EPERM`; it passed in the permitted execution context. These were observed errors, not changes to safety assertions.

## Phase 7: dashboard implementation corrections

The first offline npm installation failed because a required registry metadata entry was absent from the cache. The pinned dependencies were installed through the permitted package registry and the lockfile was generated. The first sandboxed production build failed with `spawn EPERM` while launching esbuild; the same build succeeded in the permitted execution context. No dependency was silently substituted.

The first frontend test run failed because jsdom did not implement `ResizeObserver`, which Recharts expects. A test-only shim was added; the chart behavior is separately exercised in real Chrome. In the first browser run, a text selector matched a hidden verdict `<option>` instead of the table result. The selector was scoped to the table and the end-to-end flow passed. A mobile screenshot was initially captured during the sidebar's closing transition, and a benchmark chart screenshot caught its initial animation frame. The browser test now waits for the sidebar to close, and chart entrance animation is disabled so recorded values are displayed immediately.

The first one-command launcher pointed Vite at the repository root instead of `frontend`, so both ports listened but the UI readiness request returned 404 and the launcher test timed out. The Vite child now starts in the frontend directory; a repeat verified the frontend and authenticated backend session in 1.77 seconds with dependencies already installed.

Implementation review also found that the first end-date filter stopped at `23:59:59.000Z`, excluding records in the last fractional second of the selected UTC day. The bound now includes `.999Z`, and the frontend filtering test checks the actual query. A metrics-access failure now shows an unavailable state rather than implying that the verdict distribution is empty.

## Phase 6: measurement mistakes

The first Windows memory sampler passed a pointer-sized process handle to an undeclared ctypes function, causing `OverflowError` in the new measurement test. Declaring the Win32 argument types fixed it; the regression passed. The first API instrumentation looked only at direct FastAPI dependencies and raised `StopIteration` because authentication is nested under role authorization. The lookup was corrected and an authenticated concurrent-client integration test now verifies observations and durable reconciliation.

An early live checkpoint exposed only the runner's `pending` counter, which counts timed-out observations and omits currently in-flight jobs; presenting that as total outstanding would be misleading. Later checkpoints separately report accepted minus completed and failed as `outstanding_at_checkpoint`. The medium run used the earlier checkpoint format, so its in-flight count must be derived from those counters.

The initial threaded `cProfile` output contained inconsistent timings, including self time greater than cumulative time and worker functions in a purported driver-only profile. It is retained as invalid evidence and was not used to justify optimization. A first deterministic-profile rerun used process CPU time and could include worker-thread CPU during driver intervals; the final rerun uses `time.thread_time` and explicitly excludes worker CPU and wall-clock waiting. An attempt to enumerate installed packages with `pip` also failed because this environment does not include pip; the harness uses standard-library package metadata instead.

## Pre-benchmark: speech-coverage and pacing corrections

The assistant's earlier audit implementation treated a signed start/end-only event stream as evidence that transcript policies were not applicable. The targeted regression reproduced a COMPLIANT result without a speech-capture assertion. Current evaluations require a separately authorized capture-only HMAC key, distinct from event-signing secrets, and signed claims bound to the call/manifest; missing or inconsistent coverage now requires review without overriding a confirmed BLOCK. Old immutable reports lacking coverage are conservatively presented as review through supported reads. A signed claim remains only as trustworthy as its capture issuer.

The first full test run after the correction also exposed an existing Windows pacing failure: the workload throttle assumed one sleep always reached its deadline, while an observed run finished the timing test early. The throttle now rechecks the monotonic deadline and sleeps again when necessary; the timing assertion was not weakened.

## Phase 5: privacy and measurement corrections

The assistant's earlier API implementation copied caller-controlled call/event identifiers into supposedly redacted responses. An adversarial synthetic identifier reproduced the leak in job status. API output now uses keyed per-instance references, and regression tests verify job, report, violation and evidence paths; the stored originals remain plaintext and references change on restart.

The earlier assistant-generated workload CLI discarded partial results after an exception. Failure now retains partial counts and a sanitized failure type, writes them when an output directory is specified and exits nonzero. The prior semantic benchmark also hardcoded review rate to 1.0 even for zero observations; it now computes the rate from recorded detector routing, with an empty-input regression test. These fixes do not make the assistant-authored labels independently adjudicated.

## Step 4.10: direct-mode accounting correction

The assistant's first workload runner counted incomplete reports from the direct unified pipeline as intake rejections. Inspection showed that this adapter actually returns an incomplete review, whereas persistent worker/API intake rejects the same invalid histories. The runner now records `incomplete_reviews` for direct mode and marks the intake expectation unchecked, while preserving explicit worker/API rejection counts. Regression tests cover forged signatures, replay and incomplete manifests. The initial dataset fingerprint also omitted the scenario label; the final fingerprint includes the ordered index, label and envelope, and tests verify agreement between manifest and runner.

## Step 4.9: metrics scope correction

The assistant's first API metrics query counted all tenant reports while accepted-job counts included only jobs with durable worker input. A database containing older synchronous reports could therefore show more completed audits than accepted jobs and inflate the human-review rate. Review of the SQL exposed the mismatch; verdict and review queries now join the worker-input table, matching the accepted-job population. The full integration suite and live local demonstration passed after the correction. Legacy synchronous reports remain retrievable, but are excluded from these worker metrics.

During Step 4.9 integration review, the existing assistant-generated worker claim and expired-lease recovery query was found to scan jobs for every tenant in a shared database. A pool could consequently claim another tenant's job with the wrong verifier and consume its retries. Pool claims and recovery are now scoped to the configured policy tenant; a regression test verifies that another tenant's pending and expired processing jobs remain untouched. This is isolation within the prototype and does not establish production multi-tenant deployment readiness.

## Step 4.7 foundation: test connection lifetime

The assistant initially used `with sqlite3.connect(...)` to seed an unsupported schema version. On Windows the test assertions passed but teardown failed with `WinError 32` because the connection context manager commits or rolls back without closing the connection. The test now explicitly closes it in `finally`; the following Python 3.12 suite passed. This was a test-harness defect, not a database storage failure.

The Codex assistant was used during requirements, architecture and implementation. The entries below record observed errors, diagnoses and corrections; they are not independent audits of the system.

## Step 4.1: proposed setup command corrected before delivery

The assistant initially wrote README commands using `uv sync --locked` and `uv.lock` before successfully generating that lockfile. The Python 3.12 interpreter was blocked by Windows application control, so `uv lock` could not query it. The assistant generated `requirements.lock` using `uv pip compile` with a 3.12 target and artifact hashes, and corrected the README to use `uv pip sync --require-hashes`. At that point, installation and execution on Python 3.12 remained unverified because of the application-control block. Subsequent verification and another fix are recorded below.

## Step 4.2: editable install and test identifiers

The previously runnable foundation setup was unverified: once Python 3.12 became available, the assistant executed its documented editable install and observed `ModuleNotFoundError: editables` from Hatchling. The build requirements and build dependency group omitted this dependency. The assistant pinned `editables==0.5`, regenerated the hash lock, synchronized the environment, and verified that the editable install succeeds and `uv pip check` passes.

The assistant also parameterized tests with megabyte-sized values without short case IDs. The first pytest run produced enormous test identifiers and two setup errors; explicit short IDs corrected the test harness. A later run of the full suite produced 59 passes. No test assertion was weakened.

## Step 4.3: temporary directory assumption

The assistant wrote a missing-file test using pytest's `tmp_path` fixture. The first full run produced 97 passes and a setup error because pytest could not access the existing Windows temporary root. The test was changed to simulate `FileNotFoundError` at the file-open boundary, preserving its intended exception assertion without relying on that directory. After subsequent cases were added, the full Python 3.12 suite passed 101 tests. This does not establish that the machine's temporary-directory permissions are repaired.

## Step 4.4: test and transition corrections

The assistant initially combined a function-scoped verifier fixture with a Hypothesis-generated test. Hypothesis rejected the test because such a fixture is not recreated for each example. The test was corrected to construct its verifier inside each example. Subsequent tests passed.

During review the assistant also found that the initial replay treated a fresh consent grant as a protected action following revocation, which could yield a false violation before the new grant took effect. The evaluator now processes state-assertion events as transitions rather than protected actions, and the fresh-consent test checks the resulting non-violation outcome. A further review found that a financial action needed to match the authorization reference, not just amount and currency; that comparison and a regression test were added. These corrections do not resolve the remaining limitations listed in `EVIDENCE_STATE_DESIGN.md`.

## Step 4.4.1: completeness digest correction

The first version of the new completion manifest digested only event payloads, omitting the associated signed attestations. A different valid attestation for the same event could therefore leave the digest unchanged. The assistant changed the digest to cover each event and its complete attestation, and added a test using an independently valid alternate nonce/signature. The final suite passed; issuer authorization, legacy compatibility and other outstanding limitations are documented separately.

## Step 4.4.2: strict test-fixture migration

After the normal evaluator began rejecting legacy verifiers and requiring trusted source and replay configuration, the first run had 31 failures because older tests supplied legacy signatures or no strict context. The assistant updated their fixtures to use scoped signed evidence and signed manifests, retaining their policy/state assertions; tests specifically exercising missing configuration now assert an explicit error. A subsequent full run passed. The low-level legacy verifier is not accepted by the normal audit entry point.

## Step 4.5: fingerprint, segmentation and test split corrections

The assistant's first optional threshold field changed the canonical JSON and therefore the existing v1 policy fingerprint even when no threshold was configured. Comparing against the prior recorded fingerprint exposed this regression; the compiler now omits the absent field from canonical serialization and a regression test checks the old fingerprint. The assistant also found that its initial sentence regex could drop text immediately before a newline; a newline boundary was added and tested against original offsets.

The first split-overlap test found identical normalized text in validation and test examples. The test example was changed and the overlap assertion retained. A preliminary evaluation had already been run before that change and before additional categories were added, so the resulting evaluation is labeled exploratory rather than a pristine blind holdout. The references and labels were authored by the same assistant, not independently adjudicated by a human.

## Step 4.6: policy-coverage correction

During implementation review the assistant found that a semantic rule triggered by a structured `agent_action` could be incorrectly marked NOT_APPLICABLE because the initial coverage filter skipped assertion events for every rule. The filter now retains semantic triggers and marks them UNKNOWN when the semantic adapter cannot evaluate them. An integration test creates such a policy and confirms that the final verdict is REVIEW_REQUIRED. This does not claim that structured-action semantic detection is implemented.

## Step 4.7: storage corrections and execution environment

The first persistent implementation reserved a call identifier before checking whether signed history was complete. That would prevent a later complete submission with the same call identifier. The assistant added authenticated completeness preflight before reservation and a regression test covering incomplete-then-complete submission.

The first finalization checked lease expiry against the time captured before transaction work, so a lease expiring during the transaction could still complete. The final conditional update now checks a fresh clock value and rolls back if expired; a regression test simulates expiry while committing. A stale worker is also prevented from recording failure after its lease expires.

The initial concurrency fixture used a 100 ms SQLite busy timeout and failed under concurrent test load. The fixture now uses the intended bounded 3,000 ms default, while a dedicated lock-contention test retains a short timeout and asserts an explicit failure. No concurrency assertion was removed.

The first suite run using system temporary directories failed due to the Windows sandbox's temporary-directory permissions. Running the same isolated Python 3.12 suite with access to temporary databases succeeded: 219 passed in 4.44s. This is an environment restriction, not evidence that a fresh installation or every filesystem configuration works.
