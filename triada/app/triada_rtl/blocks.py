"""Блоки «Триады» как схема (Amaranth HDL). Все блоки комбинационные.

Эталон каждого блока — модель Ф0: ring.Ring, ring.fold/nfold, rns.RNS,
sieve.FoldSieve, lpd.Engine.center_check. План сита (какое простое через
какую свёртку) берётся из модели, чтобы схема и модель не расходились.
"""

from amaranth.hdl import Cat, Const, Module, Mux, Signal
from amaranth.lib import wiring
from amaranth.lib.wiring import In, Out

from triada.rns import RNS
from triada.sieve import FoldSieve as SievePlan

__all__ = [
    "fold_expr", "nfold_expr", "residue_expr",
    "RingAdder", "Negator", "Rotator", "Ctz", "Fold", "NFold", "FoldBank",
    "ToRNS", "FoldSieve", "CenterCheck",
]


def _sum_tree(values):
    values = list(values)
    if not values:
        return Const(0)
    while len(values) > 1:
        values = [values[i] + values[i + 1] if i + 1 < len(values) else values[i]
                  for i in range(0, len(values), 2)]
    return values[0]


def _reduce(value, bound, modulus):
    """value mod modulus для 0 <= value <= bound: выбор наибольшего кратного."""
    result = value
    for j in range(1, bound // modulus + 1):
        result = Mux(value >= j * modulus, value - j * modulus, result)
    return result


def fold_expr(x, width, k):
    """x mod (2^k - 1): сумма k-битных кусков и сворачивание переноса (кольцо)."""
    mask = (1 << k) - 1
    chunks, bound = [], 0
    for i in range(0, width, k):
        size = min(k, width - i)
        chunks.append(x[i:i + size])
        bound += (1 << size) - 1
    value = _sum_tree(chunks)
    while bound > mask:  # перенос из старшей части возвращается в младшую
        high = bound >> k
        value = value[:k] + value[k:]
        bound = max(high + (bound & mask), high - 1 + mask)
    return Mux(value == mask, 0, value)  # гашение «−0»


def nfold_expr(x, width, k):
    """x mod (2^k + 1): знакопеременная сумма кусков (вторая петля восьмёрки)."""
    modulus = (1 << k) + 1
    pos, neg, pos_max, neg_max = [], [], 0, 0
    for idx, i in enumerate(range(0, width, k)):
        size = min(k, width - i)
        chunk, chunk_max = x[i:i + size], (1 << size) - 1
        if idx % 2 == 0:
            pos.append(chunk)
            pos_max += chunk_max
        else:
            neg.append(chunk)
            neg_max += chunk_max
    offset = -(-neg_max // modulus) * modulus  # кратное модулю, не меньше суммы вычитаемых
    value = _sum_tree(pos) + offset - _sum_tree(neg)
    return _reduce(value, pos_max + offset, modulus)


def residue_expr(x, width, modulus):
    """x mod m для m = 2^n (младшие биты), 2^n - 1 (FOLD) или 2^n + 1 (NFOLD)."""
    if modulus & (modulus - 1) == 0:
        return x[:modulus.bit_length() - 1]
    if (modulus + 1) & modulus == 0:
        return fold_expr(x, width, modulus.bit_length())
    if (modulus - 1) & (modulus - 2) == 0:
        return nfold_expr(x, width, modulus.bit_length() - 1)
    raise ValueError(f"модуль {modulus} не вида 2^n, 2^n - 1, 2^n + 1")


def _residue_width(modulus):
    return (modulus - 1).bit_length()


def _divisible_expr(r, p):
    """p | r через сумму весов 2^j mod p и сравнение с кратными p."""
    weights = [pow(2, j, p) for j in range(len(r))]
    total = _sum_tree(Mux(r[j], w, 0) for j, w in enumerate(weights))
    return Cat(*(total == t * p for t in range(sum(weights) // p + 1))).any()


class RingAdder(wiring.Component):
    """a + b по модулю 2^n - 1: перенос из старшего разряда идёт в младший."""

    def __init__(self, n=32, canonical_zero=True):
        self.n, self.canonical_zero = n, canonical_zero
        super().__init__({"a": In(n), "b": In(n), "s": Out(n)})

    def elaborate(self, platform):
        m = Module()
        n, mask = self.n, (1 << self.n) - 1
        total = Signal(n + 1)
        wrapped = Signal(n)
        m.d.comb += [total.eq(self.a + self.b), wrapped.eq(total[:n] + total[n])]
        m.d.comb += self.s.eq(Mux(wrapped == mask, 0, wrapped) if self.canonical_zero else wrapped)
        return m


class Negator(wiring.Component):
    """−a в обратном коде: инверсия всех битов."""

    def __init__(self, n=32, canonical_zero=True):
        self.n, self.canonical_zero = n, canonical_zero
        super().__init__({"a": In(n), "s": Out(n)})

    def elaborate(self, platform):
        m = Module()
        mask = (1 << self.n) - 1
        inverted = Signal(self.n)
        m.d.comb += inverted.eq(~self.a)
        m.d.comb += self.s.eq(Mux(inverted == mask, 0, inverted) if self.canonical_zero else inverted)
        return m


class Rotator(wiring.Component):
    """Поворот влево на k: умножение на 2^k по модулю 2^n - 1."""

    def __init__(self, n=32, canonical_zero=True):
        self.n, self.canonical_zero = n, canonical_zero
        super().__init__({"a": In(n), "k": In(range(n)), "s": Out(n)})

    def elaborate(self, platform):
        m = Module()
        mask = (1 << self.n) - 1
        stage = self.a
        for b in range(len(self.k)):
            stage = Mux(self.k[b], stage.rotate_left(1 << b), stage)
        rotated = Signal(self.n)
        m.d.comb += rotated.eq(stage)
        m.d.comb += self.s.eq(Mux(rotated == mask, 0, rotated) if self.canonical_zero else rotated)
        return m


class Ctz(wiring.Component):
    """Число нулей в конце слова; для нуля — n."""

    def __init__(self, n=32):
        self.n = n
        super().__init__({"a": In(n), "count": Out(range(n + 1))})

    def elaborate(self, platform):
        m = Module()
        result = Const(self.n)
        for i in reversed(range(self.n)):
            result = Mux(self.a[i], i, result)
        m.d.comb += self.count.eq(result)
        return m


class Fold(wiring.Component):
    """x mod (2^k - 1)."""

    def __init__(self, width=32, k=16):
        self.width, self.k = width, k
        super().__init__({"x": In(width), "r": Out(k)})

    def elaborate(self, platform):
        m = Module()
        m.d.comb += self.r.eq(fold_expr(self.x, self.width, self.k))
        return m


class NFold(wiring.Component):
    """x mod (2^k + 1)."""

    def __init__(self, width=32, k=16):
        self.width, self.k = width, k
        super().__init__({"x": In(width), "r": Out(k + 1)})

    def elaborate(self, platform):
        m = Module()
        m.d.comb += self.r.eq(nfold_expr(self.x, self.width, self.k))
        return m


class FoldBank(wiring.Component):
    """Все свёртки FOLD и NFOLD для k из ks на одном входе (для сверки)."""

    def __init__(self, width, ks):
        self.width, self.ks = width, list(ks)
        members = {"x": In(width)}
        for k in self.ks:
            members[f"cyc{k}"] = Out(k)
            members[f"neg{k}"] = Out(k + 1)
        super().__init__(members)

    def elaborate(self, platform):
        m = Module()
        for k in self.ks:
            m.d.comb += getattr(self, f"cyc{k}").eq(fold_expr(self.x, self.width, k))
            m.d.comb += getattr(self, f"neg{k}").eq(nfold_expr(self.x, self.width, k))
        return m


class ToRNS(wiring.Component):
    """Перевод двоичного числа в вычеты по каналам RNS(n) через свёртки."""

    def __init__(self, width=32, n=16):
        self.width, self.rns = width, RNS(n)
        super().__init__({"x": In(width), **{f"r{i}": Out(_residue_width(mod)) for i, mod in enumerate(self.rns.moduli)}})

    def elaborate(self, platform):
        m = Module()
        for i, mod in enumerate(self.rns.moduli):
            m.d.comb += getattr(self, f"r{i}").eq(residue_expr(self.x, self.width, mod))
        return m


class FoldSieve(wiring.Component):
    """Делимость N на все покрытые простые за один проход и гарантированно наименьший делитель."""

    def __init__(self, K=31, width=32):
        self.plan, self.width = SievePlan(K), width
        self.primes, self.certain = self.plan.covered, self.plan.certain
        super().__init__({
            "n": In(width),
            "hits": Out(len(self.primes)),
            "found": Out(1),
            "smallest": Out(range(max(self.certain) + 1)),
        })

    def elaborate(self, platform):
        m = Module()
        residues = {}
        for kind, k in self.plan.plan:
            expr = nfold_expr(self.n, self.width, k) if kind == "neg" else fold_expr(self.n, self.width, k)
            residues[kind, k] = Signal(k + 1 if kind == "neg" else k, name=f"r_{kind}{k}")
            m.d.comb += residues[kind, k].eq(expr)
        flags = {}
        for i, p in enumerate(self.primes):
            flags[p] = Signal(name=f"div_{p}")
            m.d.comb += [flags[p].eq(_divisible_expr(residues[self.plan.route[p]], p)), self.hits[i].eq(flags[p])]
        smallest = Const(0)
        for p in reversed(self.certain):
            smallest = Mux(flags[p], p, smallest)
        m.d.comb += [self.smallest.eq(smallest), self.found.eq(Cat(*(flags[p] for p in self.certain)).any())]
        return m


class CenterCheck(wiring.Component):
    """Сверка ответа: answer * spf == N в двоичном виде и в каждом канале RNS."""

    def __init__(self, width=32, n=16):
        self.width, self.rns = width, RNS(n)
        super().__init__({
            "n": In(width), "answer": In(width), "spf": In(width),
            "binary_ok": Out(1), "channel_ok": Out(len(self.rns.moduli)), "ok": Out(1),
        })

    def elaborate(self, platform):
        m = Module()
        m.d.comb += self.binary_ok.eq(self.answer * self.spf == self.n)
        for i, mod in enumerate(self.rns.moduli):
            ra, rs, rn = (Signal(_residue_width(mod), name=f"{s}_{mod}") for s in ("ra", "rs", "rn"))
            m.d.comb += [
                ra.eq(residue_expr(self.answer, self.width, mod)),
                rs.eq(residue_expr(self.spf, self.width, mod)),
                rn.eq(residue_expr(self.n, self.width, mod)),
            ]
            product = Signal(2 * len(ra), name=f"prod_{mod}")
            m.d.comb += product.eq(ra * rs)
            m.d.comb += self.channel_ok[i].eq(residue_expr(product, len(product), mod) == rn)
        m.d.comb += self.ok.eq(self.binary_ok & self.channel_ok.all())
        return m
