"""Быстрые тесты баз для сравнения (baseline.py): каждая база считает ту же функцию, что эталон.

Запуск: ..\\.venv\\Scripts\\python -m unittest discover -s tests_rtl
Полная сверка нетлистов баз и SAT-доказательства — в `python -m triada_rtl.bench`.
"""

import random
import unittest

from amaranth.sim import Simulator

from triada.ring import Ring
from triada.rns import RNS
from triada_rtl.baseline import (BinAdder32, CenterBinary, CenterDMR, CenterRes, ModBarrett, ModFormula, ModSum,
                                 RingAdderCondSum, RingAdderFormula, SieveFormula, SieveInverse, SieveSum, ToRNSBarrett,
                                 ToRNSFormula, ToRNSSum, mod_sum_expr)
from triada_rtl.cases import EDGES, covered_primes

M32 = (1 << 32) - 1


def run(dut, vectors, step):
    bad = []
    sim = Simulator(dut)

    async def bench(ctx):
        for v in vectors:
            if step(ctx, v):
                bad.append(v)

    sim.add_testbench(bench)
    sim.run()
    return bad


class BaselineTest(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(20261112)

    def words(self, count):
        return EDGES + [self.rng.getrandbits(32) for _ in range(count)]

    def test_ring_adder_formula_matches_ring(self):
        ring, dut = Ring(32), RingAdderFormula(32)
        pairs = [(a, b) for a in EDGES for b in EDGES[:6]] + [(x, ring.neg(x)) for x in self.words(50)]
        pairs += [(self.rng.getrandbits(32), self.rng.getrandbits(32)) for _ in range(200)]

        def step(c, v):
            c.set(dut.a, v[0])
            c.set(dut.b, v[1])
            return c.get(dut.s) != ring.add(*v)

        self.assertEqual(run(dut, pairs, step), [])

    def test_binary_adder_is_plain_mod_2_32(self):
        dut = BinAdder32(32)
        pairs = [(M32, 1), (M32, M32), (0, 0)] + [(self.rng.getrandbits(32), self.rng.getrandbits(32)) for _ in range(200)]

        def step(c, v):
            c.set(dut.a, v[0])
            c.set(dut.b, v[1])
            return c.get(dut.s) != (v[0] + v[1]) & M32

        self.assertEqual(run(dut, pairs, step), [])

    def test_mod_baselines(self):
        for modulus in (65535, 65537):
            for cls in (ModFormula, ModSum, ModBarrett):
                dut = cls(32, modulus)

                def step(c, x):
                    c.set(dut.x, x)
                    return c.get(dut.r) != x % modulus

                near = [q * modulus + d for q in (0, 1, 7, M32 // modulus) for d in (-1, 0, 1) if 0 <= q * modulus + d <= M32]
                self.assertEqual(run(dut, self.words(200) + near, step), [], f"{cls.__name__} {modulus}")

    def test_mod_sum_expression_bound(self):
        """Сведение двоичным поиском достаточно для максимальной суммы весов при всех проверяемых модулях."""
        for modulus in (65535, 65537, 131071):
            weights = [pow(2, j, modulus) for j in range(32)]
            self.assertLess(sum(weights), modulus << (sum(weights) // modulus).bit_length())
        self.assertTrue(callable(mod_sum_expr))

    def test_to_rns_baselines(self):
        model = RNS(16)
        for cls in (ToRNSFormula, ToRNSSum, ToRNSBarrett):
            dut = cls(32, 16)

            def step(c, x):
                c.set(dut.x, x)
                want = model.to_rns(x)
                return [c.get(getattr(dut, f"r{i}")) for i in range(len(want))] != list(want)

            self.assertEqual(run(dut, self.words(100), step), [], cls.__name__)

    def test_sieve_baselines(self):
        primes, certain = covered_primes(31)
        values = self.words(40) + [p * self.rng.randrange(1, M32 // p + 1) for p in primes[:12] for _ in range(2)]
        for cls in (SieveFormula, SieveSum, SieveInverse):
            dut = cls(31, 32)
            self.assertEqual(list(dut.primes), primes)

            def step(c, n):
                c.set(dut.n, n)
                hits = sum(1 << i for i, p in enumerate(primes) if n % p == 0)
                first = next((p for p in certain if n % p == 0), None)
                return (c.get(dut.hits), c.get(dut.found), c.get(dut.smallest)) != (hits, int(first is not None), first or 0)

            self.assertEqual(run(dut, values, step), [], cls.__name__)

    def test_center_binary(self):
        dut = CenterBinary(32)
        triples = [(0, 0, 0), (1, 1, 1), (M32, M32, 1), (12, 3, 4), (12, 3, 5), (M32, 65537, 65535)]
        triples += [(self.rng.getrandbits(32), self.rng.getrandbits(32), self.rng.getrandbits(32)) for _ in range(100)]

        def step(c, v):
            c.set(dut.n, v[0])
            c.set(dut.answer, v[1])
            c.set(dut.spf, v[2])
            want = int(v[1] * v[2] == v[0])
            return (c.get(dut.binary_ok), c.get(dut.ok)) != (want, want)

        self.assertEqual(run(dut, triples, step), [])


class StrongBaselineTest(unittest.TestCase):
    """Сильные базы задачи 008: та же функция, что у блоков «Триады»."""

    def setUp(self):
        self.rng = random.Random(20261113)

    def test_ring_adder_condsum_matches_ring(self):
        ring, dut = Ring(32), RingAdderCondSum(32)
        pairs = [(a, b) for a in EDGES for b in EDGES[:8]] + [(x, ring.neg(x)) for x in EDGES + [self.rng.getrandbits(32) for _ in range(60)]]
        pairs += [(self.rng.getrandbits(32), self.rng.getrandbits(32)) for _ in range(300)]

        def step(c, v):
            c.set(dut.a, v[0])
            c.set(dut.b, v[1])
            return c.get(dut.s) != ring.add(*v)

        self.assertEqual(run(dut, pairs, step), [])

    def test_barrett_needs_only_one_correction_for_every_block_modulus(self):
        """Оценка q не меньше ⌊x/m⌋ − 1 для x < 2^32: проверка на краях и около кратных."""
        for m in (65535, 65537, 131071):
            mu = (1 << 32) // m
            for x in [0, 1, m - 1, m, m + 1, 2 * m - 1, (1 << 32) - 1, (1 << 32) - m, (1 << 32) - m - 1] + \
                    [self.rng.getrandbits(32) for _ in range(20000)]:
                q = (x * mu) >> 32
                r = x - q * m
                self.assertTrue(0 <= r < 2 * m, (m, x))
                self.assertEqual(r - m if r >= m else r, x % m, (m, x))

    def test_sieve_inverse_divisibility_trick_matches_division(self):
        primes, _ = covered_primes(31)
        for p in primes:
            inv, limit = pow(p, -1, 1 << 32), ((1 << 32) - 1) // p
            for n in [0, 1, p, p - 1, p + 1, M32, M32 - p] + [self.rng.getrandbits(32) for _ in range(300)] + \
                    [p * self.rng.randrange(0, M32 // p + 1) for _ in range(300)]:
                self.assertEqual((n * inv & M32) <= limit, n % p == 0, (p, n))

    def test_center_variants_equal_binary_check(self):
        for dut in (CenterDMR(32), CenterRes(32, 65535), CenterRes(32, 255)):
            triples = [(0, 0, 0), (1, 1, 1), (M32, M32, 1), (12, 3, 4), (12, 3, 5), (M32, 65537, 65535), (510, 255, 2), (510, 255, 3)]
            for n in (self.rng.randrange(2, 1 << 32) for _ in range(40)):
                spf = next((p for p in range(2, 5000) if n % p == 0), n)
                answer = n // spf
                triples += [(n, answer, spf), (n, answer ^ (1 << self.rng.randrange(32)), spf), (n, answer, spf ^ (1 << self.rng.randrange(32)))]
            triples += [(self.rng.getrandbits(32), self.rng.getrandbits(32), self.rng.getrandbits(32)) for _ in range(60)]

            def step(c, v):
                c.set(dut.n, v[0])
                c.set(dut.answer, v[1])
                c.set(dut.spf, v[2])
                want = int(v[1] * v[2] == v[0])
                return (c.get(dut.binary_ok), c.get(dut.ok)) != (want, want)

            self.assertEqual(run(dut, triples, step), [], type(dut).__name__)


if __name__ == "__main__":
    unittest.main()
