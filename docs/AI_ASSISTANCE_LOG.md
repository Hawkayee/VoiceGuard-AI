# AI assistance audit log

The Codex assistant was used during requirements, architecture and implementation. No independently verified AI-generated implementation error and fix has yet been recorded. Add a genuine incident with reproduction, diagnosis, correction and verification when one occurs; do not invent one to satisfy the assessment.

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
