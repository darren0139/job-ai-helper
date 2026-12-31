"""Search-local reuse of exact Skill/JD relevance, never project support."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps
import json
from hashlib import sha256
from time import perf_counter
from tailoring.b35_capacity_settings import capacity_limit, capacity_source

_diagnostics = ContextVar("b35_evidence_profile_diagnostics", default=None)


@contextmanager
def evidence_profile_diagnostics():
    report = {"counts": {}, "key_seconds": 0.0, "computation_seconds": 0.0}
    fingerprints = set()
    token = _diagnostics.set((report, fingerprints))
    try:
        yield report
    finally:
        report["unique_requirement_fingerprints"] = len(fingerprints)
        counts = report["counts"]
        requests = counts.get("requests", 0)
        hits = counts.get("cache_hits", 0)
        report["limits"] = {"payload_bytes": capacity_limit("payload_bytes", _MAX_PAYLOAD_BYTES), "entries": capacity_limit("entries", _LIMIT)}
        report["capacity_source"] = capacity_source()
        report["hit_rate"] = hits / requests if requests else None
        report["warnings"] = []
        if counts.get("oversize_bypasses"):
            report["warnings"].append("payload_limit_bypasses")
        if requests and not hits:
            report["warnings"].append("no_effective_reuse")
        if counts.get("cache_evictions"):
            report["warnings"].append("capacity_evictions")
        _diagnostics.reset(token)


def _count(name):
    diagnostic = _diagnostics.get()
    if diagnostic is not None:
        counts = diagnostic[0]["counts"]
        counts[name] = counts.get(name, 0) + 1


def _compute(fn, skill, requirements, qualification_first):
    diagnostic = _diagnostics.get()
    started = perf_counter() if diagnostic is not None else 0
    _count("computations")
    try:
        return fn(skill, requirements, qualification_first=qualification_first)
    finally:
        if diagnostic is not None:
            diagnostic[0]["computation_seconds"] += perf_counter() - started

_state = ContextVar('b35_evidence_profile_state', default=None)
_LIMIT = 512
_MAX_PAYLOAD_BYTES = 1024 * 1024


@contextmanager
def evidence_profile_scope():
    token = _state.set([None, {}])
    try:
        yield
    finally:
        _state.reset(token)


def _identity():
    from tailoring import capability_taxonomy as taxonomy
    from taxonomy_discovery import technology_registry as registry
    from taxonomy_discovery.source_authority import default_source_authority_registry_path
    if taxonomy._review_taxonomy.get() is not None or registry._review_registry.get() is not None:
        _count("review_scope_bypasses")
        return None
    try:
        path = default_source_authority_registry_path()
        stat = path.stat()
        return (taxonomy.get_default_taxonomy(), registry.get_default_registry(),
                (str(path), stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_dev, stat.st_ino))
    except (OSError, ValueError):
        _count("policy_lookup_failures")
        return None


def _same(a, b):
    return a is not None and b is not None and a[0] is b[0] and a[1] is b[1] and a[2] == b[2]


def prepare_skill_relevance(compute, requirements):
    """Own a canonical snapshot for one ranking pass; never trust object identity."""
    if _state.get() is None:
        return lambda skill, **kw: compute(skill, requirements, **kw)
    diagnostic = _diagnostics.get()
    started = perf_counter() if diagnostic is not None else 0
    try:
        payload = json.dumps(requirements, ensure_ascii=True, allow_nan=False)
        if len(payload) > capacity_limit("payload_bytes", _MAX_PAYLOAD_BYTES):
            _count("preparation_oversize_bypasses")
        else:
            snapshot = json.loads(payload)
            if snapshot == requirements:
                fingerprint = sha256(payload.encode("ascii")).hexdigest()
                _count("prepared_requirements")
                return lambda skill, **kw: compute(
                    skill, snapshot, _prepared=(fingerprint, len(payload)), **kw)
            _count("preparation_roundtrip_bypasses")
    except (TypeError, ValueError, RecursionError):
        _count("preparation_serialization_bypasses")
    finally:
        if diagnostic is not None:
            diagnostic[0]["key_seconds"] += perf_counter() - started
    return lambda skill, **kw: compute(skill, requirements, **kw)


def reuse_skill_relevance(fn):
    @wraps(fn)
    def wrapped(skill, requirements, *, qualification_first=True, _prepared=None):
        state = _state.get()
        _count("requests")
        def compute():
            return _compute(fn, skill, deepcopy(requirements) if _prepared is not None else requirements, qualification_first)
        if state is None:
            _count("inactive_scope_bypasses")
            return compute()
        identity = _identity()
        if identity is None:
            _count("policy_bypasses")
            return compute()
        if not _same(state[0], identity):
            _count("identity_initializations" if state[0] is None else "identity_invalidations")
            state[:] = [identity, {}]
        diagnostic = _diagnostics.get()
        started = perf_counter() if diagnostic is not None else 0
        rejection = None
        try:
            if _prepared is None:
                req_payload = json.dumps(requirements, ensure_ascii=True, allow_nan=False)
                req_size = len(req_payload)
                fingerprint = sha256(req_payload.encode("ascii")).hexdigest()
                canonical = json.loads(req_payload) == requirements
            else:
                fingerprint, req_size = _prepared
                canonical = True
                _count("prepared_identity_lookups")
            small = [skill, qualification_first]
            small_payload = json.dumps(small, ensure_ascii=True, allow_nan=False)
            # Original [skill, requirements, qualification_first] JSON length.
            payload_size = req_size + len(small_payload) + 2
            if diagnostic is not None:
                fingerprints = diagnostic[1]
                if len(fingerprints) < 512:
                    fingerprints.add(fingerprint)
                else:
                    diagnostic[0]["fingerprints_capped"] = True
                diagnostic[0]["max_key_chars"] = max(diagnostic[0].get("max_key_chars", 0), payload_size)
            if payload_size > capacity_limit("payload_bytes", _MAX_PAYLOAD_BYTES):
                rejection = "oversize_bypasses"
            elif not canonical or json.loads(small_payload) != small:
                rejection = "roundtrip_bypasses"
            else:
                key = sha256(json.dumps([fingerprint, small], ensure_ascii=True,
                                        allow_nan=False).encode("ascii")).hexdigest()
        except (TypeError, ValueError, RecursionError):
            rejection = "serialization_bypasses"
        finally:
            if diagnostic is not None:
                diagnostic[0]["key_seconds"] += perf_counter() - started
        if rejection:
            _count(rejection)
            return compute()
        cache = state[1]
        if key in cache:
            _count("cache_hits")
            return deepcopy(cache[key])
        _count("cache_misses")
        result = compute()
        if _same(identity, _identity()):
            if len(cache) >= capacity_limit("entries", _LIMIT):
                _count("cache_evictions")
                cache.clear()
            cache[key] = deepcopy(result)
            _count("cache_stores")
            if diagnostic is not None:
                report = diagnostic[0]
                report["peak_entries"] = max(report.get("peak_entries", 0), len(cache))
        else:
            _count("postcompute_identity_rejections")
        return result
    return wrapped
