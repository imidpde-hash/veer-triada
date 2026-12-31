import random
import unittest

from triada.sieve import FoldSieve, order_of_two, primes_upto


class SieveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s16 = FoldSieve(16)
        cls.s31 = FoldSieve(31)

    def test_coverage_k16(self):
        self.assertEqual(len(self.s16.covered), 23)
        self.assertEqual(self.s16.first_uncovered, 37)

    def test_coverage_k31(self):
        self.assertEqual(len(self.s31.covered), 47)
        self.assertEqual(self.s31.first_uncovered, 67)
        self.assertEqual(self.s31.certain, [p for p in primes_upto(66) if p > 2])

    def test_routes(self):
        for p, (kind, k) in self.s31.route.items():
            modulus = (1 << k) + 1 if kind == "neg" else (1 << k) - 1
            self.assertEqual(modulus % p, 0, p)

    def test_divisors_match_modulo(self):
        rng = random.Random(3)
        for _ in range(2000):
            n = rng.randrange(3, 1 << 32)
            self.assertEqual(self.s31.divisors(n), [p for p in self.s31.covered if n % p == 0])

    def test_trap_67_times_257(self):
        n = 67 * 257
        self.assertEqual(self.s31.smallest_hit(n), 257)
        self.assertIsNone(self.s31.smallest_certain(n))

    def test_order_of_two(self):
        self.assertEqual(order_of_two(3), 2)
        self.assertEqual(order_of_two(7), 3)
        self.assertEqual(order_of_two(257), 16)
        self.assertEqual(order_of_two(65537), 32)


if __name__ == "__main__":
    unittest.main()
