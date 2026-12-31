"""Сверка последовательного RTL-ядра с моделью Ф0 (triada.isa.Machine)."""

import unittest

from triada.isa import Machine
from triada.programs import FIGURE8_DIVISION, KILBURN_RING, figure8_data, kilburn_data
from triada.ring import Ring
from triada_rtl.sequential import run_program


class TestSequential(unittest.TestCase):
    def _compare(self, source, data, ring=None):
        ring = ring or Ring(32)
        model = Machine(ring).run(source, data)
        status, answer = run_program(source, data, ring, max_steps=200_000)
        self.assertEqual(status, model.status, f"status mismatch: rtl={status} model={model.status}")
        if model.status == "halted":
            self.assertEqual(answer, model.answer, f"answer mismatch: rtl={answer} model={model.answer}")

    def test_kilburn(self):
        for n in (2, 3, 7, 12, 17, 36, 100):
            with self.subTest(n=n):
                self._compare(KILBURN_RING, kilburn_data(n))

    def test_figure8(self):
        for n in (2, 3, 5, 7, 11, 13, 17, 19, 23, 100):
            with self.subTest(n=n):
                self._compare(FIGURE8_DIVISION, figure8_data(n))

    def test_alu_ops(self):
        ring = Ring(32)
        add = "LDA A\nADD B\nSTO ANS\nSTP"
        for a, b in ((1, 2), (5, 7), (100, 200), (65535, 1)):
            with self.subTest(op="ADD", a=a, b=b):
                self._compare(add, {"A": ring.encode(a), "B": ring.encode(b), "ANS": 0})

        neg = "LDA A\nNEG\nSTO ANS\nSTP"
        for a in (7, 0, 1):
            with self.subTest(op="NEG", a=a):
                self._compare(neg, {"A": ring.encode(a), "ANS": 0})

        rot = "LDA A\nROT 1\nSTO ANS\nSTP"
        for a in (3, 0x80000000, 0x55555555):
            with self.subTest(op="ROT", a=a):
                self._compare(rot, {"A": a & ring.mask, "ANS": 0})

        ctz = "LDA A\nCTZ\nSTO ANS\nSTP"
        for a in (8, 0, 1 << 31):
            with self.subTest(op="CTZ", a=a):
                self._compare(ctz, {"A": a & ring.mask, "ANS": 0})

        fold = "LDA A\nFOLD 16\nSTO ANS\nSTP"
        nfold = "LDA A\nNFOLD 16\nSTO ANS\nSTP"
        for a in (0x10001, 0, 0xFFFF, 0x12345678):
            with self.subTest(op="FOLD", a=hex(a)):
                self._compare(fold, {"A": a & ring.mask, "ANS": 0})
            with self.subTest(op="NFOLD", a=hex(a)):
                self._compare(nfold, {"A": a & ring.mask, "ANS": 0})


if __name__ == "__main__":
    unittest.main()
