"""Базовые двоичные схемы для сравнения с блоками «Триады» (задача 003).

Порты и разрядность — как у блоков из blocks.py, поэтому векторы и эталоны из
cases.py подходят и им. Две базы:

  B1 «прямая формула»: то, что написал бы инженер по определению
     (x % m, n % p == 0, вычитание модуля). Совпадает по смыслу со спецификациями
     из formal.py.
  B2 «без вида модуля»: взвешенная сумма битов (вес бита j — 2^j mod m) и сведение
     двоичным поиском (вычитание m·2^s по убыванию s). Не использует то, что модуль
     имеет вид 2^k ± 1, то есть обходится без свёрток «Триады».

Это не «лучшая возможная» двоичная схема, а две честные точки отсчёта. Умножение
на константу-обратную (Barrett) и последовательные делители не рассматриваются.
"""

from amaranth.hdl import Cat, Const, Module, Mux, Signal
from amaranth.lib import wiring
from amaranth.lib.wiring import In, Out

from triada.rns import RNS
from triada.sieve import FoldSieve as SievePlan

from .blocks import _divisible_expr, _residue_width, _sum_tree, residue_expr

__all__ = [
    "BinAdder32", "RingAdderFormula", "RingAdderCondSum",
    "ModFormula", "ModSum", "ModBarrett", "ToRNSFormula", "ToRNSSum", "ToRNSBarrett",
    "SieveFormula", "SieveSum", "SieveInverse", "CenterBinary", "CenterDMR", "CenterRes",
    "barrett_expr",
]


