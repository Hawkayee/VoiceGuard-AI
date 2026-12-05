# Phase 8 deployment verification

Phase 9 review: these are historical working-tree results. The user requires the evaluator command to be rerun in a clean checkout of the approved candidate commit; that step is deliberately pending commit approval. No Phase 9 clean-checkout timing has been recorded.

## Assessment wording and scope

The original four-page `VIT X Yubi Assignment  (1).pdf`, pages 2–3, was re-read with the already cached `pypdf` package. Its mandate requires a single command in README that **builds and runs** the solution end-to-end on sample evaluation data within three minutes. It also specifies the eight `SUBMISSION.md` sections and an 800-word maximum. The [submission](../SUBMISSION.md) follows those headings, but candidate identity, repository URL and final approved SHA are deliberately placeholders.

Word-count command: `.\.venv\Scripts\python.exe -c "from pathlib import Path; import re; print(len(re.findall(r'\b[\w]+(?:[.-][\w]+)*\b',Path('SUBMISSION.md').read_text(encoding='utf-8'))))"` returned `517` in Phase 8. After the Phase 9 header clarification, the same command returned `522` and a heading check found all eight required sections. This counts word-like tokens including numbers and hyphenated terms; the result remains below 800 under common counting conventions.

The timed command is `docker compose run --build --rm assessment`. The synthetic-only endpoint uses the existing persistent worker pipeline and the fixed synthetic fixture clock; normal intake does not expose a caller-controlled clock. It checks bearer authorization, baseline COMPLIANT, consent-revoked VIOLATION with `CONSENT-002` BLOCK, threatening REVIEW_REQUIRED, authenticated speech coverage, rejected replay, three durable reports after API restart, three completed jobs, ten replay records, foreign-key integrity and no job/report disagreement.

## Observed measurements

Windows 11, Intel i5-13500H, Python 3.12.13 on host, Node 24.13.1/npm 11.17.0 on host, Docker Desktop client/server 29.2.1, Compose v5.0.2. Linux image uses Python 3.12.13 and Node 24.13.1. Times are wall clock from PowerShell `Stopwatch`, except BuildKit stage times and the internal assessment timer. Results depend on registry/network and host load.

| Measurement | Observation | Scope |
|---|---:|---|
| First cold build and assessment | 67.745 s, exit 0 | First build pulled both base images, installed dependencies, built frontend and ran sample. Used version tags resolving to the same now-pinned digests. Windows cleanup and configurable-port corrections followed and were verified separately. Some local tests overlapped this first run. |
| Final no-layer-cache Docker build | 33.615 s, exit 0 | `docker compose build --no-cache assessment`; base images already present; includes dependency downloads, excludes assessment. |
| Fresh Python dependency stage | 24.2 s | Final no-cache BuildKit `pip install --require-hashes` stage also creates user and data directory; overlaps frontend stage. |
| Fresh frontend dependency stage | 18.2 s | Final no-cache BuildKit `npm ci --no-audit --no-fund` stage; overlaps Python stage. |
| Cached build and assessment | 7.031 s, exit 0 | `docker compose run --build --rm assessment`; image layers and base images cached. No regression suite running concurrently. |
| Cached build and assessment | 7.083 s, exit 0 | Same command after tightening build-context exclusions. |
| Final cached build and assessment | 8.006 s, exit 0 | Same command after adding the container-browser smoke check. |
| API startup within final assessment | 1.668 s | Spawn to readiness, dependencies already installed. |
| End-to-end synthetic sample within final assessment | 3.463 s | Includes two API starts, processing, restart and reconciliation; excludes Docker build/container launch. |
| Local Windows sample | 3.266 s, exit 0 | Installed dependencies and prebuilt frontend; not a clean build. |

The initial end-to-end clean-image observation met 180 seconds on this machine; it is not a guarantee for a different network or computer. The final cached run and no-cache build validate the final code but are separate measurements, not a fabricated combined cold time. Base image digests and dependency locks are pinned; the registry and platform must still provide those artifacts. The assessment checkout is an isolated Linux container build from the current working tree, **not a clean Git checkout**: much of the working tree is not committed.

## Runtime and hygiene checks

`$env:VOICEGUARD_BROWSER_SMOKE='1'; .\.venv\Scripts\python.exe -m examples.container_smoke` passed using a random disposable Compose project and named volume: real Chrome signed in through the built same-origin dashboard, UID was 10001, and a COMPLIANT report survived container restart. The optional browser check requires installed frontend dependencies and local Chrome. Its first attempt found host port 8000 occupied; Compose now supports `VOICEGUARD_PORT`, and the smoke test chooses a free port. Compose health checks readiness, runs under an init process and gives the worker pool 45 seconds to stop; a permanently stuck detector can still delay shutdown. An earlier image inspection reported 54,230,090 bytes.

An inventory of 214 Git-tracked or nonignored untracked paths found no `.env`, SQLite or DB paths and no obvious private-key, AWS access-key or `sk-` pattern matches in scanned text. The largest inventoried file was the 172,601-byte frontend lockfile; screenshots and synthetic frozen datasets are intentional. Ignored local virtual environments, node_modules and databases were not included in that Git inventory; `.dockerignore` excludes these and credential-like files from build context. This is a limited automated scan, not proof that no secret or personal data exists. `git diff --check` passed with line-ending warnings. Existing unrelated uncommitted changes were preserved.

The generated credential appears only in the local launcher's terminal output and process/container environment, not in source or application logs. Anyone with access to that terminal, environment or Docker daemon may obtain it. The database is unencrypted, and this is not production authentication or secret management. Production TLS, identity, key rotation, retention and independent capture verification remain open.
