"""Local configuration and SQLite maintenance for the Evidence Intelligence tables."""
from dataclasses import dataclass, asdict
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4


@dataclass(frozen=True)
class LayerLimits:
    payload_bytes: int
    entries: int
    item_bytes: int
    input_bytes: int


MIB = 1024 * 1024
DEFAULTS = {
    "evidence_intelligence_v1": LayerLimits(32 * MIB, 8192, 256 * 1024, 256 * 1024),
    "evidence_relationships_v1": LayerLimits(2 * MIB, 65536, 64, 64 * 1024),
    "requirement_screening_v1": LayerLimits(8 * MIB, 32768, 4096, 16 * 1024),
    "optimizer_candidate_keyword_v1": LayerLimits(8 * MIB, 2048, 128 * 1024, 512 * 1024),
}
DEFAULT_TOTAL_BYTES = 36 * MIB
OPTIMIZATION_CAPACITY = {
    "entries": (512, 128, 2048),
    "payload_bytes": (MIB, 128 * 1024, 4 * MIB),
    "registry_labels": (4096, 1024, 8192),
}


def validate_optimization_capacity(values):
    if type(values) is not dict or values.keys() - OPTIMIZATION_CAPACITY.keys():
        raise ValueError("Invalid optimization capacity settings")
    result = {}
    for name, (default, low, high) in OPTIMIZATION_CAPACITY.items():
        value = values.get(name, default)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"Invalid optimization capacity: {name}")
        result[name] = value
    return result

META = "evidence_cache_maintenance_v1"
TOTALS = "evidence_cache_totals_v1"
ENTRY_METADATA = ("jd_sha256", "base_sha256", "record_id", "label")
OPT_IN_FLAGS = {
    "requirement_screening_v1": "JOB_AI_HELPER_REQUIREMENT_SCREENING_CACHE",
    "optimizer_candidate_keyword_v1": "JOB_AI_HELPER_CANDIDATE_KEYWORD_CACHE",
}
NATIVE_LAYER_DEFAULTS = {"pdf_cache": True, "layout_cache": True}


def enabled(settings, table):
    flag = OPT_IN_FLAGS.get(table)
    if flag and flag in os.environ:
        return os.environ[flag] == "1"
    return settings["enabled"].get(table, table != "requirement_screening_v1")


def workspace_enabled(settings=None):
    return (os.environ.get("JOB_AI_HELPER_EVIDENCE_CACHE", "on").strip().lower() not in {"0", "off", "false", "no"}
            and os.environ.get("JOB_AI_HELPER_OFFLINE_REPLAY") != "1"
            and (settings is None or settings.get("persistent_enabled", True)))


def native_workspace_enabled(settings):
    return (settings["persistent_enabled"]
            and os.environ.get("JOB_AI_HELPER_NATIVE_RENDER_CACHE", "on").strip().lower()
            not in {"0", "off", "false", "no"})


def native_enabled(settings, table):
    return native_workspace_enabled(settings) and settings["enabled"].get(table, NATIVE_LAYER_DEFAULTS[table])


def settings_path(cache_path):
    return Path(cache_path).with_suffix(".evidence.json")


def default_settings():
    return {"total_payload_bytes": DEFAULT_TOTAL_BYTES, "enabled": {}, "persistent_enabled": True,
            "layers": {name: asdict(limits) for name, limits in DEFAULTS.items()},
            "optimization_capacity": validate_optimization_capacity({})}


def validate_settings(settings):
    """Merge sparse overrides and reject invalid settings before any write."""
    result = default_settings()
    if type(settings) is not dict or settings.keys() - result.keys():
        raise ValueError("Invalid Evidence Intelligence settings")
    result["optimization_capacity"] = validate_optimization_capacity(settings.get("optimization_capacity", {}))
    layers = settings.get("layers", {})
    if type(layers) is not dict or layers.keys() - DEFAULTS.keys():
        raise ValueError("Unknown Evidence Intelligence layer")
    result["total_payload_bytes"] = settings.get("total_payload_bytes", DEFAULT_TOTAL_BYTES)
    result["persistent_enabled"] = settings.get("persistent_enabled", True)
    if type(result["persistent_enabled"]) is not bool:
        raise ValueError("Invalid persistent cache switch")
    switches = settings.get("enabled", {})
    if (type(switches) is not dict or switches.keys() - (DEFAULTS.keys() | NATIVE_LAYER_DEFAULTS.keys())
            or any(type(value) is not bool for value in switches.values())):
        raise ValueError("Invalid Evidence Intelligence enable settings")
    result["enabled"] = dict(switches)
    for name, fields in layers.items():
        if type(fields) is not dict or fields.keys() - result["layers"][name].keys():
            raise ValueError(f"Invalid limits for {name}")
        result["layers"][name].update(fields)
    numbers = [result["total_payload_bytes"], *(v for layer in result["layers"].values() for v in layer.values())]
    if any(type(number) is not int or not 0 < number <= 2**53 - 1 for number in numbers):
        raise ValueError("Evidence Intelligence limits must be positive integers")
    return result


def load_settings(cache_path):
    try:
        return validate_settings(json.loads(settings_path(cache_path).read_text(encoding="utf-8")))
    except (FileNotFoundError, NotADirectoryError):
        return default_settings()


