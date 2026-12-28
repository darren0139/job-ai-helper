"""Immutable capacity snapshot for one complete joint search."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from types import MappingProxyType

from tailoring import evidence_cache_lifecycle as lifecycle

_active = ContextVar("b35_capacity_settings", default=None)


def capacity_limit(name, default):
    active = _active.get()
    return default if active is None else active[0][name]


def capacity_source():
    active = _active.get()
    return "built_in_defaults" if active is None else active[1]


@contextmanager
def capacity_scope(cache_path):
    try:
        values = lifecycle.load_settings(cache_path)["optimization_capacity"]
        source = "workspace_settings" if lifecycle.settings_path(cache_path).exists() else "built_in_defaults"
    except (OSError, ValueError):
        values = lifecycle.validate_optimization_capacity({})
        source = "invalid_settings_defaults"
    token = _active.set((MappingProxyType(values), source))
    try:
        yield
    finally:
        _active.reset(token)


def campaign_capacity(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if kwargs.get("settings", {}).get("joint_screening_mode") != "complete":
            return fn(*args, **kwargs)
        from resume_builder.native_render_cache_b230 import CACHE_PATH
        with capacity_scope(CACHE_PATH):
            return fn(*args, **kwargs)
    return wrapped
