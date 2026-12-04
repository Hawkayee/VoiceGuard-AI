"""Atomic in-memory registry of immutable, versioned policy snapshots."""

from threading import RLock

from src.policies.compiler import PolicyConfigurationError, PolicySnapshot, compile_policy


class PolicyRegistry:
    def __init__(self, initial: PolicySnapshot):
        self._lock = RLock()
        self._current = initial
        self._versions = {(initial.bundle.tenant_id, initial.bundle.policy_id, initial.bundle.version): initial}

    def snapshot(self) -> PolicySnapshot:
        with self._lock:
            return self._current

    def get_version(self, tenant_id: str, policy_id: str, version: str) -> PolicySnapshot | None:
        with self._lock:
            return self._versions.get((tenant_id, policy_id, version))

    def update(self, raw: str | bytes) -> PolicySnapshot:
        candidate = compile_policy(raw)
        with self._lock:
            current = self._current.bundle
            bundle = candidate.bundle
            if (bundle.tenant_id, bundle.policy_id) != (current.tenant_id, current.policy_id):
                raise PolicyConfigurationError("Policy registry identity mismatch")
            key = (bundle.tenant_id, bundle.policy_id, bundle.version)
            previous = self._versions.get(key)
            if previous is not None and previous.fingerprint != candidate.fingerprint:
                raise PolicyConfigurationError("Published policy version cannot be changed")
            self._versions[key] = previous or candidate
            self._current = self._versions[key]
            return self._current
