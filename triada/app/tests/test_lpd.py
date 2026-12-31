import random
import unittest

from triada.lpd import Engine


def brute(n):
    p = 2
    while p * p <= n:
        if n % p == 0:
            return n // p
        p += 1
    return 1


class LargestProperDivisorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine(seed=20261029)

    def test_reference_numbers(self):
        cases = {
            262144: (131072, "CTZ"),
            262143: (87381, "FOLD"),
            255255: (85085, "FOLD"),
            262139: (1, "MR"),
            65521 * 65519: (65521, "RHO"),
            67 * 257: (257, "RHO"),
            2: (1, "CTZ"),
            61: (1, "FOLD"),
            73: (1, "MR"),
        }
        for n, (answer, path) in cases.items():
            res = self.engine.largest_proper_divisor(n)
            self.assertEqual((res.answer, res.path), (answer, path), n)
            self.assertTrue(res.verified, n)

    def test_exhaustive_small(self):
        for n in range(2, 5001):
            self.assertEqual(self.engine.largest_proper_divisor(n).answer, brute(n), n)

    def test_domain(self):
        for bad in (0, 1, -5, 2**32, 2.0):
            with self.assertRaises(ValueError):
                self.engine.largest_proper_divisor(bad)

    def test_center_check_catches_bit_flips(self):
        rng = random.Random(4)
        for _ in range(500):
            n = rng.randrange(2, 1 << 32)
            res = self.engine.largest_proper_divisor(n)
            bit = 1 << rng.randrange(32)
            for a, p in ((res.answer ^ bit, res.spf), (res.answer, res.spf ^ bit)):
                checks = self.engine.center_check(n, a, p)
                self.assertFalse(all(v for k, v in checks.items() if k != "binary"), n)

    def test_is_prime_matches_trial_division(self):
        for n in range(10000):
            self.assertEqual(self.engine.is_prime(n), n >= 2 and brute(n) == 1, n)

    def test_seed_reproducible(self):
        n = 65521 * 65519
        a = Engine(seed=7).largest_proper_divisor(n).counters
        b = Engine(seed=7).largest_proper_divisor(n).counters
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