def mod_sum_expr(x, width, modulus):
    """x mod m: взвешенная сумма битов и двоичное сведение. Без свёрток 2^k ± 1."""
    weights = [pow(2, j, modulus) for j in range(width)]
    total = _sum_tree(Mux(x[j], w, 0) for j, w in enumerate(weights))
    bound = sum(weights)
    value = total
    for s in reversed(range((bound // modulus).bit_length())):
        step = modulus << s
        value = Mux(value >= step, value - step, value)
    return value


class BinAdder32(wiring.Component):
    """Обычный двоичный сумматор 32 бита (a + b по модулю 2^32). Только масштаб: функция другая."""

    def __init__(self, n=32):
        self.n = n
        super().__init__({"a": In(n), "b": In(n), "s": Out(n)})

    def elaborate(self, platform):
        m = Module()
        m.d.comb += self.s.eq(self.a + self.b)
        return m


class RingAdderFormula(wiring.Component):
    """(a + b) mod (2^n − 1) вычитанием модуля; «−0» гасится. Та же функция, что RingAdder(canonical_zero=True)."""

    def __init__(self, n=32):
        self.n = n
        super().__init__({"a": In(n), "b": In(n), "s": Out(n)})

    def elaborate(self, platform):
        m = Module()
        mod = (1 << self.n) - 1
        t = Signal(self.n + 1)
        m.d.comb += t.eq(self.a + self.b)
        m.d.comb += self.s.eq(Mux(t >= 2 * mod, t - 2 * mod, Mux(t >= mod, t - mod, t)))
        return m


class _Mod(wiring.Component):
    """x mod modulus; способ — в потомках."""

    def __init__(self, width=32, modulus=65535):
        self.width, self.modulus = width, modulus
        super().__init__({"x": In(width), "r": Out((modulus - 1).bit_length())})

    def expr(self):
        raise NotImplementedError

    def elaborate(self, platform):
        m = Module()
        m.d.comb += self.r.eq(self.expr())
        return m


class ModFormula(_Mod):
    """B1: x % m."""

    def expr(self):
        return self.x % self.modulus


class ModSum(_Mod):
    """B2: взвешенная сумма битов и сведение."""

    def expr(self):
        return mod_sum_expr(self.x, self.width, self.modulus)


class _ToRNS(wiring.Component):
    def __init__(self, width=32, n=16):
        self.width, self.rns = width, RNS(n)
        super().__init__({"x": In(width), **{f"r{i}": Out(_residue_width(mod)) for i, mod in enumerate(self.rns.moduli)}})

    def residue(self, modulus):
        raise NotImplementedError

    def elaborate(self, platform):
        m = Module()
        for i, mod in enumerate(self.rns.moduli):
            m.d.comb += getattr(self, f"r{i}").eq(self.residue(mod))
        return m


class ToRNSFormula(_ToRNS):
    """B1: x % m по каждому каналу."""

    def residue(self, modulus):
        return self.x % modulus


class ToRNSSum(_ToRNS):
    """B2: взвешенная сумма по каждому каналу (для 2^16 — младшие биты, как и везде)."""

    def residue(self, modulus):
        if modulus & (modulus - 1) == 0:
            return self.x[:modulus.bit_length() - 1]
        return mod_sum_expr(self.x, self.width, modulus)


class _Sieve(wiring.Component):
    """Делимость N на покрытые простые и наименьший гарантированный делитель; способ делимости — в потомках."""

    def __init__(self, K=31, width=32):
        plan = SievePlan(K)
        self.width, self.primes, self.certain = width, plan.covered, plan.certain
        super().__init__({
            "n": In(width),
            "hits": Out(len(self.primes)),
            "found": Out(1),
            "smallest": Out(range(max(self.certain) + 1)),
        })

    def divisible(self, p):
        raise NotImplementedError

    def elaborate(self, platform):
        m = Module()
        flags = {}
        for i, p in enumerate(self.primes):
            flags[p] = Signal(name=f"div_{p}")
            m.d.comb += [flags[p].eq(self.divisible(p)), self.hits[i].eq(flags[p])]
        smallest = Const(0)
        for p in reversed(self.certain):
            smallest = Mux(flags[p], p, smallest)
        m.d.comb += [self.smallest.eq(smallest), self.found.eq(Cat(*(flags[p] for p in self.certain)).any())]
        return m


class SieveFormula(_Sieve):
    """B1: n % p == 0 для каждого p."""

    def divisible(self, p):
        return (self.n % p) == 0


class SieveSum(_Sieve):
    """B2: взвешенная сумма всех 32 битов N по каждому p и сравнение с кратными p (без свёрток)."""

    def divisible(self, p):
        return _divisible_expr(self.n, p)


class CenterBinary(wiring.Component):
    """Только двоичная сверка: answer · spf == N. Без каналов вычетов."""

    def __init__(self, width=32):
        self.width = width
        super().__init__({
            "n": In(width), "answer": In(width), "spf": In(width),
            "binary_ok": Out(1), "ok": Out(1),
        })

    def elaborate(self, platform):
        m = Module()
        m.d.comb += self.binary_ok.eq(self.answer * self.spf == self.n)
        m.d.comb += self.ok.eq(self.binary_ok)
        return m


# --- Сильные базы (задача 008) ---


def barrett_expr(x, width, modulus):
    """x mod m методом Баррета: q = (x · ⌊2^width / m⌋) >> width, r = x − q·m, одна поправка.

    Для x < 2^width оценка q не меньше ⌊x / m⌋ − 1, поэтому r < 2m и хватает одной поправки.
    """
    mu = (1 << width) // modulus
    q = (x * mu) >> width
    r = x - q * modulus
    return Mux(r >= modulus, r - modulus, r)


class RingAdderCondSum(wiring.Component):
    """B3: условная сумма. a + b и a + b + 1 считаются параллельно, перенос выбирает результат; «−0» гасится.

    Убирает вторую цепочку переноса, которая в кольцевом сумматоре идёт после первой.
    """

    def __init__(self, n=32):
        self.n = n
        super().__init__({"a": In(n), "b": In(n), "s": Out(n)})

    def elaborate(self, platform):
        m = Module()
        n, mask = self.n, (1 << self.n) - 1
        t0, t1 = Signal(n + 1), Signal(n + 1)
        m.d.comb += [t0.eq(self.a + self.b), t1.eq(self.a + self.b + 1)]
        wrapped = Signal(n)
        m.d.comb += wrapped.eq(Mux(t0[n], t1[:n], t0[:n]))
        m.d.comb += self.s.eq(Mux(wrapped == mask, 0, wrapped))
        return m


class ModBarrett(_Mod):
    """B3: метод Баррета."""

    def expr(self):
        return barrett_expr(self.x, self.width, self.modulus)


class ToRNSBarrett(_ToRNS):
    """B3: метод Баррета по каждому каналу (для 2^16 — младшие биты)."""

    def residue(self, modulus):
        if modulus & (modulus - 1) == 0:
            return self.x[:modulus.bit_length() - 1]
        return barrett_expr(self.x, self.width, modulus)


class SieveInverse(_Sieve):
    """B3: n делится на нечётное p, если (n · p⁻¹ mod 2^width) ≤ ⌊(2^width − 1) / p⌋ (Гранлунд — Монтгомери)."""

    def divisible(self, p):
        inverse = pow(p, -1, 1 << self.width)
        limit = ((1 << self.width) - 1) // p
        product = (self.n * inverse)[:self.width]
        return product <= limit


class CenterDMR(wiring.Component):
    """B2: двойная двоичная сверка. Вторая копия считает произведение по половинкам ответа, чтобы Yosys не слил копии.

    ok = обе копии сошлись. В исправной схеме ok равен answer · spf == N.
    """

    def __init__(self, width=32):
        self.width = width
        super().__init__({"n": In(width), "answer": In(width), "spf": In(width), "binary_ok": Out(1), "ok": Out(1)})

    def elaborate(self, platform):
        m = Module()
        half = self.width // 2
        first = self.answer * self.spf == self.n
        second = (((self.answer[half:] * self.spf) << half) + self.answer[:half] * self.spf) == self.n
        m.d.comb += [self.binary_ok.eq(first), self.ok.eq(first & second)]
        return m


class CenterRes(wiring.Component):
    """B3 и B4: двоичная сверка и один канал вычетов по модулю modulus (65535 или малый 255). «Триада» с одним каналом."""

    def __init__(self, width=32, modulus=65535):
        self.width, self.modulus = width, modulus
        super().__init__({"n": In(width), "answer": In(width), "spf": In(width), "binary_ok": Out(1), "ok": Out(1)})

    def elaborate(self, platform):
        m = Module()
        w = _residue_width(self.modulus)
        ra, rs, rn = (Signal(w, name=f"{s}_{self.modulus}") for s in ("ra", "rs", "rn"))
        m.d.comb += [
            ra.eq(residue_expr(self.answer, self.width, self.modulus)),
            rs.eq(residue_expr(self.spf, self.width, self.modulus)),
            rn.eq(residue_expr(self.n, self.width, self.modulus)),
        ]
        product = Signal(2 * w, name=f"prod_{self.modulus}")
        m.d.comb += product.eq(ra * rs)
        channel = residue_expr(product, len(product), self.modulus) == rn
        binary = self.answer * self.spf == self.n
        m.d.comb += [self.binary_ok.eq(binary), self.ok.eq(binary & channel)]
        return m
