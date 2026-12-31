"""Законы алгебры и истина «по построению» для модели Ф0.

Эти тесты не сравнивают модель с её же копией: законы колец и вычетов записаны независимо, а в тестах конвейера
ответ известен заранее из построения числа (N = p·q, N = p^k, N = 2^k·q), эталонная реализация не нужна.
Зерно фиксировано, число случаев — константы в начале файла. Запуск: python -m unittest tests.test_laws -v
"""

import random
import unittest
from math import isqrt

from triada.lpd import Engine
from triada.ring import Ring, fold, nfold
from triada.rns import RNS
from triada.sieve import FoldSieve, primes_upto

SEED = 20261031
CASES = 4000
N = 32
M = (1 << N) - 1
R = Ring(N)
PRIMES16 = primes_upto(1 << 16)  # простые < 2^16: произведение двух всегда < 2^32


def canon(x: int) -> int:
    """Единственный представитель класса по модулю 2^32 − 1 в виде, который выдаёт кольцо с гашением «−0»."""
    return x % M


class RingLaws(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(SEED)

    def words(self, count=CASES):
        special = [0, 1, 2, M, M - 1, 1 << 31, (1 << 31) - 1, 0xFFFF, 0x10000, 0x55555555, 0xAAAAAAAA]
        return special + [self.rng.getrandbits(N) for _ in range(count)]

    def test_add_is_addition_modulo_m(self):
        for a in self.words(500):
            for b in self.rng.sample(self.words(20), 5):
                self.assertEqual(R.add(a, b), canon(a + b))

    def test_commutative_associative(self):
        for _ in range(CASES):
            a, b, c = (self.rng.getrandbits(N) for _ in range(3))
            self.assertEqual(R.add(a, b), R.add(b, a))
            self.assertEqual(R.add(R.add(a, b), c), R.add(a, R.add(b, c)))

    def test_identity_and_inverse(self):
        for a in self.words():
            self.assertEqual(R.add(a, 0), canon(a))
            self.assertEqual(R.add(a, R.neg(a)), 0)  # a + (−a) = +0, никогда не «−0»
            self.assertEqual(R.neg(R.neg(a)), canon(a))

    def test_negative_zero_never_appears(self):
        for _ in range(CASES):
            a, b = self.rng.getrandbits(N), self.rng.getrandbits(N)
            for out in (R.add(a, b), R.neg(a), R.rot(a, self.rng.randrange(-40, 41))):
                self.assertNotEqual(out, M)
        # «−0» на случайных входах почти не встречается: проверяем целенаправленно, где он возникает
        for a in self.words():
            self.assertNotEqual(R.add(a, R.neg(a)), M)  # a + (−a)
            self.assertNotEqual(R.add(a, M - a if a else M), M)
            for k in range(N):
                self.assertNotEqual(R.rot(0, k), M)
                self.assertNotEqual(R.rot(M, k), M)  # вход «−0» поворотом остаётся «−0», если не гасить
        self.assertEqual(R.neg(0), 0)
        self.assertEqual(R.neg(M), 0)
        self.assertEqual(R.add(0, M), 0)
        self.assertEqual(R.add(M, M), 0)

    def test_rotation_group(self):
        for _ in range(CASES):
            a = self.rng.getrandbits(N)
            i, j = self.rng.randrange(-70, 70), self.rng.randrange(-70, 70)
            self.assertEqual(R.rot(a, i + j), R.rot(R.rot(a, i), j))
            self.assertEqual(R.rot(a, N), canon(a))
            self.assertEqual(R.rot(a, 0), canon(a))

    def test_rotation_is_multiplication_and_distributes(self):
        for _ in range(CASES):
            a, b, k = self.rng.getrandbits(N), self.rng.getrandbits(N), self.rng.randrange(N)
            self.assertEqual(R.rot(a, k), canon(a * (1 << k)))
            self.assertEqual(R.rot(R.add(a, b), k), R.add(R.rot(a, k), R.rot(b, k)))

    def test_residue_homomorphism(self):
        for _ in range(CASES):
            a, b = self.rng.getrandbits(N), self.rng.getrandbits(N)
            self.assertEqual(R.residue(R.add(a, b)), (R.residue(a) + R.residue(b)) % M)
            self.assertEqual(R.residue(R.neg(a)), (-R.residue(a)) % M)

    def test_ctz_laws(self):
        for _ in range(CASES):
            a = self.rng.getrandbits(N) or 1
            c = R.ctz(a)
            self.assertEqual(a % (1 << c), 0)
            self.assertEqual((a >> c) & 1, 1)
        self.assertEqual(R.ctz(0), N)


class FoldLaws(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(SEED + 1)

    def test_fold_homomorphism_and_shift(self):
        for _ in range(CASES):
            k = self.rng.randrange(1, 33)
            x, y = self.rng.getrandbits(31), self.rng.getrandbits(31)
            m = (1 << k) - 1
            self.assertEqual(fold(x + y, k), (fold(x, k) + fold(y, k)) % m if m > 1 else 0)
            self.assertEqual(fold(x << k, k), fold(x, k))  # 2^k ≡ 1 (mod 2^k − 1)

    def test_nfold_negates_under_shift(self):
        for _ in range(CASES):
            k = self.rng.randrange(1, 31)
            x = self.rng.getrandbits(30)
            m = (1 << k) + 1
            self.assertEqual(nfold(x << k, k), (-nfold(x, k)) % m)  # 2^k ≡ −1 (mod 2^k + 1)
            self.assertEqual(nfold(x, k), x % m)

    def test_fold_range(self):
        for _ in range(CASES):
            k, x = self.rng.randrange(1, 33), self.rng.getrandbits(32)
            self.assertTrue(0 <= fold(x, k) < (1 << k) - 1 or (1 << k) - 1 == 1 and fold(x, k) == 0)
            self.assertTrue(0 <= nfold(x, k) < (1 << k) + 1)


class RnsLaws(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(SEED + 2)
        self.rns = RNS(16)

    def test_crt_roundtrip_and_homomorphism(self):
        M0 = self.rns.M
        for _ in range(CASES):
            a, b = self.rng.randrange(M0), self.rng.randrange(M0)
            ra, rb = self.rns.to_rns(a), self.rns.to_rns(b)
            self.assertEqual(self.rns.from_rns(ra), a)
            self.assertEqual(self.rns.from_rns(self.rns.add(ra, rb)), (a + b) % M0)
            self.assertEqual(self.rns.from_rns(self.rns.sub(ra, rb)), (a - b) % M0)
            self.assertEqual(self.rns.from_rns(self.rns.mul(ra, rb)), (a * b) % M0)

    def test_single_channel_error_always_detected(self):
        """Любое изменение одного канала выводит число за законный диапазон: проверяется выборкой по каналам и величинам ошибки."""
        for _ in range(CASES):
            x = self.rng.randrange(self.rns.M)
            r = list(self.rns.to_rns(x))
            ch = self.rng.randrange(len(r))
            m = self.rns.moduli[ch]
            r[ch] = (r[ch] + self.rng.randrange(1, m)) % m
            self.assertFalse(self.rns.consistent(tuple(r)), (x, ch))


class PipelineByConstruction(unittest.TestCase):
    """Ответ известен из построения числа: наибольший собственный делитель N = N / (наименьший простой делитель)."""

    @classmethod
    def setUpClass(cls):
        cls.engine = Engine(seed=SEED)

    def setUp(self):
        self.rng = random.Random(SEED + 3)

    def test_semiprimes(self):
        for _ in range(CASES):
            p, q = self.rng.choice(PRIMES16), self.rng.choice(PRIMES16)
            n = p * q
            res = self.engine.largest_proper_divisor(n)
            self.assertEqual(res.answer, max(p, q), (p, q))
            self.assertEqual(res.spf, min(p, q))
            self.assertTrue(res.verified)

    def test_prime_powers_and_powers_of_two_times_odd(self):
        for _ in range(CASES // 4):
            p = self.rng.choice(PRIMES16[1:])
            e = self.rng.randrange(2, 3)
            n = p ** e
            if n < 1 << 32:
                self.assertEqual(self.engine.largest_proper_divisor(n).answer, p ** (e - 1))
            k, q = self.rng.randrange(1, 12), self.rng.choice(PRIMES16[1:])
            n = (q << k)
            if n < 1 << 32:
                self.assertEqual(self.engine.largest_proper_divisor(n).answer, n // 2)

    def test_primes_have_answer_one(self):
        big = [p for p in primes_upto(1 << 17)[-200:]]
        for p in self.rng.sample(PRIMES16, 600) + big:
            self.assertEqual(self.engine.largest_proper_divisor(p).answer, 1, p)

    def test_sieve_finds_planted_small_factor(self):
        """N = p·q, p из гарантированных простых сита: сито обязано вернуть наименьший простой множитель."""
        sieve = FoldSieve(31)
        for _ in range(CASES):
            p = self.rng.choice(sieve.certain)
            q = self.rng.choice(PRIMES16[1:])
            n = p * q
            self.assertEqual(sieve.smallest_certain(n), min(p, q), (p, q))

    def test_no_false_hits_on_numbers_without_small_factors(self):
        sieve = FoldSieve(31)
        limit = sieve.first_uncovered
        checked = 0
        while checked < CASES:
            q1, q2 = self.rng.choice(PRIMES16), self.rng.choice(PRIMES16)
            if q1 > limit and q2 > limit:  # оба множителя больше всех гарантированных простых
                self.assertIsNone(sieve.smallest_certain(q1 * q2), (q1, q2))
                checked += 1


if __name__ == "__main__":
    unittest.main()
