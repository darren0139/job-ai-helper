"""Durable scheduling for Phase 9F. Application records remain in Phase 9F."""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
from time import sleep, time
import traceback
from uuid import uuid4


MAX_ACTIVE_WORKERS = 1
_SCHEMA_READY = {}
_SCHEMA_READY_LOCK = threading.Lock()


class BackgroundJobStopped(Exception):
    pass


class BackgroundFailure(ValueError):
    """Internal diagnostic with an allowlisted operation and dependency names."""
    def __init__(self, code, dependencies=""):
        self.code = code
        self.dependencies = dependencies
        super().__init__(code)


FAILURE_MESSAGES = {
    "submission_acknowledgement_required": "This queued generation lacks a recorded acknowledgement. Submit it explicitly again if needed.",
    "request_dependencies_changed": "Saved tailoring dependencies changed after submission.",
    "publication_dependencies_changed": "Tailoring dependencies changed during publication.",
    "submitted_draft_changed": "The submitted draft changed before fitting.",
    "background_fit_draft_changed": "The target draft changed during background fitting.",
    "uncertain_model_retry_acknowledgement_required": "A prior model attempt needs an explicit retry decision.",
    "model_response_unrecoverable": "A model response could not be saved. Review recovery before retrying.",
}

SAFE_EXCEPTION_MESSAGES = {
    "Warm-start source changed after receipt authentication",
    "Warm-start fitting snapshot is unavailable",
    "Warm-start document could not be rendered",
    "Warm-start document no longer fits one page",
    "b246_project_header_layout_locked",
    "live_phase8_document_identity_failed",
}


def _failure_diagnostic(job, exc):
    code = getattr(exc, "code", type(exc).__name__)
    if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,89}", code):
        code = type(exc).__name__
    request = job["request"]
    return code, {
        "job_id": job["id"], "attempt_id": job["owner"], "application_id": job["application_id"],
        "execution_id": (request.get("context") or {}).get("execution_id"),
        "requested_generation_id": request.get("generation_id"),
        "exception": type(exc).__name__, "code": code,
        "message": FAILURE_MESSAGES.get(code) or (
            str(exc) if type(exc) is ValueError and str(exc) in SAFE_EXCEPTION_MESSAGES else
            "The operation failed. See the sanitized traceback for its origin."),
        "changed_dependencies": exc.dependencies if isinstance(exc, BackgroundFailure) else "",
        "paid_generation_requested": not bool(request.get("generation_id")),
        "recovery": ("Review saved drafts and stage receipts before retrying. A new generation may require a paid request."
                     if not request.get("generation_id") else
                     "Review the requested saved draft and stage receipts before retrying the fit."),
        "traceback": [
            {"file": Path(frame.filename).name, "line": frame.lineno, "operation": frame.name}
            for frame in traceback.extract_tb(exc.__traceback__, limit=-12)
        ],
    }


