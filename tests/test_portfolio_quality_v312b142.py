"""Regression pin for B1.4.1 -> B1.4.2 normal-fit timing ordering.

This test deliberately reads the production source without invoking a costly DOCX fit.
"""
from __future__ import annotations
import ast
import unittest
from pathlib import Path

MANAGER = Path(__file__).resolve().parents[1] / "database" / "phase9f_tailoring_execution_manager.py"
POLICY = "+v312b142-timing-order-fixed"
VAR = "v312b141_incumbent_fit_elapsed"

class B142TimingOrder(unittest.TestCase):
    def setUp(self):
        self.text = MANAGER.read_text(encoding="utf-8-sig")
        tree = ast.parse(self.text)
        functions = [x for x in tree.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))]
        timed = [function for function in functions if any(
            isinstance(node, ast.Name) and node.id == VAR and isinstance(node.ctx, ast.Store)
            for node in ast.walk(function))]
        self.assertEqual(len(timed), 1, "The active fit implementation must own exactly one incumbent timer")
        self.fn = timed[0]

    def test_only_new_version_is_active(self):
        self.assertEqual(self.text.count(POLICY), 1)
        self.assertNotIn("+v312b141-fast-quality-gated", self.text)
        self.assertIn("portfolio_quality_b141_final_audit", self.text)

    def test_incumbent_timer_assigned_before_it_is_read(self):
        writes = [n for n in ast.walk(self.fn) if isinstance(n, ast.Name)
                  and n.id == VAR and isinstance(n.ctx, ast.Store)]
        reads = [n for n in ast.walk(self.fn) if isinstance(n, ast.Name)
                 and n.id == VAR and isinstance(n.ctx, ast.Load)]
        self.assertEqual(len(writes), 1)
        self.assertEqual(len(reads), 1)
        self.assertLess(writes[0].lineno, reads[0].lineno)
        self.assertEqual(self.text.count('"incumbent_fit_elapsed_seconds"'), 1)

    def test_assignment_after_incumbent_copy_not_after_comparison(self):
        # Both the fresh-fit and warm-start branches must establish the incumbent
        # before the timer is captured. Inspect the AST, not indentation or text.
        def writes(statement, name):
            return isinstance(statement, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == name
                for target in statement.targets)
        timers = [node for node in ast.walk(self.fn) if writes(node, VAR)]
        self.assertEqual(len(timers), 1)
        timer = timers[0]
        preceding = []
        for parent in ast.walk(self.fn):
            for _, children in ast.iter_fields(parent):
                if isinstance(children, list) and timer in children:
                    index = children.index(timer)
                    self.assertGreater(index, 0)
                    preceding.append(children[index - 1])
        self.assertEqual(len(preceding), 1)
        branch = preceding[0]
        self.assertIsInstance(branch, ast.If)
        self.assertEqual(ast.unparse(branch.test), "warm_fit is None")
        for statements in (branch.body, branch.orelse):
            self.assertTrue(any(writes(stmt, "fit_result") for stmt in statements))
        fresh = next(stmt for stmt in branch.body if writes(stmt, "fit_result"))
        warm = next(stmt for stmt in branch.orelse if writes(stmt, "fit_result"))
        self.assertIsInstance(fresh.value, ast.Call)
        self.assertEqual(ast.unparse(fresh.value.func), "deepcopy")
        self.assertTrue(any(isinstance(node, ast.Call) and ast.unparse(node.func) == "fit_writer"
                            for node in ast.walk(fresh.value)))
        self.assertEqual(ast.unparse(warm.value), "warm_fit")
        starts = [node for node in ast.walk(self.fn) if writes(node, "v312b141_fit_started")]
        self.assertEqual(len(starts), 1)
        self.assertLess(starts[0].lineno, branch.lineno)
        self.assertIn("v312b141_fit_started", ast.unparse(timer.value))
        comparisons = [node for node in ast.walk(self.fn) if isinstance(node, ast.Call)
                       and isinstance(node.func, ast.Name) and node.func.id == "compare_and_select"]
        self.assertEqual(len(comparisons), 1)
        self.assertLess(branch.end_lineno, timer.lineno)
        self.assertLess(timer.lineno, comparisons[0].lineno)

if __name__ == "__main__":
    unittest.main()
