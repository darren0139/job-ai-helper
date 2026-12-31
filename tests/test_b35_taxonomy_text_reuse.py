"""Pure computation reuse must preserve the published matcher semantics."""
import re
import unittest
from tailoring import capability_taxonomy as t


def old_normalise(value):
    text = " ".join(str(value or "").replace("\u00a0", " ").split()).strip().lower()
    text = text.replace("&", " and ").replace("row-level", "row level").replace("cross-functional", "cross functional")
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", text).split())


def old_contains(text, phrase):
    key = old_normalise(phrase)
    if not key:
        return False
    if " " in key or any(ch in key for ch in "+#./"):
        return f" {key} " in f" {old_normalise(text)} "
    return bool(re.search(rf"\b{re.escape(key)}\b", old_normalise(text)))


class TaxonomyTextReuseTests(unittest.TestCase):
    def setUp(self):
        t._normalise_text.cache_clear()
        t._contains_normalised.cache_clear()

    def test_exact_legacy_semantics(self):
        values = [None, False, 0, [], {"b": "B"}, "C++17 C# .NET", "C++", "C", "C#", "SQL Server", "SQL", "row-level", "cross-functional", "R&D", "\u00a0A\tB", "café", "", "a" * 5000]
        for value in values:
            self.assertEqual(t.normalise(value), old_normalise(value))
            for phrase in values:
                self.assertEqual(t._contains(value, phrase), old_contains(value, phrase))

    def test_repeated_matching_reuses_pure_results(self):
        for _ in range(100):
            self.assertTrue(t._contains("Build SQL Server services", "SQL Server"))
        self.assertEqual(t._normalise_text.cache_info().misses, 2)
        self.assertEqual(t._contains_normalised.cache_info().misses, 1)
        self.assertEqual(t._contains_normalised.cache_info().hits, 99)

    def test_bounded_and_large_input_bypass(self):
        self.assertEqual(t.normalise("a" * 5000), "a" * 5000)
        self.assertEqual(t._normalise_text.cache_info().currsize, 0)
        self.assertTrue(t._contains("a" * 5000, "a" * 5000))
        self.assertEqual(t._contains_normalised.cache_info().currsize, 0)
        for i in range(17000):
            t._contains(f"skill {i}", "skill")
        self.assertLessEqual(t._normalise_text.cache_info().currsize, 8192)
        self.assertLessEqual(t._contains_normalised.cache_info().currsize, 16384)
