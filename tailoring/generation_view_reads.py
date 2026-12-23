"""Bounded display-only generation catalogues with SQLite freshness checks."""

from collections import OrderedDict
from copy import deepcopy
from pathlib import Path
import sqlite3
from threading import RLock
from weakref import finalize

import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx

from database import tailoring_version_manager
from database.tailoring_generation_control import list_tailoring_generation_summaries
from tailoring.ui_timing import ui_timing_event


_STATE_KEY = "_generation_view_reads"
_SESSION_KEY = "_generation_catalogues"
_UNKNOWN_RUN = object()
_MAX_CATALOGUES = 4
_MAX_CACHED_ROWS = 64


class _SessionCatalogues:
    """One transaction-free, read-only connection observes external commits."""

    def __init__(self, identity):
        self.identity = identity
        self.lock = RLock()
        self.entries = OrderedDict()
        self.version = None
        connection = sqlite3.connect(identity[0].as_uri() + "?mode=ro", uri=True,
                                     timeout=0.1, check_same_thread=False, isolation_level=None)
        self.connection = connection
        self.close = finalize(self, connection.close)

    def load(self, app_id, marker):
        with self.lock:
            version = self.connection.execute("PRAGMA data_version").fetchone()[0]
            if self.version != (marker, version):
                if self.version is not None:
                    reason = "generation_mutation" if self.version[0] is not marker else "workspace_commit"
                    ui_timing_event("generation_view_catalogue", f"result=invalidated reason={reason}")
                self.entries.clear()
                self.version = marker, version
            if app_id in self.entries:
                self.entries.move_to_end(app_id)
                return self.entries[app_id], "session_reused"
            rows = list_tailoring_generation_summaries(app_id)
            # Skip publishing a catalogue if a concurrent writer committed during the read.
            if (len(rows) <= _MAX_CACHED_ROWS
                    and self.connection.execute("PRAGMA data_version").fetchone()[0] == version
                    and tailoring_version_manager.generation_view_marker() is marker):
                self.entries[app_id] = rows
                if len(self.entries) > _MAX_CATALOGUES:
                    self.entries.popitem(last=False)
            return rows, "loaded"


def _session_rows(identity, app_id, marker):
    workspace = st.session_state.get(_SESSION_KEY)
    try:
        if workspace is None or workspace.identity != identity:
            workspace = _SessionCatalogues(identity)
            st.session_state[_SESSION_KEY] = workspace
        return workspace.load(app_id, marker)
    except sqlite3.Error:
        st.session_state.pop(_SESSION_KEY, None)
        ui_timing_event("generation_view_catalogue", "result=fallback reason=freshness_unavailable")
        return list_tailoring_generation_summaries(app_id), "loaded"


def begin_generation_view_reads():
    st.session_state[_STATE_KEY] = {}


def display_generations(application_id, *, full_reader):
    """Summaries are for selection/labels only. Action APIs keep using full reads.

    Independent component callers still receive ordinary full records when
    invoked outside the Application Session render.
    """
    app_id = int(application_id)
    ctx = get_script_run_ctx(suppress_warning=True)
    # Streamlit 1.58 sets this to None for a full script run and supplies
    # fragment IDs for a fragment-only rerun. It is an internal signal,
    # so only a positively identified full run can reuse the catalogue.
    if getattr(ctx, "fragment_ids_this_run", _UNKNOWN_RUN) is not None:
        return full_reader(app_id)
    snapshot = st.session_state.get(_STATE_KEY)
    if snapshot is None:
        return full_reader(app_id)
    marker = tailoring_version_manager.generation_view_marker()
    db = Path(tailoring_version_manager.DB_PATH).resolve()
    stat = db.stat() if db.is_file() else None
    key = (db, (stat.st_dev, stat.st_ino) if stat else None, app_id)
    cached = snapshot.get(key)
    if cached is None or cached[0] is not marker:
        rows, result = (_session_rows(key[:2], app_id, marker) if stat is not None
                        else (list_tailoring_generation_summaries(app_id), "loaded"))
        if result == "session_reused":
            # File availability can change independently of the workspace DB.
            rows = [{**row, **{path: tailoring_version_manager._existing_path(row[f"stored_{path}"])
                               for path in ("docx_path", "pdf_path")}} for row in rows]
        cached = marker, rows
        snapshot[key] = cached
        ui_timing_event("generation_view_catalogue", f"result={result}")
    else:
        ui_timing_event("generation_view_catalogue", "result=reused")
    return deepcopy(cached[1])
