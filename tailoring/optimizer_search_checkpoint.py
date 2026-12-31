"""Disposable, versioned continuation state for the existing complete joint search."""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3
import time
import zlib

from resume_builder.native_render_cache_b230 import _json_hash

VERSION = "complete-joint-checkpoint-v2"
MAX_CONTEXTS = 12
MAX_AGE = 14 * 86400
MAX_PAYLOAD = 16 * 1024 * 1024
MAX_UNCOMPRESSED = 64 * 1024 * 1024
MAX_ITEMS = 2048

# A failed invocation or interrupted verification is retryable. These outcomes
# are conclusive for the exact input, evidence authority and renderer.
CONCLUSIVE_REJECTIONS = {
    "native_overflow",
    "native_bonus_regression",
    "candidate_claim_review_required",
}


def checkpoint_identity(*, application_id, input_fingerprint, renderer, authority, source_pool):
    return _json_hash([VERSION, application_id, input_fingerprint, renderer, authority, source_pool])



# Only the wire representation changes. Keep the existing context identity
# and read old plain-JSON rows; exact native verification remains mandatory.
QUEUE_CODEC = "shared-json-queue-v1"
MAX_SHARED_NODES = 500_000
MAX_SHARED_DEPTH = 100
MAX_EXPANDED_QUEUE_BYTES = 1024 * 1024 * 1024


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _encode_queue(payload):
    """Intern identical JSON containers, retaining every field and list order.

    Identity memoization handles existing sharing. Intern independently copied
    containers using their ordered, exact scalar encodings and child node IDs.
    Repeated scalar encodings are cached locally and container wire is emitted
    once at the end. The encoder never aliases or modifies input containers.
    """
    nodes, sizes, memo, active, interned = [], [], {}, set(), {}
    scalar_encodings = {}
    scalar_cache_bytes = 0
    references = 0

    def scalar_wire(value):
        nonlocal scalar_cache_bytes
        # A typed key distinguishes bool/int/float and signed zero. Use JSON
        # itself as the equality authority, including nonfinite rejection.
        value_type = type(value)
        if value_type not in (str, int, float, bool, type(None)):
            return _json_bytes(value)
        key = (value_type, value.hex() if value_type is float else value)
        wire = scalar_encodings.get(key)
        if wire is None:
            wire = _json_bytes(value)
            # Performance cache only; uncached values still encode exactly.
            if len(scalar_encodings) < 65536 and scalar_cache_bytes + len(wire) <= 8 * 1024 * 1024:
                scalar_encodings[key] = wire
                scalar_cache_bytes += len(wire)
        return wire

    def visit(value, depth=0):
        nonlocal references
        if depth > MAX_SHARED_DEPTH:
            raise ValueError("queue_depth_limit")
        if not isinstance(value, (dict, list, tuple)):
            if value is not None and type(value) not in (str, int, float, bool):
                raise TypeError("unsupported_queue_value")
            wire = scalar_wire(value)
            return value, len(wire), wire
        ident = id(value)
        if ident in active:
            raise ValueError("cyclic_queue")
        if ident in memo:
            index = memo[ident]
            references += 1
            return [index], sizes[index], index
        active.add(ident)
        expanded = 2
        if isinstance(value, dict):
            entries = []
            identity = []
            keys = set()
            for key, child in value.items():
                if not isinstance(key, str):
                    # Match ordinary JSON key normalization without allowing
                    # an ambiguous collision between two source keys.
                    key = next(iter(json.loads(_json_bytes({key: None}))))
                if key in keys:
                    raise ValueError("duplicate_queue_key")
                keys.add(key)
                token, size, child_identity = visit(child, depth + 1)
                key_wire = scalar_wire(key)
                entries.append([key, token])
                identity.append((key_wire, child_identity))
                expanded += len(key_wire) + size + 2
            node = ["dict", entries]
            node_identity = ("dict", tuple(identity))
        else:
            entries = []
            identity = []
            for child in value:
                token, size, child_identity = visit(child, depth + 1)
                entries.append(token)
                identity.append(child_identity)
                expanded += size + 1
            node = ["list", entries]
            node_identity = ("list", tuple(identity))
        active.remove(ident)
        if expanded > MAX_EXPANDED_QUEUE_BYTES:
            raise ValueError("queue_expansion_limit")
        index = interned.get(node_identity)
        if index is None:
            if len(nodes) >= MAX_SHARED_NODES:
                raise ValueError("queue_node_limit")
            index = len(nodes)
            interned[node_identity] = index
            nodes.append(node)
            sizes.append(expanded)
        else:
            references += 1
        memo[ident] = index
        return [index], expanded, index

    token, expanded, _ = visit(payload)
    wire = _json_bytes({"checkpoint_codec": QUEUE_CODEC, "nodes": nodes, "root": token})
    return wire, {"queue_nodes": len(nodes), "queue_shared_references": references,
                  "queue_expanded_bytes_estimate": expanded, "queue_encoded_bytes": len(wire)}


