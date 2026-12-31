import random
import unittest

from triada.ring import fold, nfold
from triada.rtlmirror import fold_rtl, nfold_rtl
from triada.vectors import SEED, fold_x_values


class RtlMirrorTest(unittest.TestCase):
    def test_exhaustive_w12(self):
        for k in range(1, 13):
            for x in range(1 << 12):
                self.assertEqual(fold_rtl(x, 12, k), fold(x, k), (x, k))
                self.assertEqual(nfold_rtl(x, 12, k), nfold(x, k), (x, k))

    def test_w32_edges_and_random(self):
        rng = random.Random(SEED)
        for k in range(1, 33):
            for x in fold_x_values(k, rng, 500):
                self.assertEqual(fold_rtl(x, 32, k), fold(x, k), (x, k))
                self.assertEqual(nfold_rtl(x, 32, k), nfold(x, k), (x, k))


if __name__ == "__main__":
    unittest.main()
