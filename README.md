# VoiceGuard AI

VoiceGuard is an in-progress safety audit platform with deterministic evidence checks, policy compilation, review-only semantic candidates, a local synthetic audit pipeline and a SQLite persistence prototype. It does not yet provide a REST API, worker pool or production deployment.

The policy compiler validates the proposed JSON catalogue in `config/policies.json`, creates a canonical fingerprint, and exposes immutable in-memory snapshots. Example:

```python
from src.policies.compiler import compile_policy_file
from src.policies.registry import PolicyRegistry

snapshot = compile_policy_file("config/policies.json")
registry = PolicyRegistry(snapshot)
print(registry.snapshot().fingerprint)
print([rule.definition.id for rule in registry.snapshot().by_event("agent_action")])
```

This compiles policy data and filters applicability; it does not authenticate evidence, implement policy/state checks, or provide a classifier. Catalogue rules are prototype proposals, not Yubi internal policies. JSON is used in place of the earlier YAML design; no YAML tags or aliases are accepted.

The standalone semantic candidate comparison runs with `.venv\Scripts\python.exe -m benchmarks.semantic_evaluate` on Windows or `.venv/bin/python -m benchmarks.semantic_evaluate` on Linux. It uses only synthetic data and local standard-library detectors. See `docs/SEMANTIC_EVALUATION.md` for the measured exploratory results and important dataset limitations.

Run the six signed synthetic audit examples from the repository root:

```powershell
.\.venv\Scripts\python.exe -m examples.audit_demo
```

On Linux use `.venv/bin/python -m examples.audit_demo`. Each scenario emits a structured JSON report followed by a short summary. Demo signing keys are public synthetic fixtures and must never be used for real data. The command assumes the environment is already installed; it is not yet the assessment's measured build-and-run workflow.

The separate persistent demonstration creates an isolated temporary database, audits synthetic input, reopens it, checks duplicate handling and attempts evidence reuse:

```powershell
.\.venv\Scripts\python.exe -m examples.persistent_demo
```

On Linux use `.venv/bin/python -m examples.persistent_demo`. An accessible temporary directory is required. SQLite storage has a single writer, no built-in user authorization or encryption, and requires caller resubmission for recovery because raw input is not retained. See `docs/STORAGE_DESIGN.md` and `docs/RECOVERY_STRATEGY.md`; no production throughput has been established.

## Setup

Install Python 3.12 and [uv](https://docs.astral.sh/uv/). `requirements.lock` records cross-platform resolved dependencies and artifact hashes. Run these commands from the repository root; they create a local `.venv`, install the locked build and development dependencies, then install the local project without downloading build dependencies.

Windows PowerShell:

```powershell
uv venv --python 3.12 .venv
uv pip sync --python .\.venv\Scripts\python.exe --require-hashes requirements.lock
uv pip install --python .\.venv\Scripts\python.exe --no-build-isolation --no-deps -e .
.\.venv\Scripts\python.exe -m pytest
```

Linux:

```bash
uv venv --python 3.12 .venv
uv pip sync --python .venv/bin/python --require-hashes requirements.lock
uv pip install --python .venv/bin/python --no-build-isolation --no-deps -e .
.venv/bin/python -m pytest
```

The test commands use the isolated environment directly; activation is optional. Regenerate `requirements.lock` with `uv pip compile pyproject.toml --group dev --group build --python-version 3.12 --universal --generate-hashes -o requirements.lock` whenever dependencies change, and review the diff. For an offline run, provision Python and all locked artifacts in the uv cache first. The existing Windows Python 3.12 environment was successfully synchronized and tested; a fresh-machine install and the Linux commands have not yet been verified.

## Configuration and logging

Copy `.env.example` as a reference for environment variable names, then export the desired variables in your shell or deployment environment. The application does not automatically read `.env` files. `Settings.from_env()` validates `VOICEGUARD_ENVIRONMENT` and `VOICEGUARD_LOG_LEVEL`. `configure_logging(settings)` configures the `voiceguard` logger to emit JSON lines. Callers must never place transcript text, credentials, personal data or exception details in log messages; the formatter cannot detect all sensitive content.

The three-minute end-to-end evaluation workflow and capacity tests are future work; no performance results are claimed.

## Data validation boundary

Use `src.models.contracts.parse_submission(raw_json)` for untrusted submissions. It bounds JSON input, rejects duplicate keys and malformed UTF-8, and converts validation failures into a generic intake exception. Direct Pydantic validation methods are useful for already-parsed internal objects but are not a replacement for that boundary and can expose rejected input in validation details. The limits in `contracts.py` are provisional engineering defaults. A structured attestation is a claim, not proof of identity, consent or authorization: the future integration must authenticate the source and verify the referenced evidence.