def _decode_queue(wire):
    """Decode bounded, backward-only references; never deserialize executable data."""
    if set(wire) != {"checkpoint_codec", "nodes", "root"} or wire["checkpoint_codec"] != QUEUE_CODEC:
        raise ValueError("invalid_queue_codec")
    nodes = wire["nodes"]
    if not isinstance(nodes, list) or len(nodes) > MAX_SHARED_NODES:
        raise ValueError("queue_node_limit")
    decoded, sizes, depths = [], [], []

    def token_value(token):
        if isinstance(token, list):
            if len(token) != 1 or type(token[0]) is not int or not 0 <= token[0] < len(decoded):
                raise ValueError("invalid_queue_reference")
            i = token[0]
            return decoded[i], sizes[i], depths[i]
        if token is not None and type(token) not in (str, int, float, bool):
            raise ValueError("invalid_queue_token")
        return token, len(_json_bytes(token)), 0

    for node in nodes:
        if not isinstance(node, list) or len(node) != 2 or not isinstance(node[1], list):
            raise ValueError("invalid_queue_node")
        kind, entries = node
        value = {} if kind == "dict" else []
        size, depth = 2, 1
        if kind == "dict":
            for entry in entries:
                if not isinstance(entry, list) or len(entry) != 2 or not isinstance(entry[0], str) or entry[0] in value:
                    raise ValueError("invalid_queue_key")
                child, cost, level = token_value(entry[1])
                value[entry[0]] = child
                size += len(_json_bytes(entry[0])) + cost + 2
                depth = max(depth, level + 1)
        elif kind == "list":
            for token in entries:
                child, cost, level = token_value(token)
                value.append(child)
                size += cost + 1
                depth = max(depth, level + 1)
        else:
            raise ValueError("invalid_queue_node_kind")
        if size > MAX_EXPANDED_QUEUE_BYTES or depth > MAX_SHARED_DEPTH + 1:
            raise ValueError("queue_expansion_or_depth_limit")
        decoded.append(value)
        sizes.append(size)
        depths.append(depth)
    result, _, _ = token_value(wire["root"])
    if not isinstance(result, dict):
        raise ValueError("invalid_queue_root")
    return result


