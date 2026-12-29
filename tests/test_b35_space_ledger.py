import unittest
from tailoring.b35_space_ledger import extend, summarize


def node(name, free, body=None):
    return {'docx_sha256': name, 'pdf_sha256': name+'pdf', 'free_pt': free,
            'body_box_pt': body or [600, 800, 40, 40, 40, 40]}


class SpaceLedgerTests(unittest.TestCase):
    def test_only_selected_branch(self):
        a, b, c, alternative = node('a', 5.88), node('b', 19.08), node('c', 7.53), node('d', 30)
        path = extend([], a, b, 'merge', 'neutral_frontier')
        other = extend(path, b, alternative, 'other', 'best_feasible')
        chosen = extend(path, b, c, 'restore', 'best_feasible')
        result = summarize(chosen, a, c)
        self.assertEqual(result['net_recovered_pt'], 13.2)
        self.assertEqual(result['net_consumed_pt'], 11.55)
        self.assertEqual(result['remaining_pt'], 7.53)
        self.assertIsNone(summarize(other, a, c))
        self.assertEqual(len(path), 1)

    def test_missing_or_incompatible_geometry(self):
        a, b = node('a', 1), node('b', 2, [600, 800, 30, 40, 40, 40])
        self.assertIsNone(extend([], a, b, 'merge', 'best_feasible'))
        self.assertIsNone(extend([], a, None, 'merge', 'best_feasible'))
        self.assertIsNone(summarize([], a, b))
        self.assertIsNone(summarize(None, a, a))
