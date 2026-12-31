import random
import unittest

from triada.ring import Ring, fold, nfold


class RingTest(unittest.TestCase):
    def test_add_exhaustive_6bit(self):
        r = Ring(6)
        m = r.mask
        for a in range(m + 1):
            for b in range(m + 1):
                s = r.add(a, b)
                self.assertNotEqual(s, m)  # «−0» погашен
                self.assertEqual(r.residue(s), (a + b) % m)

    def test_signed_semantics_8bit(self):
        r = Ring(8)
        for x in range(-127, 128):
            for y in range(-127, 128):
                if -127 <= x + y <= 127:
                    self.assertEqual(r.decode(r.add(r.encode(x), r.encode(y))), x + y)

    def test_negative_zero_trap(self):
        raw = Ring(8, canonical_zero=False)
        self.assertEqual(raw.add(5, raw.neg(5)), 255)
        canon = Ring(8)
        self.assertEqual(canon.add(5, canon.neg(5)), 0)

    def test_rot_is_multiplication_by_power_of_two(self):
        r = Ring(16)
        for a in (1, 3, 12345, 65534):
            for k in range(-16, 17):
                self.assertEqual(r.residue(r.rot(a, k)), a * pow(2, k, r.mask) % r.mask)

    def test_rot_right_halves_even_numbers(self):
        r = Ring(32)
        self.assertEqual(r.rot(262144, -1), 131072)
        self.assertEqual(r.decode(r.rot(r.encode(-24690), -1)), -12345)

    def test_encode_decode(self):
        r = Ring(8)
        for v in range(-127, 128):
            self.assertEqual(r.decode(r.encode(v)), v)
        with self.assertRaises(OverflowError):
            r.encode(128)

    def test_ctz(self):
        r = Ring(32)
        self.assertEqual(r.ctz(262144), 18)
        self.assertEqual(r.ctz(1), 0)
        self.assertEqual(r.ctz(0), 32)


class FoldTest(unittest.TestCase):
    def test_fold_matches_modulo(self):
        for k in range(1, 11):
            for x in range(1 << 10):
                self.assertEqual(fold(x, k), x % ((1 << k) - 1))
                self.assertEqual(nfold(x, k), x % ((1 << k) + 1))

    def test_fold_32bit(self):
        rng = random.Random(1)
        for _ in range(2000):
            x, k = rng.getrandbits(32), rng.randint(1, 31)
            self.assertEqual(fold(x, k), x % ((1 << k) - 1))
            self.assertEqual(nfold(x, k), x % ((1 << k) + 1))

    def test_fold_rejects_bad_arguments(self):
        with self.assertRaises(ValueError):
            fold(5, 0)
        with self.assertRaises(ValueError):
            nfold(-1, 3)


if __name__ == "__main__":
    unittest.main()
