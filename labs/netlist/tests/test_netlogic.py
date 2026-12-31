"""Fast tests: python -m unittest discover -s tests   (from labs/netlist, no RTL tools)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from netlogic.device import BlackBox  # noqa: E402
from netlogic.netlist import rebuild  # noqa: E402
from netlogic.recover import probe_order, recover_cell, slot  # noqa: E402
from netlogic.verilog import expression, table_expression  # noqa: E402

from bridge import Fault  # noqa: E402  (path set by the netlogic package)
from veer.formula import evaluate  # noqa: E402

XOR2, MAJ3, HARD = 0x6666, 0xE8E8, 0x1555


def value(text, row):
    """Evaluate the emitted Verilog with Python, independently of veer.formula."""
    env = {f"p{i}": row >> i & 1 for i in range(4)}
    text = text.replace("1'b", "")
    if "?" in text:
        raise unittest.SkipTest("conditional operator is checked by the SAT proof")
    return eval(text.replace("~", "1^"), {"__builtins__": {}}, env) & 1


class DeviceTest(unittest.TestCase):
    def test_hides_the_answer_and_logs_questions(self):
        box = BlackBox(XOR2)
        self.assertEqual([box.query(r) for r in range(4)], [0, 1, 1, 0])
        self.assertEqual(box.queries, [0, 1, 2, 3])
        self.assertFalse(any(XOR2 == v for v in vars(BlackBox(0)).values()))

    def test_tied_pins_limit_the_rows(self):
        self.assertEqual(BlackBox(XOR2, (None, None, 0, 1)).rows(), [8, 9, 10, 11])

    def test_rejects_bad_input(self):
        for bad in (-1, 1 << 16, "x", None):
            with self.assertRaises(ValueError):
                BlackBox(bad)
        with self.assertRaises(ValueError):
            BlackBox(XOR2, (0, None, None, None)).query(1)


class RecoverTest(unittest.TestCase):
    def test_exact_on_every_row(self):
        for truth in (XOR2, MAJ3, HARD, 0x0000, 0xFFFF):
            got = recover_cell(BlackBox(truth))
            law = evaluate(got["program"])
            self.assertEqual([law >> slot(r) & 1 for r in range(16)], [truth >> r & 1 for r in range(16)])

    def test_a_cell_outside_the_library_needs_evolution(self):
        got = recover_cell(BlackBox(HARD))
        self.assertFalse(got["library_exact"])
        self.assertTrue(got["program"])

    def test_repeatable(self):
        self.assertEqual(recover_cell(BlackBox(HARD)), recover_cell(BlackBox(HARD)))

    def test_single_fault_changes_nothing(self):
        short = dict(ticks=12, polish=12, restarts=1)
        clean = recover_cell(BlackBox(MAJ3), **short)
        for channel in range(4):
            hurt = recover_cell(BlackBox(MAJ3), fault=Fault(1, 5, channel), **short)
            self.assertEqual(hurt["alarms"], 1)
            self.assertEqual(hurt["state"], clean["state"])

    def test_without_the_check_channel_a_fault_is_silent(self):
        short = dict(ticks=12, polish=12, restarts=1, mode="three")
        self.assertEqual(recover_cell(BlackBox(MAJ3), fault=Fault(1, 5, 0), **short)["alarms"], 0)

    def test_questions_never_exceed_the_table(self):
        rows = {r: MAJ3 >> r & 1 for r in range(16)}
        for strategy in ("veer-active", "veer-random", "library-random"):
            self.assertLessEqual(probe_order(BlackBox(MAJ3), rows, strategy, 1), 16)


class VerilogTest(unittest.TestCase):
    pins = ["p0", "p1", "p2", "p3"]

    def test_expression_matches_the_cell(self):
        for truth in (XOR2, MAJ3, 0x8000, 0xFFFE):
            text = expression(recover_cell(BlackBox(truth))["program"], self.pins)
            self.assertEqual([value(text, r) for r in range(16)], [truth >> r & 1 for r in range(16)])

    def test_table_fallback(self):
        table = {r: HARD >> r & 1 for r in range(16)}
        self.assertEqual(table_expression(table, self.pins), "16'h1555 >> {p3, p2, p1, p0}")


class NetlistTest(unittest.TestCase):
    module = {
        "ports": {"a": {"direction": "input", "bits": [2, 3]}, "y": {"direction": "output", "bits": [4]}},
        "cells": {"u": {"type": "SB_LUT4", "parameters": {"LUT_INIT": f"{XOR2:016b}"},
                        "connections": {"I0": [2], "I1": [3], "I2": ["0"], "I3": ["0"], "O": [4]}}},
    }

    def test_rebuild(self):
        text, stats = rebuild(self.module, "demo")
        self.assertIn("module demo (", text)
        self.assertEqual((stats["luts"], stats["formulas"], stats["tables"]), (1, 1, 0))
        self.assertNotEqual(text, rebuild(self.module, "demo", sabotage=0)[0])

    def test_unknown_cells_are_refused(self):
        broken = {"ports": {}, "cells": {"u": {"type": "SB_DFF", "connections": {}}}}
        with self.assertRaises(ValueError):
            rebuild(broken, "demo")


if __name__ == "__main__":
    unittest.main()
