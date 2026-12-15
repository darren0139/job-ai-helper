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


class SearchCheckpoint:
    def __init__(self, path, identity):
        from pathlib import Path
        self.path = Path(path)
        self.identity = identity
        self.errors = 0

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
                result[item] = value
            return result
        except (OSError, sqlite3.Error, ValueError, TypeError, zlib.error):
            self.errors += 1
            return {}

    def save(self, item, payload):
        try:
            if not isinstance(item, str) or not isinstance(payload, dict):
                raise ValueError("Malformed checkpoint payload")
            raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
            if len(raw) > MAX_UNCOMPRESSED:
                self.errors += 1
                return
            data = zlib.compress(raw, 1)
            if len(data) > MAX_PAYLOAD:
                self.errors += 1
                return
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
        except (OSError, sqlite3.Error, ValueError, TypeError):
            self.errors += 1
