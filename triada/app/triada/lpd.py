"""Наибольший собственный делитель N: CTZ -> FOLD -> Миллер - Рабин -> Поллард - Брент.

Ответ сверяется в центре двумя путями: двоичным (answer * spf == N) и по
вычетам в каналах RNS (теневой контроль). Домен Ф0: 2 <= N < 2^32.
"""

import random
from dataclasses import dataclass, field
from math import gcd

from .rns import RNS
from .sieve import FoldSieve

__all__ = ["DOMAIN_LIMIT", "MR_BASES", "Counters", "Result", "Engine"]

DOMAIN_LIMIT = 1 << 32
# Детерминированно для N < 4 759 123 141 (Jaeschke 1993); в Ф0 проверено только эмпирически.
MR_BASES = (2, 7, 61)


@dataclass
class Counters:
    mulmod: int = 0
    gcd: int = 0
    rho_restarts: int = 0


@dataclass
class Result:
    n: int
    answer: int
    spf: int
    path: str
    counters: Counters
    checks: dict = field(default_factory=dict)

    @property
    def verified(self) -> bool:
        return bool(self.checks) and all(self.checks.values())


class Engine:
    """Конвейер «Триады». seed задаёт затравки ρ-метода: роль «ядра» — источник случайности."""

    def __init__(self, K: int = 31, seed=None, rns_n: int = 16):
        self.sieve = FoldSieve(K)
        self.rng = random.Random(seed)
        self.rns = RNS(rns_n)

    @staticmethod
    def _mul(a: int, b: int, m: int, c: Counters) -> int:
        c.mulmod += 1
        return a * b % m

    def _pow(self, a: int, e: int, m: int, c: Counters) -> int:
        result = 1
        a %= m
        while e:
            if e & 1:
                result = self._mul(result, a, m, c)
            e >>= 1
            if e:
                a = self._mul(a, a, m, c)
        return result

    def is_prime(self, n: int, c: Counters = None) -> bool:
        if c is None:
            c = Counters()
        if n < 2:
            return False
        for p in MR_BASES:
            if n % p == 0:
                return n == p
        d, s = n - 1, 0
        while d % 2 == 0:
            d //= 2
            s += 1
        for a in MR_BASES:
            x = self._pow(a, d, n, c)
            if x == 1 or x == n - 1:
                continue
            for _ in range(s - 1):
                x = self._mul(x, x, n, c)
                if x == n - 1:
                    break
            else:
                return False
        return True

    def _rho(self, n: int, c: Counters) -> int:
        """Нетривиальный делитель нечётного составного n (вариант Брента)."""
        while True:
            y = self.rng.randrange(1, n)
            shift = self.rng.randrange(1, n)
            step, g, r, q = 128, 1, 1, 1
            x = ys = y
            while g == 1:
                x = y
                for _ in range(r):
                    y = (self._mul(y, y, n, c) + shift) % n
                k = 0
                while k < r and g == 1:
                    ys = y
                    for _ in range(min(step, r - k)):
                        y = (self._mul(y, y, n, c) + shift) % n
                        q = self._mul(q, abs(x - y), n, c)
                    g = gcd(q, n)
                    c.gcd += 1
                    k += step
                r <<= 1
            if g == n:
                g = 1
                while g == 1:
                    ys = (self._mul(ys, ys, n, c) + shift) % n
                    g = gcd(abs(x - ys), n)
                    c.gcd += 1
            if 1 < g < n:
                return g
            c.rho_restarts += 1

    def _factor(self, n: int, c: Counters) -> list:
        if n == 1:
            return []
        if self.is_prime(n, c):
            return [n]
        d = self._rho(n, c)
        return self._factor(d, c) + self._factor(n // d, c)

    def center_check(self, n: int, answer: int, spf: int) -> dict:
        """Сверка ответа: двоичный путь и каждый канал RNS отдельно."""
        checks = {"binary": answer * spf == n}
        for m in self.rns.moduli:
            checks[f"mod {m}"] = (answer % m) * (spf % m) % m == n % m
        return checks

    def largest_proper_divisor(self, n: int) -> Result:
        if not isinstance(n, int) or not 2 <= n < DOMAIN_LIMIT:
            raise ValueError(f"N должно быть целым в [2, 2^32), получено {n!r}")
        c = Counters()
        if n & 1 == 0:
            spf, path = 2, "CTZ"
        else:
            p = self.sieve.smallest_certain(n)
            if p is not None:
                spf, path = p, "FOLD"
            elif self.is_prime(n, c):
                spf, path = n, "MR"
            else:
                spf, path = min(self._factor(n, c)), "RHO"
        answer = n // spf
        return Result(n, answer, spf, path, c, self.center_check(n, answer, spf))
