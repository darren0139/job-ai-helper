"""Streamlit-managed singleton lifecycle for the local browser bridge."""
from __future__ import annotations

from dataclasses import dataclass, field
import errno
import os
from threading import RLock

import streamlit as st
from streamlit import runtime as streamlit_runtime

from browser_integration.bridge_runtime import BrowserBridgeRuntime, start_browser_bridge_runtime
from browser_integration.bridge_server import DEFAULT_PORT
from database.browser_bridge_settings import rotate_browser_bridge_token
from database.browser_bridge_port_settings import (
    BridgePortPreferences, candidate_ports, load_bridge_port_preferences,
    save_bridge_port_preferences, validate_port,
)

PORT_ENV = "JOB_AI_HELPER_BROWSER_BRIDGE_PORT"


@dataclass
class StreamlitBrowserBridgeResource:
    runtime: BrowserBridgeRuntime | None
    error: str = ""
    preferences: BridgePortPreferences = field(default_factory=BridgePortPreferences)
    environment_override: bool = False
    lock: object = field(default_factory=RLock, repr=False)

    @property
    def running(self) -> bool:
        return bool(self.runtime is not None and self.runtime.is_alive)


def _configured_bridge_port() -> int:
    raw = os.environ.get(PORT_ENV, "").strip()
    if not raw:
        return DEFAULT_PORT
    try:
        return validate_port(int(raw))
    except ValueError as exc:
        raise ValueError(f"{PORT_ENV} must be an integer from 1 to 65535.") from exc


def _is_port_unavailable(exc: OSError) -> bool:
    return (exc.errno in {errno.EADDRINUSE, errno.EACCES, 10048, 10013}
            or getattr(exc, "winerror", None) in {10048, 10013})


def _start_for_preferences(preferences: BridgePortPreferences, *, remember: bool,
                           current: BrowserBridgeRuntime | None = None) -> BrowserBridgeRuntime:
    ports = candidate_ports(preferences, remember=remember)
    for port in ports:
        if current is not None and current.is_alive and current.port == port:
            return current
        try:
            if current is not None and current.is_alive:
                return start_browser_bridge_runtime(port=port, token=current.token)
            if port == DEFAULT_PORT:
                return start_browser_bridge_runtime()
            return start_browser_bridge_runtime(port=port)
        except OSError as exc:
            if not _is_port_unavailable(exc):
                raise
    raise OSError(f"No available local bridge port. Tried {', '.join(map(str, ports))}. Choose another port.")


@st.cache_resource(show_spinner=False)
def _cached_browser_bridge_resource() -> StreamlitBrowserBridgeResource:
    resource = StreamlitBrowserBridgeResource(runtime=None)
    try:
        resource.environment_override = bool(os.environ.get(PORT_ENV, "").strip())
        if resource.environment_override:
            resource.preferences = BridgePortPreferences(_configured_bridge_port(), False)
        else:
            resource.preferences = load_bridge_port_preferences()
        runtime = _start_for_preferences(resource.preferences, remember=True)
        resource.runtime = runtime
        if not resource.environment_override:
            try:
                save_bridge_port_preferences(resource.preferences, runtime.port)
                resource.preferences = BridgePortPreferences(
                    resource.preferences.preferred_port, resource.preferences.allow_fallback, runtime.port)
            except Exception as exc:
                # Running bridge remains usable even if persistence is unavailable.
                resource.error = f"Bridge is running, but port preference could not be saved: {exc}"
    except Exception as exc:
        resource.error = f"Could not start the local browser bridge: {exc}"
    return resource


def ensure_streamlit_browser_bridge() -> StreamlitBrowserBridgeResource:
    """Start/reuse the bridge only under an actual Streamlit runtime."""
    try:
        running_under_streamlit = bool(streamlit_runtime.exists())
    except Exception:
        running_under_streamlit = False
    if not running_under_streamlit:
        return StreamlitBrowserBridgeResource(runtime=None, error="Browser bridge auto-start is inactive outside Streamlit.")
    return _cached_browser_bridge_resource()


def reconfigure_streamlit_browser_bridge(port: int, allow_fallback: bool) -> StreamlitBrowserBridgeResource:
    """Bind before retiring the old listener; preserve pairing and save only on success."""
    if not streamlit_runtime.exists():
        raise RuntimeError("Port settings require a running Streamlit application.")
    preferred = validate_port(port)
    if not isinstance(allow_fallback, bool):
        raise ValueError("Fallback must be enabled or disabled.")
    resource = ensure_streamlit_browser_bridge()
    with resource.lock:
        if resource.environment_override or os.environ.get(PORT_ENV, "").strip():
            raise RuntimeError(f"Clear {PORT_ENV} and restart Streamlit to change the port here.")
        old = resource.runtime
        preferences = BridgePortPreferences(preferred, allow_fallback)
        new = _start_for_preferences(preferences, remember=False, current=old)
        try:
            save_bridge_port_preferences(preferences, new.port)
        except Exception:
            if new is not old:
                new.stop()
            raise
        resource.runtime = new
        resource.preferences = BridgePortPreferences(preferred, allow_fallback, new.port)
        resource.error = ""
        if old is not None and old is not new:
            try:
                old.stop()
            except Exception as exc:
                resource.error = f"New bridge is running, but the old listener could not be stopped: {exc}. Restart Streamlit to clean up."
        return resource


def rotate_streamlit_browser_bridge_token() -> str:
    """Rotate the persistent token and update the live server immediately."""
    resource = ensure_streamlit_browser_bridge()
    with resource.lock:
        if not resource.running or resource.runtime is None:
            raise RuntimeError(resource.error or "Browser bridge is not running.")
        token = rotate_browser_bridge_token()
        resource.runtime.update_token(token)
        return token