def save_settings(cache_path, settings):
    """Atomically replace local settings. New cache objects pick up the change."""
    checked = validate_settings(settings)
    path = settings_path(cache_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        staging.write_text(json.dumps(checked, indent=2) + "\n", encoding="utf-8")
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)
    return checked


def epoch(con):
    try:
        return con.execute(f"SELECT epoch FROM {META} WHERE id=1").fetchone()[0]
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            return 0
        raise


def initialize_metadata(con):
    con.execute(f"CREATE TABLE IF NOT EXISTS {META} (id INTEGER PRIMARY KEY, epoch INTEGER NOT NULL)")
    con.execute(f"INSERT OR IGNORE INTO {META} VALUES (1, 0)")
    con.execute(f"""CREATE TABLE IF NOT EXISTS {TOTALS} (
        layer TEXT PRIMARY KEY, entries INTEGER NOT NULL, bytes INTEGER NOT NULL)""")


def existing_layers(con):
    return [name for (name,) in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'") if name in DEFAULTS]


def migrate_layer(con, table):
    """Preserve the v1 key and payload. Legacy usage starts at write time."""
    columns = {col[1] for col in con.execute(f"PRAGMA table_info({table})")}
    for column in ENTRY_METADATA:
        if column not in columns:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
    con.execute(f"CREATE INDEX IF NOT EXISTS {table}_jd_scope ON {table} (profile,jd_sha256) WHERE jd_sha256 IS NOT NULL")
    if con.execute(f"SELECT 1 FROM {TOTALS} WHERE layer=?", (table,)).fetchone():
        return
    if "last_used" not in columns:
        con.execute(f"ALTER TABLE {table} ADD COLUMN last_used REAL")
    con.execute(f"DROP INDEX IF EXISTS {table.removesuffix('_v1')}_age_v1")
    con.execute(f"CREATE INDEX IF NOT EXISTS {table}_inventory ON {table} (profile,written DESC,key)")
    con.execute(f"""INSERT INTO {TOTALS}
        SELECT ?, COUNT(*), COALESCE(SUM(size), 0) FROM {table}""", (table,))
    for action, change in (
        ("INSERT", "entries=entries+1, bytes=bytes+NEW.size"),
        ("DELETE", "entries=entries-1, bytes=bytes-OLD.size"),
        ("UPDATE OF size", "bytes=bytes+NEW.size-OLD.size"),
    ):
        name = action.split()[0].lower()
        con.execute(f"""CREATE TRIGGER {table}_usage_{name} AFTER {action} ON {table}
            BEGIN UPDATE {TOTALS} SET {change} WHERE layer='{table}'; END""")


def enforce_budgets(con, settings):
    """Rank within profiles first, then favor recently used rows at each rank."""
    totals = {table: (count, size) for table, count, size in con.execute(f"SELECT * FROM {TOTALS}")}
    removed = {"layer_capacity": 0, "overall_capacity": 0}
    for table, (count, size) in totals.items():
        limits = settings["layers"][table]
        if count <= limits["entries"] and size <= limits["payload_bytes"]:
            continue
        con.execute(f"""WITH ranked AS (
            SELECT key,size,COALESCE(last_used,written) AS used,
                   ROW_NUMBER() OVER(PARTITION BY profile ORDER BY COALESCE(last_used,written) DESC,key) AS rank
            FROM {table}
        ), budget AS (
            SELECT key, ROW_NUMBER() OVER priority AS position, SUM(size) OVER priority AS bytes
            FROM ranked WINDOW priority AS (ORDER BY rank,used DESC,key ROWS UNBOUNDED PRECEDING)
        ) DELETE FROM {table} WHERE key IN (SELECT key FROM budget WHERE position>? OR bytes>?)""",
            (limits["entries"], limits["payload_bytes"]))
        removed["layer_capacity"] += con.execute("SELECT changes()").fetchone()[0]

    if con.execute(f"SELECT COALESCE(SUM(bytes),0) FROM {TOTALS}").fetchone()[0] <= settings["total_payload_bytes"]:
        return removed
    tables = [table for table in totals if table in DEFAULTS]
    combined = " UNION ALL ".join(
        f"SELECT '{table}' AS layer,key,profile,size,COALESCE(last_used,written) AS used FROM {table}"
        for table in tables)
    con.execute("CREATE TEMP TABLE IF NOT EXISTS evidence_evictions (layer TEXT, key TEXT)")
    con.execute(f"""INSERT INTO evidence_evictions
        WITH ranked AS (
            SELECT *, ROW_NUMBER() OVER(PARTITION BY profile ORDER BY used DESC,layer,key) AS rank
            FROM ({combined})
        ), budget AS (
            SELECT layer,key,SUM(size) OVER(ORDER BY rank,used DESC,layer,key ROWS UNBOUNDED PRECEDING) AS bytes
            FROM ranked
        ) SELECT layer,key FROM budget WHERE bytes>?""", (settings["total_payload_bytes"],))
    for table in tables:
        removed["overall_capacity"] += con.execute(
            f"DELETE FROM {table} WHERE key IN (SELECT key FROM evidence_evictions WHERE layer=?)", (table,)).rowcount
    con.execute("DROP TABLE evidence_evictions")
    return removed
