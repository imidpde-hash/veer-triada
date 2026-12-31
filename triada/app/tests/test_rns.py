import random
import unittest

from triada.rns import RNS


class RNSTest(unittest.TestCase):
    def test_moduli_n16(self):
        s = RNS(16)
        self.assertEqual(s.moduli, (65535, 65536, 65537, 131071))
        self.assertEqual(s.M, 2**48 - 2**16)

    def test_reference_numbers(self):
        s = RNS(16)
        self.assertEqual(s.to_rns(262144), (4, 0, 65533, 2))
        self.assertEqual(s.to_rns(131072)[:3], (2, 0, 65535))
        self.assertEqual(s.from_rns(s.to_rns(131072)), 131072)

    def test_roundtrip_exhaustive_n4(self):
        s = RNS(4)
        for x in range(s.M):
            r = s.to_rns(x)
            self.assertEqual(s.from_rns(r), x)
            self.assertTrue(s.consistent(r))

    def test_operations_n16(self):
        s = RNS(16)
        rng = random.Random(2)
        for _ in range(2000):
            a, b = rng.randrange(s.M), rng.randrange(s.M)
            ra, rb = s.to_rns(a), s.to_rns(b)
            self.assertEqual(s.from_rns(s.add(ra, rb)), (a + b) % s.M)
            self.assertEqual(s.from_rns(s.sub(ra, rb)), (a - b) % s.M)
            self.assertEqual(s.from_rns(s.mul(ra, rb)), a * b % s.M)

    def test_single_error_detected_exhaustive_n4(self):
        s = RNS(4)
        for x in range(s.M):
            r = list(s.to_rns(x))
            for j, m in enumerate(s.moduli):
                orig = r[j]
                for v in range(m):
                    if v != orig:
                        r[j] = v
                        self.assertFalse(s.consistent(r), (x, j, v))
                r[j] = orig

    def test_overflow_detected(self):
        s = RNS(16)
        a = 2**40
        b = 2**10  # a * b = 2^50 лежит в [M, M_all)
        self.assertTrue(s.M <= a * b < s.M_all)
        self.assertFalse(s.consistent(s.mul(s.to_rns(a), s.to_rns(b))))

    def test_redundant_modulus_for_odd_n(self):
        self.assertEqual(RNS(5).redundant, 127)  # 63 делит 3 вместе с 33


if __name__ == "__main__":
    unittest.main()
