"""Быстрые тесты последовательного ядра. Полная сверка: python -m triada_rtl.core_verify"""

import random
import unittest

from triada.isa import Program
from triada.programs import FIGURE8_DIVISION, KILBURN_RING, figure8_data, kilburn_data
from triada.ring import Ring
from triada_rtl.core import ARG_BITS, OPCODES, assemble
from triada_rtl.core_verify import compare, random_program
from triada_rtl.coresim import Case, image_for, reference, run_core

KILBURN = Program(KILBURN_RING)
FIGURE8 = Program(FIGURE8_DIVISION)
RING = Ring(32)


def check(test, program, cases, canonical_zero=True):
    image = image_for(program, cases)
    outcomes = run_core(program, cases, canonical_zero, image=image)
    count, bad = compare(program, cases, outcomes, canonical_zero, image.cells)
    test.assertEqual(bad, [])
    return outcomes


class CoreTest(unittest.TestCase):
    def test_assemble(self):
        image = assemble("LDA X\nROT -1\nFOLD 16\nTST N\nJMP E\nE:\nSTP")
        self.assertEqual(image.cells, ("ANS", "X"))
        self.assertEqual([w >> ARG_BITS for w in image.words],
                         [OPCODES[o] for o in ("LDA", "ROT", "FOLD", "TST", "JMP", "STP")])
        self.assertEqual([w & 0xFFF for w in image.words], [1, 31, 16, 1, 5, 0])
        self.assertEqual(image.fold_ks, (16,))
        with self.assertRaises(ValueError):
            assemble("FOLD 33\nSTP")

    def test_programs_from_research(self):
        out = check(self, KILBURN, [Case(kilburn_data(N), 10**6) for N in (64, 97)])
        self.assertEqual([(o.steps, RING.decode(o.memory["ANS"])) for o in out], [(482, 32), (2531, 1)])
        out = check(self, FIGURE8, [Case(figure8_data(N), 10**6) for N in (262144, 262143, 255255)])
        self.assertEqual([o.steps for o in out], [6, 302, 302])

    def test_lockstep(self):
        steps = reference(FIGURE8, figure8_data(255), 10**5)[1]
        check(self, FIGURE8, [Case(figure8_data(255), 10**5, tuple(range(steps + 1)))])

    def test_negative_zero_trap(self):
        out = check(self, KILBURN, [Case(kilburn_data(64), 3000, (0, 1000, 2000, 3000))], canonical_zero=False)
        self.assertEqual(out[0].status, "hang")

    def test_fault(self):
        out = check(self, Program("LDA X\nTST Z\nSTP"), [Case({"X": 0}, 10)])
        self.assertEqual((out[0].status, out[0].steps), ("fault", 2))

    def test_random_programs(self):
        rng = random.Random(7)
        for _ in range(15):
            program, data = random_program(rng)
            check(self, program, [Case(data, 40, tuple(range(41)))])

    def test_netlist_after_synthesis(self):
        from triada_rtl.core import Core
        from triada_rtl.core_verify import run_netlist
        from triada_rtl.seqsim import SeqNetlist
        from triada_rtl.synth import synthesize
        from triada_rtl.toolchain import BUILD

        program = Program("LDA X\nADD Y\nROT 3\nTST N\nNEG\nSTO ANS\nSTP")
        image = assemble(program, {"X", "Y"})
        synthesize("test_core_small", Core(image), out_dir=BUILD / "test")
        rng = random.Random(3)
        datas = [{"X": rng.getrandbits(32), "Y": rng.getrandbits(32)} for _ in range(100)] + [{"X": 5, "Y": RING.neg(5)}]
        expected = [reference(program, d, 100, True, image.cells) for d in datas]
        for kind in ("gates", "ice40"):
            got = run_netlist(SeqNetlist(BUILD / f"test_core_small.{kind}.json"), image, datas, 100)
            self.assertEqual(got, expected, kind)

    def test_control_catches_wrong_zero(self):
        case = Case(kilburn_data(64), 3000)
        image = image_for(KILBURN, [case])
        outcomes = run_core(KILBURN, [case], canonical_zero=False, image=image)
        self.assertNotEqual(compare(KILBURN, [case], outcomes, True, image.cells)[1], [])


if __name__ == "__main__":
    unittest.main()
