"""Быстрые тесты наборов векторов (cases.py): от них зависит, что проверка сита и нетлистов не пропускает ошибки."""

import random
import unittest

from triada.ring import fold, nfold
from triada.sieve import FoldSieve
from triada_rtl.cases import CASES, covered_primes, sieve_comparator_values
from triada_rtl.verify import BLOCKS


def _weighted_sum(residue, p, width):
    """Сумма весов 2^j mod p по единичным битам остатка — то, что считает схема сита."""
    return sum(pow(2, j, p) for j in range(width) if residue >> j & 1)


class SievePrimesTest(unittest.TestCase):
    def test_independent_lists_match_model(self):
        for K in (16, 31):
            plan = FoldSieve(K)
            covered, certain = covered_primes(K)
            self.assertEqual(covered, plan.covered, f"K = {K}: покрытые простые")
            self.assertEqual(certain, plan.certain, f"K = {K}: гарантированные простые")

    def test_known_numbers(self):
        covered, certain = covered_primes(31)
        self.assertEqual((len(covered), len(certain)), (47, 17))
        self.assertEqual(certain[-1], 61)  # сплошь от 3 до 61
        self.assertNotIn(67, covered)  # первое непокрытое: ловушка 67·257


class ComparatorCoverageTest(unittest.TestCase):
    def test_every_reachable_comparator_is_hit(self):
        """Для каждого простого p и каждого t, при котором сумма может равняться t·p, есть вектор,
        на котором схема сита сравнивает ровно с t·p (считаем независимо по остатку и весам)."""
        plan = FoldSieve(31)
        values = sieve_comparator_values(plan)
        self.assertGreater(len(values), 0)
        hit = {p: set() for p in plan.covered}
        for n in values:
            for p in plan.covered:
                kind, k = plan.route[p]
                residue = fold(n, k) if kind == "cyc" else nfold(n, k)
                total = _weighted_sum(residue, p, k if kind == "cyc" else k + 1)
                if total % p == 0:
                    hit[p].add(total // p)
        for p in plan.covered:
            kind, k = plan.route[p]
            weights = [pow(2, j, p) for j in range(k)]
            reach = 1  # битовая маска достижимых сумм по подмножествам битов 0..k-1
            for w in weights:
                reach |= reach << w
            all_ones = sum(weights) if kind == "cyc" else None  # «−0» у FOLD схема сворачивает в 0: остатка 2^k − 1 не бывает
            feasible = {s // p for s in range(0, sum(weights) + 1, p) if reach >> s & 1 and s != all_ones}
            self.assertLessEqual(feasible, hit[p], f"p = {p}: не достигнуты сравнения t = {sorted(feasible - hit[p])}")


class ShapesTest(unittest.TestCase):
    def test_every_block_has_cases(self):
        self.assertEqual(set(CASES), {name for name, _, _ in BLOCKS})

    def test_cheap_cases_are_consistent(self):
        for name in ("ring_adder32", "negator32", "ctz32", "fold32_k16"):
            inputs, expected, note = CASES[name](random.Random(1))
            lengths = {len(v) for v in list(inputs.values()) + list(expected.values())}
            self.assertEqual(len(lengths), 1, f"{name}: входы и ответы разной длины")
            self.assertTrue(note)


if __name__ == "__main__":
    unittest.main()
