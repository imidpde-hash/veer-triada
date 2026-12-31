import unittest

from triada.isa import Machine, Program
from triada.lpd import Engine
from triada.programs import FIGURE8_DIVISION, KILBURN_RING, figure8_data, kilburn_data
from triada.ring import Ring


class ISATest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.machine = Machine()
        cls.engine = Engine(seed=1)

    def test_reference_step_counts(self):
        for n, answer, steps in ((262144, 131072, 6), (262143, 87381, 302), (255255, 85085, 302)):
            res = self.machine.run(FIGURE8_DIVISION, figure8_data(n))
            self.assertEqual((res.status, res.answer, res.steps), ("halted", answer, steps))
        res = self.machine.run(KILBURN_RING, kilburn_data(262144))
        self.assertEqual((res.answer, res.steps), (131072, 1_966_082))

    def test_figure8_matches_pipeline(self):
        for n in range(2, 601):
            res = self.machine.run(FIGURE8_DIVISION, figure8_data(n))
            self.assertEqual(res.answer, self.engine.largest_proper_divisor(n).answer, n)

    def test_kilburn_matches_pipeline(self):
        for n in range(2, 201):
            res = self.machine.run(KILBURN_RING, kilburn_data(n))
            self.assertEqual(res.answer, self.engine.largest_proper_divisor(n).answer, n)

    def test_negative_zero_trap(self):
        raw = Machine(Ring(32, canonical_zero=False), max_steps=200_000)
        self.assertEqual(raw.run(KILBURN_RING, kilburn_data(64)).status, "hang")
        self.assertEqual(self.machine.run(KILBURN_RING, kilburn_data(64)).answer, 32)

    def test_new_instructions(self):
        def run(src, x):
            return self.machine.run(src, {"X": x, "ANS": 0}).answer

        self.assertEqual(run("LDA X\nCTZ\nSTO ANS\nSTP", 262144), 18)
        self.assertEqual(run("LDA X\nFOLD 16\nSTO ANS\nSTP", 262143), 3)
        self.assertEqual(run("LDA X\nNFOLD 16\nSTO ANS\nSTP", 262144), 65533)

    def test_syntax_errors(self):
        for src in ("FOO X", "JMP NOWHERE", "TST Q", "NEG X", "LDA"):
            with self.assertRaises(SyntaxError, msg=src):
                Program(src)

    def test_missing_memory_cell(self):
        with self.assertRaises(RuntimeError):
            self.machine.run("LDA Y\nSTP", {})


if __name__ == "__main__":
    unittest.main()
