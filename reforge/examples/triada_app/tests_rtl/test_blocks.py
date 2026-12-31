"""Быстрые тесты схемы. Запуск: ..\\.venv\\Scripts\\python -m unittest discover -s tests_rtl"""

import random
import unittest

from amaranth.sim import Simulator

from triada.lpd import Engine
from triada.ring import Ring, fold, nfold
from triada.rns import RNS
from triada.sieve import FoldSieve as SievePlan
from triada_rtl.blocks import CenterCheck, Ctz, FoldBank, FoldSieve, RingAdder, Rotator, ToRNS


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


class BlocksTest(unittest.TestCase):
    def test_ring_adder_negative_zero(self):
        for canonical, expected in ((True, 0), (False, 2**32 - 1)):
            dut = RingAdder(32, canonical_zero=canonical)

            def step(c, v):
                c.set(dut.a, v[0])
                c.set(dut.b, v[1])
                return c.get(dut.s) != expected

            self.assertEqual(run(dut, [(5, Ring(32).neg(5))], step), [])

    def test_rotator_and_ctz(self):
        r = Ring(32)
        rot, ctz = Rotator(32), Ctz(32)

        def step_rot(c, v):
            c.set(rot.a, v[0])
            c.set(rot.k, v[1])
            return c.get(rot.s) != r.rot(*v)

        def step_ctz(c, a):
            c.set(ctz.a, a)
            return c.get(ctz.count) != r.ctz(a)

        self.assertEqual(run(rot, [(262144, 31), (1, 5), (2**32 - 2, 1)], step_rot), [])
        self.assertEqual(run(ctz, [0, 1, 262144, 2**31], step_ctz), [])

    def test_folds(self):
        ks = [1, 2, 3, 8, 16, 31]
        dut = FoldBank(32, ks)
        rng = random.Random(1)

        def step(c, x):
            c.set(dut.x, x)
            return any(c.get(getattr(dut, f"cyc{k}")) != fold(x, k) or c.get(getattr(dut, f"neg{k}")) != nfold(x, k) for k in ks)

        self.assertEqual(run(dut, [0, 2**32 - 1] + [rng.getrandbits(32) for _ in range(200)], step), [])

    def test_to_rns_reference(self):
        dut = ToRNS(32, 16)

        def step(c, x):
            c.set(dut.x, x)
            return tuple(c.get(getattr(dut, f"r{i}")) for i in range(4)) != RNS(16).to_rns(x)

        self.assertEqual(run(dut, [262144, 131072, 2**32 - 1], step), [])

    def test_sieve_reference_and_trap(self):
        plan, dut = SievePlan(31), FoldSieve(31, 32)

        def step(c, n):
            c.set(dut.n, n)
            hits = c.get(dut.hits)
            got = [p for i, p in enumerate(dut.primes) if hits >> i & 1]
            smallest = c.get(dut.smallest) if c.get(dut.found) else None
            return got != plan.divisors(n) or smallest != plan.smallest_certain(n)

        self.assertEqual(run(dut, [262143, 255255, 67 * 257, 3, 61, 73, 2**32 - 1], step), [])

    def test_center_check(self):
        engine, dut = Engine(seed=1), CenterCheck(32, 16)

        def step(c, v):
            c.set(dut.n, v[0])
            c.set(dut.answer, v[1])
            c.set(dut.spf, v[2])
            return bool(c.get(dut.ok)) != all(engine.center_check(*v).values())

        vectors = [(262144, 131072, 2), (262144, 131073, 2), (65521 * 65519, 65521, 65519), (65521 * 65519, 65521, 65518)]
        self.assertEqual(run(dut, vectors, step), [])


if __name__ == "__main__":
    unittest.main()
