"""FOLD-сито: делимость на многие малые простые за один проход сумматоров.

Если p | 2^k - 1, остаток N mod p берётся из циклической свёртки N mod (2^k - 1).
Если p | 2^k + 1 — из знакопеременной свёртки N mod (2^k + 1).
Найденный делитель гарантированно наименьший, только если он меньше первого
непокрытого простого: иначе меньший непокрытый делитель может пройти мимо сита.
"""

from math import isqrt

from .ring import fold, nfold

__all__ = ["primes_upto", "order_of_two", "FoldSieve"]


def primes_upto(n: int) -> list:
    if n < 2:
        return []
    flags = bytearray([1]) * (n + 1)
    flags[0] = flags[1] = 0
    for i in range(2, isqrt(n) + 1):
        if flags[i]:
            flags[i * i :: i] = bytes(len(range(i * i, n + 1, i)))
    return [i for i, f in enumerate(flags) if f]


def _prime_factors(n: int) -> set:
    out, d = set(), 2
    while d * d <= n:
        while n % d == 0:
            out.add(d)
            n //= d
        d += 1
    if n > 1:
        out.add(n)
    return out


def order_of_two(p: int) -> int:
    """Мультипликативный порядок числа 2 по нечётному простому p."""
    if p < 3 or p % 2 == 0:
        raise ValueError("нужно нечётное простое p")
    o = p - 1
    for q in _prime_factors(o):
        while o % q == 0 and pow(2, o // q, p) == 1:
            o //= q
    return o


class FoldSieve:
    """План свёрток: для каждого покрытого простого p — самая узкая свёртка.

    В железе все свёртки считаются одновременно, здесь — по очереди;
    результат тот же.
    """

    def __init__(self, K: int = 31, prime_limit: int = 1 << 16):
        self.K = K
        odd_primes = primes_upto(prime_limit)[1:]  # 2 не нужна: чётность решает CTZ
        plan = {}
        for p in odd_primes:
            o = order_of_two(p)
            if o % 2 == 0 and o // 2 <= K:
                key = ("neg", o // 2)
            elif o <= K:
                key = ("cyc", o)
            else:
                continue
            plan.setdefault(key, []).append(p)
        self.plan = dict(sorted(plan.items(), key=lambda kv: (kv[0][1], kv[0][0])))
        self.route = {p: key for key, ps in self.plan.items() for p in ps}
        self.covered = sorted(self.route)
        covered = set(self.covered)
        self.first_uncovered = next((p for p in odd_primes if p not in covered), None)
        limit = self.first_uncovered or prime_limit + 1
        self.certain = [p for p in self.covered if p < limit]

    @staticmethod
    def residue(N: int, key) -> int:
        kind, k = key
        return nfold(N, k) if kind == "neg" else fold(N, k)

    def divisors(self, N: int) -> list:
        """Все покрытые простые, делящие N, по остаткам свёрток."""
        residues = {key: self.residue(N, key) for key in self.plan}
        return [p for p in self.covered if residues[self.route[p]] % p == 0]

    def smallest_hit(self, N: int):
        """Наименьший покрытый делитель без гарантии, что он наименьший вообще."""
        hits = self.divisors(N)
        return hits[0] if hits else None

    def smallest_certain(self, N: int):
        """Наименьший простой делитель N, если сито находит его гарантированно."""
        cache = {}
        for p in self.certain:
            key = self.route[p]
            if key not in cache:
                cache[key] = self.residue(N, key)
            if cache[key] % p == 0:
                return p
        return None
