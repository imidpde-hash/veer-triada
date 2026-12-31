import unittest

from triada.demo import factor, factor_timed


def brute(n):
    """Эталон: наибольший собственный делитель прямым перебором делителей."""
    p = 2
    while p * p <= n:
        if n % p == 0:
            return n // p
        p += 1
    return 1


class DemoTest(unittest.TestCase):
    def test_reference_numbers(self):
        cases = {
            2: 1,
            61: 1,
            73: 1,
            262144: 131072,
            262143: 87381,
            255255: 85085,
            262139: 1,
            67 * 257: 257,
            1234567: 9721,
            65521 * 65519: 65521,
        }
        for n, want in cases.items():
            self.assertEqual(factor(n), want, n)

    def test_factor_matches_trial_division(self):
        for n in range(2, 2001):
            self.assertEqual(factor(n), brute(n), n)

    def test_factor_timed_verified(self):
        for n in (262144, 262143, 1234567, 262139):
            r = factor_timed(n)
            self.assertEqual(r.answer, brute(n), n)
            self.assertEqual(r.answer, r.n // r.spf)
            self.assertTrue(r.verified)
            self.assertGreaterEqual(r.seconds, 0.0)

    def test_factor_domain(self):
        for bad in (0, 1, -5, 2**32, 2.0):
            with self.assertRaises(ValueError):
                factor(bad)

    def test_factor_returns_int(self):
        self.assertIsInstance(factor(1234567), int)


if __name__ == "__main__":
    unittest.main()
