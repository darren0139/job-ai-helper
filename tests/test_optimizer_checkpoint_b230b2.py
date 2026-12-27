"""B2.30b.2: shared checkpoint queue, exact JSON roundtrip, bounded fail-open behavior."""
import copy
import json
import sqlite3
import tempfile
import unittest
import zlib
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from tailoring.optimizer_search_checkpoint import SearchCheckpoint, _encode_queue, _decode_queue, QUEUE_CODEC


class SharedCheckpointTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = SearchCheckpoint(Path(tmp.name) / "cache.sqlite3", "fixture")

    def test_large_app162_shape_roundtrip_and_conclusive_outcomes(self):
        # Model the large repeated metadata in the actual export, not private data.
        projects = {"ranking": [{"text": "x" * 18000, "id": i} for i in range(53)],
                    "recommended_projects": [{"draft_bullets": ["base"]}]}
        skills = {"ranking": [{"text": "y" * 9000, "id": i} for i in range(30)], "skill_lines": []}
        pending = [{"signature": str(i), "projects": {**projects, "recommended_projects": [{"draft_bullets": [str(i)]}]},
                    "skills": skills, "header_layout": "stacked", "strategy": "restore"} for i in range(70)]
        queue = {"pending": pending, "best": pending[0], "frontier": pending[1]}
        # Expanded JSON exceeds the existing limit, but no fields are dropped.
        self.assertGreater(len(json.dumps(queue).encode()), 64 * 1024 * 1024)
        self.cache.save("search", queue)
        self.cache.save("overflow", {"conclusive": True, "pages": 2, "reason": "native_overflow"})
        other = SearchCheckpoint(self.cache.path, self.cache.identity)
        saved = other.load()
        self.assertEqual(saved["search"], queue)
        self.assertTrue(saved["overflow"]["conclusive"])
        self.assertEqual(self.cache.errors + other.errors, 0)
        self.assertLess(self.cache.diagnostics()["queue_encoded_bytes"], 2 * 1024 * 1024)
        self.assertEqual(self.cache.diagnostics()["successful_queue_saves"], 1)
        self.assertEqual(self.cache.diagnostics()["successful_outcome_saves"], 1)
        telemetry = self.cache.diagnostics()
        self.assertEqual(telemetry["queue_save_attempts"], 1)
        self.assertEqual(telemetry["outcome_save_attempts"], 1)
        self.assertEqual(telemetry["queue_encoded_bytes_total"], telemetry["queue_encoded_bytes"])
        self.assertEqual(telemetry["queue_compressed_bytes_total"], telemetry["queue_last_compressed_bytes"])
        self.assertEqual(telemetry["queue_expanded_bytes_total"], telemetry["queue_expanded_bytes_estimate"])
        self.assertGreater(telemetry["queue_encode_seconds"], 0)
        self.assertGreaterEqual(telemetry["queue_save_seconds"], telemetry["queue_encode_seconds"])
        self.assertGreater(other.diagnostics()["load_seconds"], 0)
        self.assertEqual(SearchCheckpoint(self.cache.path, "another").load(), {})

    def test_individual_save_telemetry_includes_failed_attempts(self):
        self.cache.save("search", {"pending": []})
        self.cache.save("candidate", {"conclusive": True})
        self.cache.save("search", None)
        report = self.cache.diagnostics()
        events = report["save_events"]
        self.assertEqual([(e["kind"], e["successful"]) for e in events],
                         [("queue", True), ("outcome", True), ("queue", False)])
        for kind in ("queue", "outcome"):
            for metric in ("save_seconds", "encode_seconds", "compression_seconds",
                           "persistence_seconds", "encoded_bytes_total",
                           "compressed_bytes_total", "expanded_bytes_total"):
                self.assertAlmostEqual(sum(e[metric] for e in events if e["kind"] == kind),
                                       report[f"{kind}_{metric}"])
        events[0]["successful"] = False
        self.assertTrue(self.cache.diagnostics()["save_events"][0]["successful"])

    def test_equal_copies_and_unicode_order_preserved(self):
        row = {"a": ["中文", "C#", None, True, 1, 1.0], "b": {"z": 1, "a": 2}}
        queue = {"pending": [row, copy.deepcopy(row)], "best": None}
        raw, stats = _encode_queue(queue)
        result = _decode_queue(json.loads(raw))
        self.assertEqual(json.dumps(result, ensure_ascii=False), json.dumps(queue, ensure_ascii=False))
        self.assertGreater(stats["queue_shared_references"], 0)
        self.assertIs(type(result["pending"][0]["a"][-1]), float)

    def test_shared_and_independent_metadata_keep_exact_v1_wire_and_isolation(self):
        values = [True, 1, 1.0, -0.0, 0.0, "中文\n\"C#\""]
        row = {"z": 1, "a": values}
        shared = {"pending": [row, row], "best": None}
        independent = {"pending": [copy.deepcopy(row), copy.deepcopy(row)], "best": None}
        expected = {"checkpoint_codec": QUEUE_CODEC, "nodes": [
            ["list", values], ["dict", [["z", 1], ["a", [0]]]],
            ["list", [[1], [1]]], ["dict", [["pending", [2]], ["best", None]]],
        ], "root": [3]}
        expected_wire = json.dumps(expected, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        raw, _ = _encode_queue(independent)
        self.assertEqual(raw, expected_wire)
        self.assertEqual(_encode_queue(shared)[0], expected_wire)
        independent["pending"][0]["a"][0] = False
        self.assertIs(independent["pending"][1]["a"][0], True)
        self.assertNotEqual(_encode_queue(independent)[0], raw)
        decoded = _decode_queue(json.loads(raw))
        # The existing v1 decoder shares equal nodes. Only an isolated copy
        # of a selected candidate may be handed to a mutating producer.
        selected = copy.deepcopy(decoded["pending"][0])
        selected["a"][0] = False
        self.assertIs(decoded["pending"][1]["a"][0], True)
        self.assertEqual(_encode_queue(decoded)[0], raw)
        self.cache.save("search", decoded)
        loaded = self.cache.load()["search"]
        loaded["pending"][0]["a"][0] = False
        self.assertEqual(_encode_queue(self.cache.load()["search"])[0], raw)

    def test_ordered_keys_and_exact_scalar_values_are_not_collapsed(self):
        queue = {"pending": [{"a": True, "b": 1}, {"b": 1, "a": True},
                             {"a": 1, "b": True}, {"a": -0.0}, {"a": 0.0},
                             {1: "normalized"}, {"1": "normalized"}]}
        raw, _ = _encode_queue(queue)
        self.assertEqual(json.dumps(_decode_queue(json.loads(raw)), ensure_ascii=False),
                         json.dumps(queue, ensure_ascii=False))
        with self.assertRaisesRegex(ValueError, "duplicate_queue_key"):
            _encode_queue({"pending": [{1: "one", "1": "two"}]})

    def test_independent_metadata_reuses_exact_scalar_encodings(self):
        from tailoring import optimizer_search_checkpoint as checkpoint

        row = {"ranking": [{"requirement_id": "r1", "text": "Evidence"}],
               "payload": [False, 1, 1.0, -0.0, 0.0]}
        with patch.object(checkpoint, "_json_bytes", wraps=checkpoint._json_bytes) as encode:
            shared, _ = _encode_queue({"pending": [row] * 50})
            shared_calls = encode.call_count
            encode.reset_mock()
            copied, _ = _encode_queue({"pending": [copy.deepcopy(row) for _ in range(50)]})
            self.assertEqual(encode.call_count, shared_calls)
        self.assertEqual(shared, copied)

    def test_expired_checkpoint_does_not_reuse_pending_or_rejections(self):
        from tailoring.optimizer_search_checkpoint import MAX_AGE
        import time

        self.cache.save("search", {"pending": [{"signature": "old"}]})
        self.cache.save("rejected", {"conclusive": True, "reason": "native_overflow"})
        with closing(sqlite3.connect(self.cache.path)) as con, con:
            con.execute("UPDATE optimizer_search_checkpoints SET touched=?", (time.time() - MAX_AGE - 1,))
        self.assertEqual(self.cache.load(), {})

    def test_legacy_plain_json_remains_readable(self):
        self.cache.save("search", {"pending": []})
        old = {"pending": [{"signature": "old"}], "best": None}
        with closing(sqlite3.connect(self.cache.path)) as con, con:
            con.execute("UPDATE optimizer_search_checkpoints SET payload=?", (zlib.compress(json.dumps(old).encode()),))
        self.assertEqual(self.cache.load()["search"], old)
        self.assertEqual(self.cache.errors, 0)

    def test_failed_save_preserves_last_durable_queue_and_reports_reason(self):
        old = {"pending": []}
        self.cache.save("search", old)
        with patch("tailoring.optimizer_search_checkpoint.MAX_UNCOMPRESSED", 100):
            self.cache.save("search", {"pending": ["large" * 100]})
        self.assertEqual(self.cache.load()["search"], old)
        self.assertEqual(self.cache.diagnostics()["error_reasons"], {"save_queue:uncompressed_limit": 1})
        self.assertEqual(self.cache.diagnostics()["queue_save_attempts"], 2)
        self.assertEqual(self.cache.diagnostics()["successful_queue_saves"], 1)

    def test_malformed_forward_reference_fails_open(self):
        self.cache.save("search", {"pending": []})
        invalid = {"checkpoint_codec": QUEUE_CODEC, "nodes": [["list", [[0]]]], "root": [0]}
        with closing(sqlite3.connect(self.cache.path)) as con, con:
            con.execute("UPDATE optimizer_search_checkpoints SET payload=?", (zlib.compress(json.dumps(invalid).encode()),))
        self.assertEqual(self.cache.load(), {})
        self.assertEqual(self.cache.diagnostics()["error_reasons"], {"load:invalid_queue_reference": 1})

    def test_cycle_nonfinite_and_expansion_rejected(self):
        cyclic = {}; cyclic["self"] = cyclic
        self.cache.save("search", cyclic)
        self.cache.save("search", {"value": float("nan")})
        with patch("tailoring.optimizer_search_checkpoint.MAX_EXPANDED_QUEUE_BYTES", 100):
            self.cache.save("search", {"pending": ["x" * 120]})
        self.assertEqual(self.cache.errors, 3)
        self.assertEqual(self.cache.load(), {})

    def test_native_pdf_table_untouched(self):
        with closing(sqlite3.connect(self.cache.path)) as con, con:
            con.execute("CREATE TABLE pdf_cache (key TEXT PRIMARY KEY, pdf BLOB)")
            con.execute("INSERT INTO pdf_cache VALUES (?, ?)", ("key", b"unchanged"))
        self.cache.save("search", {"pending": []})
        with closing(sqlite3.connect(self.cache.path)) as con:
            self.assertEqual(con.execute("SELECT * FROM pdf_cache").fetchall(), [("key", b"unchanged")])
