"""B2.51 synthetic source-diff regression tests (no user DB or model calls)."""
from __future__ import annotations

import unittest
from database.source_synchronization_b251 import evidence_diff, VERSION


def row(item_id=1, *, name="Example", description="Implemented unique feature",
        created="2026-01-01", updated="2026-01-01", tools=None):
    return {
        "id": item_id, "category": "Project", "title": name,
        "description": description, "tools": tools or [],
        "created_at": created, "updated_at": updated,
        "content_fingerprint": "ignored-for-semantic-diff",
    }


class B251SourceSynchronizationTests(unittest.TestCase):
    def test_add_remove_modify(self):
        previous = {"rows": [row()]}
        modified = {"rows": [row(description="Implemented a different feature")]}
        self.assertEqual(evidence_diff(previous, modified), [
            {"id": 1, "change": "modified", "title": "Example"}
        ])
        self.assertEqual(evidence_diff({"rows": []}, previous)[0]["change"], "added")
        self.assertEqual(evidence_diff(previous, {"rows": []})[0]["change"], "removed")

    def test_timestamp_only_is_not_semantic(self):
        a = {"rows": [row()]}
        b = {"rows": [row(updated="2026-02-02")]}
        self.assertEqual(evidence_diff(a, b), [])

    def test_tools_and_header_metadata_are_semantic(self):
        a = {"rows": [row(tools=["Docker"])]}
        b = {"rows": [row(tools=["Docker", "Kubernetes"])]}
        self.assertEqual(evidence_diff(a, b)[0]["change"], "modified")

    def test_unrelated_unchanged_rows_not_reported(self):
        before = {"rows": [row(1), row(2, name="Other")]}
        after = {"rows": [row(1, description="Updated"), row(2, name="Other")]}
        self.assertEqual([c["id"] for c in evidence_diff(before, after)], [1])

    def test_row_order_and_fingerprint_not_semantic(self):
        a = row(1)
        b = dict(a, content_fingerprint="different")
        self.assertEqual(evidence_diff({"rows": [a]}, {"rows": [b]}), [])

    def test_implementation_version(self):
        self.assertEqual(VERSION, "b251-evidence-source-synchronization-v1")


if __name__ == "__main__":
    unittest.main()
