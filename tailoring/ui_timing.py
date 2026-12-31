"""Opt-in UI timings and bounded, session-local diagnostics."""

from contextlib import contextmanager
from datetime import datetime
import os
import sys
from threading import Lock, get_ident, local
from time import perf_counter


TIMING_ENV = "JOB_AI_HELPER_UI_TIMING"
PROFILE_ENV = "JOB_AI_HELPER_UI_PROFILE"
PREFERENCES_KEY = "_ui_diagnostic_preferences"
LOG_KEY = "_ui_diagnostic_log"
LOG_ERROR_KEY = "_ui_diagnostic_log_unavailable"
PROFILE_USED_KEY = "_ui_diagnostic_profile_used"
MAX_LOG_BYTES = 256 * 1024
_outside_session = local()

# UI targets are real timed_ui_call or profile-enabled scope names. The
# environment can still select any exact instrumented stage.
PROFILE_TARGETS = {
    "startup_schema_and_session": "Startup schema and session initialization",
    "application_list_read": "Application list read",
    "workspace_context_read": "Workspace context",
    "saved_score_projection": "Saved score projection",
    "saved_session_restore": "Saved session restoration",
    "session_workflow_overview": "Workflow overview",
    "session_blueprint_currentness": "Blueprint currentness",
    "session_source_synchronization": "Source synchronization",
    "session_tailoring_workspace": "Tailoring workspace",
    "session_generation_controls": "Generation controls",
    "generation_summary_query": "Projected generation query",
    "generation_summary_decode": "Projected generation decode",
    "generation_list_fetch": "Full generation fetch",
    "generation_list_deserialize": "Full generation deserialization",
    "saved_generations_read": "Saved generations read",
    "phase8_receipt_currentness": "Phase 8 receipt currentness",
    "phase8_results_render": "Phase 8 results rendering",
    "session_final_evidence_audit": "Final evidence audit",
    "application_cache_fragment": "Contextual cache panel",
    "cache_availability_counts": "Cache inventory counts",
    "cache_view_facets": "Cache layer and source counts",
    "cache_exact_jd_page": "Exact JD cache page",
    "cache_shared_page": "Shared profile cache page",
    "cache_global_page": "Global cache page",
}


def _session_state():
    # This module also runs in CLI tools. Keep the Streamlit dependency lazy.
    streamlit = sys.modules.get("streamlit")
    runner = sys.modules.get("streamlit.runtime.scriptrunner")
    if streamlit is not None and runner is not None and runner.get_script_run_ctx(suppress_warning=True) is not None:
        return streamlit.session_state
    return None


def effective_diagnostics(preferences):
    master = bool(preferences.get("enabled"))
    timing_override = os.environ.get(TIMING_ENV)
    profile_override = os.environ.get(PROFILE_ENV)
    return (
        timing_override == "1" if timing_override is not None else master and bool(preferences.get("timing")),
        (profile_override.strip() or None) if profile_override is not None
        else preferences.get("profile") if master else None,
        master and bool(preferences.get("file")),
    )


def timing_enabled():
    override = os.environ.get(TIMING_ENV)
    if override is not None:
        return override == "1"
    state = _session_state()
    preferences = state.get(PREFERENCES_KEY, {}) if state is not None else {}
    return bool(preferences.get("enabled") and preferences.get("timing"))


def _arm_once(state, target):
    if state is None:
        if getattr(_outside_session, "used_target", None) == target:
            return False
        _outside_session.used_target = target
    else:
        if state.get(PROFILE_USED_KEY) == target:
            return False
        state[PROFILE_USED_KEY] = target
    return True


def start_ui_timing(stage, *, allow_profile=False):
    state = _session_state()
    preferences = state.get(PREFERENCES_KEY, {}) if state is not None else {}
    timing, target, to_file = effective_diagnostics(preferences)
    profile = allow_profile and target == stage and sys.getprofile() is None and _arm_once(state, target)
    if not timing and not profile:
        return None
    started = perf_counter()
    sink = state if to_file else None
    _report(stage, "started", sink)
    profiler = None
    if profile:
        import cProfile
        profiler = cProfile.Profile()
        profiler.enable()
    return started, profiler, sink


def finish_ui_timing(stage, started):
    if started is not None:
        timestamp, profiler, sink = started
        if profiler is not None:
            profiler.disable()
        _report(stage, f"ended elapsed_ms={(perf_counter() - timestamp) * 1000:.1f}", sink)
        if profiler is not None:
            _report_profile(stage, profiler, sink)


def _report_profile(stage, profiler, sink):
    import pstats
    from pathlib import Path

    entries = pstats.Stats(profiler).stats.items()
    for metric, index in (("cumulative", 3), ("self", 2)):
        for (path, line, name), stats in sorted(entries, key=lambda item: item[1][index], reverse=True)[:15]:
            filename = Path(path).name
            # Profile output contains identifiers only. Built-in repr strings
            # and unusual file names can carry arbitrary text.
            label = filename if filename.endswith(".py") and filename[:-3].isidentifier() else "internal"
            function = name if name.isidentifier() else "internal"
            _report(stage, f"profile={metric} function={label}:{line}:{function} "
                           f"calls={stats[1]} total_ms={stats[index] * 1000:.1f}", sink)


@contextmanager
def profiled_ui_scope(stage):
    started = start_ui_timing(stage, allow_profile=True)
    try:
        yield
    finally:
        finish_ui_timing(stage, started)


def timed_ui_call(stage, function, *args, **kwargs):
    started = start_ui_timing(stage, allow_profile=True)
    try:
        return function(*args, **kwargs)
    finally:
        finish_ui_timing(stage, started)


def _report(stage, event, sink=None):
    line = f"{datetime.now().isoformat(timespec='milliseconds')} ui_timing thread={get_ident()} stage={stage} {event}"
    try:
        print(line, flush=True)
    except OSError:
        pass
    if sink is not None:
        _write_log(sink, (line + "\n").encode("utf-8"))


class _DiagnosticLog:
    def __init__(self):
        from tempfile import TemporaryFile

        self.stream = TemporaryFile(mode="w+b")
        self.lock = Lock()

    def write(self, line):
        with self.lock:
            self.stream.seek(0, os.SEEK_END)
            if self.stream.tell() + len(line) > MAX_LOG_BYTES:
                self.stream.seek(0)
                self.stream.truncate()
            self.stream.write(line)
            self.stream.flush()

    def read(self):
        with self.lock:
            self.stream.seek(0)
            return self.stream.read(MAX_LOG_BYTES)

    def close(self):
        with self.lock:
            self.stream.close()


def _write_log(state, line):
    if not line or len(line) > MAX_LOG_BYTES or state.get(LOG_ERROR_KEY):
        return
    try:
        log = state.get(LOG_KEY)
        if log is None:
            log = state[LOG_KEY] = _DiagnosticLog()
        log.write(line)
    except (OSError, ValueError):
        state[LOG_ERROR_KEY] = True


def read_diagnostic_log(state):
    log = state.get(LOG_KEY)
    if log is None:
        return b""
    try:
        return log.read()
    except (OSError, ValueError):
        return b""


def clear_diagnostic_log(state):
    log = state.pop(LOG_KEY, None)
    state.pop(LOG_ERROR_KEY, None)
    if log is not None:
        try:
            log.close()
        except OSError:
            pass


def ui_timing_event(stage, event):
    state = _session_state()
    timing, _, to_file = effective_diagnostics(state.get(PREFERENCES_KEY, {}) if state is not None else {})
    if not timing:
        return False
    _report(stage, event, state if to_file else None)
    return True