class SearchCheckpoint:
    def __init__(self, path, identity):
        from pathlib import Path
        self.path = Path(path)
        self.identity = identity
        self.errors = 0
        self.stats = {"codec": QUEUE_CODEC, "context_fingerprint": self.identity,
                      "save_events": [],
                      "successful_queue_saves": 0,
                      "successful_outcome_saves": 0, "loaded_rows": 0,
                      "error_reasons": {}, "max_queue_encoded_bytes": 0,
                      "load_seconds": 0.0,
                      **{f"{kind}_{metric}": 0 for kind in ("queue", "outcome")
                         for metric in ("save_attempts", "save_seconds", "encode_seconds",
                                        "compression_seconds", "persistence_seconds",
                                        "max_save_seconds", "last_compressed_bytes",
                                        "encoded_bytes_total", "compressed_bytes_total",
                                        "expanded_bytes_total")}}

    def record_error(self, operation, reason):
        self.errors += 1
        key = operation + ":" + reason
        counts = self.stats["error_reasons"]
        counts[key] = counts.get(key, 0) + 1

    def _exception(self, operation, exc):
        # Record bounded technical categories, not résumé text or paths.
        reason = getattr(exc, "sqlite_errorname", None) or type(exc).__name__
        if isinstance(exc, (ValueError, TypeError)) and str(exc) in {
                "queue_depth_limit", "cyclic_queue", "duplicate_queue_key",
                "queue_expansion_limit", "queue_node_limit", "unsupported_queue_value",
                "invalid_queue_codec", "invalid_queue_reference", "invalid_queue_token",
                "invalid_queue_node", "invalid_queue_key", "invalid_queue_node_kind",
                "queue_expansion_or_depth_limit", "invalid_queue_root"}:
            reason = str(exc)
        self.record_error(operation, reason)

    def diagnostics(self):
        return {**self.stats, "error_reasons": dict(self.stats["error_reasons"]),
                "save_events": [dict(event) for event in self.stats["save_events"]]}

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path, timeout=0.25)

    @staticmethod
    def _schema(connection):
        connection.execute("""
            CREATE TABLE IF NOT EXISTS optimizer_search_checkpoints (
                context TEXT NOT NULL, item TEXT NOT NULL, payload BLOB NOT NULL, touched REAL NOT NULL,
                PRIMARY KEY (context, item)
            )
        """)

    def load(self):
        started = time.perf_counter()
        try:
            with closing(self._connect()) as connection, connection:
                self._schema(connection)
                rows = connection.execute(
                    "SELECT item, payload FROM optimizer_search_checkpoints WHERE context=? AND touched>? ORDER BY touched DESC LIMIT ?",
                    (self.identity, time.time() - MAX_AGE, MAX_ITEMS + 1),
                ).fetchall()
            if len(rows) > MAX_ITEMS:
                raise ValueError("Checkpoint context exceeds item bound")
            result = {}
            for item, payload in rows:
                if not isinstance(item, str) or not isinstance(payload, bytes) or len(payload) > MAX_PAYLOAD:
                    raise ValueError("Malformed checkpoint row")
                decoder = zlib.decompressobj()
                raw = decoder.decompress(payload, MAX_UNCOMPRESSED + 1)
                if len(raw) > MAX_UNCOMPRESSED or not decoder.eof or decoder.unused_data:
                    raise ValueError("Invalid or oversized checkpoint payload")
                value = json.loads(raw)
                if not isinstance(value, dict):
                    raise ValueError("Malformed checkpoint payload")
                if item == "search" and "checkpoint_codec" in value:
                    value = _decode_queue(value)
                result[item] = value
            self.stats["loaded_rows"] = len(result)
            pending = (result.get("search") or {}).get("pending")
            self.stats["loaded_pending_count"] = len(pending) if isinstance(pending, list) else 0
            return result
        except (OSError, sqlite3.Error, ValueError, TypeError, zlib.error, RecursionError, OverflowError) as exc:
            self._exception("load", exc)
            return {}
        finally:
            self.stats["load_seconds"] += time.perf_counter() - started

    def save(self, item, payload):
        kind = "queue" if item == "search" else "outcome"
        started = time.perf_counter()
        self.stats[f"{kind}_save_attempts"] += 1
        success_counter = f"successful_{kind}_saves"
        save_metrics = ("encode_seconds", "compression_seconds", "persistence_seconds",
                        "encoded_bytes_total", "compressed_bytes_total", "expanded_bytes_total")
        before = {metric: self.stats[f"{kind}_{metric}"] for metric in save_metrics}
        successful_before = self.stats[success_counter]
        try:
            if not isinstance(item, str) or not isinstance(payload, dict):
                raise ValueError("Malformed checkpoint payload")
            encode_started = time.perf_counter()
            if item == "search":
                raw, metrics = _encode_queue(payload)
                self.stats.update(metrics)
                self.stats["max_queue_encoded_bytes"] = max(self.stats["max_queue_encoded_bytes"], len(raw))
                self.stats["queue_pending_count"] = len(payload.get("pending", []))
                self.stats["queue_expanded_bytes_total"] += metrics["queue_expanded_bytes_estimate"]
            else:
                raw = _json_bytes(payload)
                self.stats["outcome_expanded_bytes_total"] += len(raw)
            self.stats[f"{kind}_encode_seconds"] += time.perf_counter() - encode_started
            self.stats[f"{kind}_encoded_bytes_total"] += len(raw)
            if len(raw) > MAX_UNCOMPRESSED:
                self.record_error("save_queue" if item == "search" else "save_outcome", "uncompressed_limit")
                return
            compress_started = time.perf_counter()
            data = zlib.compress(raw, 1)
            self.stats[f"{kind}_compression_seconds"] += time.perf_counter() - compress_started
            self.stats[f"{kind}_last_compressed_bytes"] = len(data)
            self.stats[f"{kind}_compressed_bytes_total"] += len(data)
            if len(data) > MAX_PAYLOAD:
                self.record_error("save_queue" if item == "search" else "save_outcome", "compressed_limit")
                return
            persistence_started = time.perf_counter()
            with closing(self._connect()) as connection, connection:
                self._schema(connection)
                connection.execute("""
                    INSERT INTO optimizer_search_checkpoints (context, item, payload, touched)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(context, item) DO UPDATE SET payload=excluded.payload, touched=excluded.touched
                """, (self.identity, item, data, time.time()))
                if item == "search":
                    connection.execute("""DELETE FROM optimizer_search_checkpoints WHERE context=? AND item != 'search'
                        AND item IN (SELECT item FROM optimizer_search_checkpoints WHERE context=? AND item != 'search'
                                     ORDER BY touched DESC LIMIT -1 OFFSET ?)""",
                                       (self.identity, self.identity, MAX_ITEMS - 1))
                    connection.execute("DELETE FROM optimizer_search_checkpoints WHERE touched<?",
                                       (time.time() - MAX_AGE,))
                    connection.execute("""
                        DELETE FROM optimizer_search_checkpoints WHERE context IN (
                            SELECT context FROM optimizer_search_checkpoints
                            GROUP BY context ORDER BY MAX(touched) DESC LIMIT -1 OFFSET ?
                        )
                    """, (MAX_CONTEXTS,))
            self.stats[f"{kind}_persistence_seconds"] += time.perf_counter() - persistence_started
            counter = "successful_queue_saves" if item == "search" else "successful_outcome_saves"
            self.stats[counter] += 1
            if item == "search":
                self.stats["last_saved_queue_pending_count"] = self.stats["queue_pending_count"]
        except (OSError, sqlite3.Error, ValueError, TypeError, zlib.error, RecursionError, OverflowError) as exc:
            self._exception("save_queue" if item == "search" else "save_outcome", exc)
        finally:
            elapsed = time.perf_counter() - started
            self.stats[f"{kind}_save_seconds"] += elapsed
            self.stats[f"{kind}_max_save_seconds"] = max(self.stats[f"{kind}_max_save_seconds"], elapsed)
            self.stats["save_events"].append({
                "kind": kind, "save_seconds": elapsed,
                "successful": self.stats[success_counter] > successful_before,
                **{metric: self.stats[f"{kind}_{metric}"] - before[metric]
                   for metric in save_metrics},
            })