class BackgroundJobs:
    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.path = self.workspace.with_suffix(self.workspace.suffix + ".tailoring-jobs.sqlite3")

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=8)) as con, con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN IMMEDIATE")
            yield con

    def _ensure_schema(self, *, create=False):
        """Create or upgrade only the private queue store's telemetry columns."""
        if not self.path.is_file() and not create:
            return
        key = str(self.path)
        stat = self.path.stat() if self.path.is_file() else None
        marker = (stat.st_dev, stat.st_ino) if stat else None
        if marker is not None and _SCHEMA_READY.get(key) == marker:
            return
        with _SCHEMA_READY_LOCK:
            stat = self.path.stat() if self.path.is_file() else None
            marker = (stat.st_dev, stat.st_ino) if stat else None
            if marker is not None and _SCHEMA_READY.get(key) == marker:
                return
            with self.transaction() as con:
                con.execute("""CREATE TABLE IF NOT EXISTS jobs (
                    sequence INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL,
                    application_id INTEGER NOT NULL, request TEXT NOT NULL,
                    status TEXT NOT NULL, stage TEXT NOT NULL,
                    submitted REAL NOT NULL, started REAL, ended REAL,
                    owner TEXT, result_generation_id TEXT, error_code TEXT, partial_usage TEXT,
                    cancel_requested REAL, stage_started REAL, stage_seconds TEXT,
                    progress_json TEXT, outcome_json TEXT
                )""")
                columns = {row[1] for row in con.execute("PRAGMA table_info(jobs)")}
                for name in ("progress_json", "outcome_json"):
                    if name not in columns:
                        con.execute(f"ALTER TABLE jobs ADD COLUMN {name} TEXT")
                con.execute("CREATE UNIQUE INDEX IF NOT EXISTS active_application "
                            "ON jobs(application_id) WHERE ended IS NULL")
                con.execute("CREATE INDEX IF NOT EXISTS job_history "
                            "ON jobs(application_id, sequence DESC)")
            stat = self.path.stat()
            _SCHEMA_READY[key] = (stat.st_dev, stat.st_ino)

    def submit(self, application_id, request):
        self._ensure_schema(create=True)
        with self.transaction() as con:
            active = con.execute(
                "SELECT id FROM jobs WHERE application_id=? AND ended IS NULL",
                (application_id,),
            ).fetchone()
            if active:
                return active["id"], False
            job_id = uuid4().hex
            con.execute("""INSERT INTO jobs(id, application_id, request, status, stage, submitted)
                          VALUES (?, ?, ?, 'queued', 'queued', ?)""",
                        (job_id, application_id, json.dumps(request, sort_keys=True), time()))
            return job_id, True

    def latest(self, application_id):
        if not self.path.is_file():
            return None
        self._ensure_schema()
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
            con.row_factory = sqlite3.Row
            row = con.execute("""SELECT sequence, id, application_id, request, status, stage, submitted, started, ended,
                                        result_generation_id, error_code, partial_usage,
                                        cancel_requested, stage_seconds, progress_json, outcome_json
                                 FROM jobs WHERE application_id=? ORDER BY sequence DESC LIMIT 1""",
                              (application_id,)).fetchone()
            if not row:
                return None
            result = dict(row)
            try:
                result["request"] = json.loads(result.get("request") or "{}")
            except (TypeError, ValueError):
                result["request"] = {}
            result["operation"] = (
                "projects_skills" if result["request"].get("generate_only") else
                "fit_existing_draft" if result["request"].get("generation_id") else "generate_fit"
            )
            if result["status"] == "queued":
                result["queue_position"] = 1 + int(con.execute(
                    "SELECT COUNT(*) FROM jobs WHERE status='queued' AND sequence<?", (result["sequence"],)
                ).fetchone()[0])
            else:
                result["queue_position"] = None
            for key in ("progress_json", "outcome_json"):
                try:
                    result[key.removesuffix("_json")] = json.loads(result.pop(key) or "{}")
                except (TypeError, ValueError):
                    result[key.removesuffix("_json")] = {}
            if row["error_code"] and con.execute(
                "SELECT 1 FROM sqlite_master WHERE name='job_failure_diagnostics' AND type='table'"
            ).fetchone():
                diagnostic = con.execute("SELECT diagnostic FROM job_failure_diagnostics WHERE job_id=?",
                                         (row["id"],)).fetchone()
                if diagnostic:
                    result["failure"] = json.loads(diagnostic[0])
            return result

    def claim(self):
        self._ensure_schema()
        with self.transaction() as con:
            if con.execute("SELECT COUNT(*) FROM jobs WHERE owner IS NOT NULL AND ended IS NULL").fetchone()[0] >= MAX_ACTIVE_WORKERS:
                return None
            row = con.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY sequence LIMIT 1").fetchone()
            if not row:
                return None
            owner = uuid4().hex
            now = time()
            con.execute("""UPDATE jobs SET status='running', stage='validating', owner=?,
                                          started=?, stage_started=?
                           WHERE id=?""", (owner, now, now, row["id"]))
            return {**dict(row), "owner": owner, "request": json.loads(row["request"])}

    def has_queued_work(self):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as con:
            return con.execute("SELECT 1 FROM jobs WHERE status='queued' LIMIT 1").fetchone() is not None

    def has_active_work(self):
        if not self.path.is_file():
            return False
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as con:
            return con.execute("SELECT 1 FROM jobs WHERE ended IS NULL LIMIT 1").fetchone() is not None

    def completed_request(self, application_id, job_id):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as con:
            row = con.execute("""SELECT request, result_generation_id FROM jobs
                                 WHERE application_id=? AND id=? AND status='completed'""",
                              (application_id, job_id)).fetchone()
            return (json.loads(row[0]), row[1]) if row and row[1] else (None, None)

    def require_owner(self, con, job):
        row = con.execute("SELECT status, ended FROM jobs WHERE id=? AND owner=?",
                          (job["id"], job["owner"])).fetchone()
        if not row or row["ended"] is not None:
            raise BackgroundJobStopped("ownership_lost")
        return row["status"]

    def cancel(self, application_id, job_id):
        with self.transaction() as con:
            now = time()
            con.execute("""UPDATE jobs SET status='cancelled', ended=?, cancel_requested=?
                           WHERE application_id=? AND id=? AND status='queued'""",
                        (now, now, application_id, job_id))
            con.execute("""UPDATE jobs SET status='cancellation_requested', cancel_requested=?
                           WHERE application_id=? AND id=? AND status='running'""",
                        (now, application_id, job_id))
            row = con.execute("SELECT status FROM jobs WHERE application_id=? AND id=?",
                              (application_id, job_id)).fetchone()
            return row["status"] if row else None

    def stop_requested(self, job):
        with self.cancellation_probe(job) as check:
            return check()

    @contextmanager
    def cancellation_probe(self, job):
        """Reuse a transaction-free, read-only connection within one worker."""
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            yield lambda: self.require_owner(con, job) == "cancellation_requested"

    @contextmanager
    def publication(self, job):
        # Serialize cancellation with the short authoritative save. A job's
        # completed fit can remain durable when later Best-of work is cancelled.
        with self.transaction() as con:
            if self.require_owner(con, job) == "cancellation_requested":
                raise BackgroundJobStopped("cancelled")
            yield

    def stage(self, job, stage):
        with self.transaction() as con:
            self.require_owner(con, job)
            now = time()
            history = self._elapsed_stages(con, job["id"], now)
            con.execute("UPDATE jobs SET stage=?, stage_started=?, stage_seconds=? WHERE id=?",
                        (stage, now, history, job["id"]))

    def progress(self, job, *, message, completed=(), pending=(), metrics=None, force=False):
        """Persist one bounded, content-free progress snapshot for both UI surfaces."""
        message = " ".join(str(message or "").split())[:220]
        completed = [str(value)[:48] for value in list(completed or ())[:16]]
        pending = [str(value)[:48] for value in list(pending or ())[:16]]
        safe_metrics = {}
        for key, value in (metrics or {}).items():
            if not isinstance(key, str) or not key.replace("_", "").isalnum():
                continue
            if isinstance(value, (int, float, bool)) and not isinstance(value, complex):
                safe_metrics[key[:48]] = value
            elif isinstance(value, str):
                safe_metrics[key[:48]] = " ".join(value.split())[:100]
            if len(safe_metrics) >= 20:
                break
        snapshot = {"message": message, "completed_stages": completed,
                    "pending_stages": pending, "metrics": safe_metrics,
                    "updated": time()}
        encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
        with self.transaction() as con:
            row = con.execute("SELECT status, progress_json FROM jobs WHERE id=? AND owner=?",
                              (job["id"], job["owner"])).fetchone()
            if not row or row["status"] not in ("running", "cancellation_requested"):
                raise BackgroundJobStopped("ownership_lost")
            if not force:
                try:
                    previous = json.loads(row["progress_json"] or "{}")
                except (TypeError, ValueError):
                    previous = {}
                if time() - float(previous.get("updated") or 0) < 0.35:
                    return False
            con.execute("UPDATE jobs SET progress_json=? WHERE id=?", (encoded, job["id"]))
        return True

    def record_outcome(self, job, outcome):
        """Save a minimized result comparison; never stores résumé wording."""
        encoded = json.dumps(outcome or {}, sort_keys=True, separators=(",", ":"))
        with self.transaction() as con:
            self.require_owner(con, job)
            con.execute("UPDATE jobs SET outcome_json=? WHERE id=?", (encoded[:24000], job["id"]))

    @staticmethod
    def _elapsed_stages(con, job_id, now):
        row = con.execute("SELECT stage, stage_started, stage_seconds FROM jobs WHERE id=?", (job_id,)).fetchone()
        history = json.loads(row["stage_seconds"] or "{}")
        if row["stage_started"] is not None:
            key = row["stage"]
            history[key] = round(history.get(key, 0) + max(0, now - row["stage_started"]), 3)
        return json.dumps(history)

    def record_partial_usage(self, job, usage):
        with self.transaction() as con:
            self.require_owner(con, job)
            con.execute("UPDATE jobs SET partial_usage=? WHERE id=?", (json.dumps(usage), job["id"]))

    def finish(self, job, *, status, result=None, error=None, diagnostic=None):
        with self.transaction() as con:
            current = self.require_owner(con, job)
            if current == "cancellation_requested" and status in ("completed", "cancelled"):
                status, result, error = "cancelled", None, None
            now = time()
            history = self._elapsed_stages(con, job["id"], now)
            con.execute("""UPDATE jobs SET status=?, ended=?, result_generation_id=?, error_code=?,
                                          stage_seconds=? WHERE id=?""",
                        (status, now, result, error, history, job["id"]))
            if diagnostic is not None:
                stage = con.execute("SELECT stage FROM jobs WHERE id=?", (job["id"],)).fetchone()[0]
                diagnostic = {**diagnostic, "stage": stage, "last_completed_stages": list(json.loads(history))[:-1]}
                con.execute("""CREATE TABLE IF NOT EXISTS job_failure_diagnostics
                               (job_id TEXT PRIMARY KEY, diagnostic TEXT NOT NULL)""")
                con.execute("INSERT INTO job_failure_diagnostics VALUES (?, ?)",
                            (job["id"], json.dumps(diagnostic)))

    def interrupt_abandoned(self):
        # Called only under the process-liveness lock. A slow live worker
        # continues to hold that lock regardless of model or renderer time.
        with self.transaction() as con:
            con.execute("""UPDATE jobs SET status='interrupted', ended=?, error_code='worker_exited'
                           WHERE owner IS NOT NULL AND ended IS NULL""", (time(),))

    @contextmanager
    def worker_lock(self):
        # Kernel releases this lock if the process exits. This is liveness
        # evidence, while the SQLite claim is the authority for each attempt.
        with self.path.with_suffix(".lock.sqlite3").open("a+b") as lock:
            lock.seek(0)
            if not lock.read(1):
                lock.write(b"\0")
                lock.flush()
            lock.seek(0)
            if os.name == "nt":
                import msvcrt
                acquire = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                acquire = lambda: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                acquire()
            except OSError as exc:
                if exc.errno not in (11, 13, 36):
                    raise
                yield False
            else:
                yield True

    def drain(self, execute):
        if not self.path.is_file():
            return
        with self.worker_lock() as acquired:
            if not acquired:
                return
            self.interrupt_abandoned()
            while (job := self.claim()) is not None:
                try:
                    result = execute(self, job)
                except BackgroundJobStopped as exc:
                    if str(exc) != "ownership_lost":
                        self.finish(job, status="cancelled")
                except Exception as exc:
                    code, diagnostic = _failure_diagnostic(job, exc)
                    self.finish(job, status=("recovery_required" if code in {
                        "uncertain_model_retry_acknowledgement_required", "model_response_unrecoverable",
                    } else "failed"), error=code, diagnostic=diagnostic)
                else:
                    self.finish(job, status="completed", result=result)


_threads = {}
_threads_lock = threading.Lock()


def start_worker(queue, execute):
    """Start or wake the server-owned worker independently of the browser."""
    with _threads_lock:
        thread = _threads.get(queue.path)
        if thread is not None and thread.is_alive():
            return thread
        thread = threading.Thread(target=_serve, args=(queue, execute), daemon=True,
                                  name="phase9f-tailoring-worker")
        _threads[queue.path] = thread
        thread.start()
        return thread


def _serve(queue, execute):
    try:
        while True:
            queue.drain(execute)
            with _threads_lock:
                if not queue.has_queued_work():
                    _threads.pop(queue.path, None)
                    return
            sleep(0.25)
    finally:
        with _threads_lock:
            if _threads.get(queue.path) is threading.current_thread():
                _threads.pop(queue.path, None)
