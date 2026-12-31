"""Тесты внесения неисправностей (faults.py): движок по конусу влияния равен полному пересчёту.

Запуск: ..\\.venv\\Scripts\\python -m unittest discover -s tests_rtl
Синтезирует маленький блок в build/faulttest (Verilog в artifacts не пишется).
"""

import random
import unittest

from triada_rtl.blocks import Ctz, RingAdder
from triada_rtl.faults import MODES, FaultSim, categories
from triada_rtl.gatesim import Netlist
from triada_rtl.synth import synthesize
from triada_rtl.toolchain import BUILD

TMP = BUILD / "faulttest"


class FaultsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rng = random.Random(7)
        synthesize("faulttest_adder8", RingAdder(8), TMP)
        cls.vectors = {"a": [cls.rng.getrandbits(8) for _ in range(500)], "b": [cls.rng.getrandbits(8) for _ in range(500)]}

    def test_cone_engine_equals_full_recompute(self):
        for kind in ("gates", "ice40"):
            sim = FaultSim(Netlist(BUILD / f"faulttest_adder8.{kind}.json", top="faulttest_adder8"), self.vectors)
            for i in range(len(sim.nl.cells)):
                for mode in MODES:
                    self.assertEqual(sim.outputs(sim.run(i, mode)), sim.run_full(i, mode), f"{kind} ячейка {i} {mode}")

    def test_fault_free_run_matches_netlist_run(self):
        nl = Netlist(BUILD / "faulttest_adder8.ice40.json", top="faulttest_adder8")
        sim = FaultSim(nl, self.vectors)
        want = nl.run(self.vectors)["s"]
        columns = [sim.nets[net] for net in nl.outputs["s"]]
        got = [sum(((col >> v) & 1) << bit for bit, col in enumerate(columns)) for v in range(len(want))]
        self.assertEqual(got, want)

    def test_flip_of_output_cell_changes_output_on_every_vector(self):
        nl = Netlist(BUILD / "faulttest_adder8.gates.json", top="faulttest_adder8")
        sim = FaultSim(nl, self.vectors)
        net = nl.outputs["s"][0]
        driver = next(i for i, c in enumerate(nl.cells) if c[3] == net)
        delta = sim.run(driver, "flip")
        self.assertEqual(delta[net], sim.nets[net] ^ sim.m)

    def test_stuck_at_current_value_is_no_fault(self):
        nl = Netlist(BUILD / "faulttest_adder8.gates.json", top="faulttest_adder8")
        sim = FaultSim(nl, self.vectors)
        constant = [i for i in range(len(nl.cells)) if sim.base[i] == 0]
        for i in constant[:3]:
            self.assertEqual(sim.run(i, "stuck0"), {})

    def test_categories_reject_changed_vector_set(self):
        with self.assertRaises(ValueError):
            categories([1, 0, 1])


class SmallCtzTest(unittest.TestCase):
    def test_ctz_netlist_faults_consistent(self):
        synthesize("faulttest_ctz8", Ctz(8), TMP)
        rng = random.Random(3)
        vectors = {"a": [rng.getrandbits(8) for _ in range(300)]}
        sim = FaultSim(Netlist(BUILD / "faulttest_ctz8.ice40.json", top="faulttest_ctz8"), vectors)
        for i in range(len(sim.nl.cells)):
            for mode in MODES:
                self.assertEqual(sim.outputs(sim.run(i, mode)), sim.run_full(i, mode))


if __name__ == "__main__":
    unittest.main()
