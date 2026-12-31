"""Входы и эталонные ответы для синтезированных 32-битных блоков.

Нужны для сверки нетлистов после синтеза (gatesim): каждый набор возвращает
(входы, ожидаемые выходы, пояснение). Имена портов — как у блоков в blocks.py.

Эталон — модель Ф0. Где схема и модель устроены одинаково (свёртки FOLD/NFOLD
и сито считают суммы кусков), эталон берётся прямо из определения: x mod m и
n mod p в Python. Так общая ошибка алгоритма не может спрятаться.
"""

from triada.lpd import Engine
from triada.ring import Ring
from triada.rns import RNS
from triada.sieve import FoldSieve as SievePlan

__all__ = ["CASES"]

M32 = (1 << 32) - 1
EDGES = [0, 1, 2, 3, M32, M32 - 1, 1 << 31, (1 << 31) - 1, (1 << 31) + 1, 0x55555555, 0xAAAAAAAA,
         65535, 65536, 65537, 131071, 262143, 262144]


def _columns(rows, names):
    return {name: [row[i] for row in rows] for i, name in enumerate(names)}


def _near_multiples(rng, m, count):
    """Кратные m и их соседи: на них свёртка доходит до гашения «−0» и переносов."""
    out = []
    for _ in range(count):
        q = rng.randrange(M32 // m + 1)
        out += [v for v in (q * m - 1, q * m, q * m + 1) if 0 <= v <= M32]
    return out


def ring_adder32(rng):
    ring = Ring(32)
    rows = [(a, b) for a in EDGES for b in EDGES]
    rows += [(x, ring.neg(x)) for x in (rng.getrandbits(32) for _ in range(2_000))]  # сумма даёт «−0»
    rows += [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(100_000)]
    return _columns(rows, ("a", "b")), {"s": [ring.add(a, b) for a, b in rows]}, \
        "100 000 случайных пар, 2 000 пар x + (−x), все пары из 17 краевых значений"


def negator32(rng):
    ring = Ring(32)
    values = list(range(1 << 16)) + [M32 - i for i in range(1 << 16)] + EDGES
    values += [rng.getrandbits(32) for _ in range(100_000)]
    return {"a": values}, {"s": [ring.neg(a) for a in values]}, \
        "все слова < 2^16 и > 2^32 − 2^16, 100 000 случайных"


def rotator32(rng):
    ring = Ring(32)
    rows = [(a, k) for a in EDGES for k in range(32)]
    rows += [(rng.getrandbits(32), rng.randrange(32)) for _ in range(100_000)]
    return _columns(rows, ("a", "k")), {"s": [ring.rot(a, k) for a, k in rows]}, \
        "все сдвиги для 17 краевых слов, 100 000 случайных пар"


def ctz32(rng):
    ring = Ring(32)
    values = EDGES + [1 << i for i in range(32)]
    values += [((rng.getrandbits(32) | 1) << i) & M32 for i in range(32) for _ in range(1_000)]
    values += [rng.getrandbits(32) for _ in range(50_000)]
    return {"a": values}, {"count": [ring.ctz(a) for a in values]}, \
        "ноль, все одиночные биты, по 1 000 слов на каждое число нулей 0..31, 50 000 случайных"


def _fold_values(rng, m):
    values = EDGES + list(range(1 << 12)) + _near_multiples(rng, m, 10_000)
    return values + [rng.getrandbits(32) for _ in range(100_000)]


def fold32_k16(rng):
    values = _fold_values(rng, 65535)
    return {"x": values}, {"r": [x % 65535 for x in values]}, \
        "эталон x mod 65 535; 100 000 случайных, 30 000 около кратных, все x < 2^12"


def nfold32_k16(rng):
    values = _fold_values(rng, 65537)
    return {"x": values}, {"r": [x % 65537 for x in values]}, \
        "эталон x mod 65 537; 100 000 случайных, 30 000 около кратных, все x < 2^12"


def to_rns32(rng):
    model = RNS(16)
    values = EDGES + list(range(1 << 12))
    for m in model.moduli:
        values += _near_multiples(rng, m, 3_000)
    values += [rng.getrandbits(32) for _ in range(100_000)]
    residues = [model.to_rns(x) for x in values]
    expected = {f"r{i}": [r[i] for r in residues] for i in range(len(model.moduli))}
    return {"x": values}, expected, "100 000 случайных, около кратных каждого из 4 модулей, все x < 2^12"


def covered_primes(K=31, limit=1 << 16):
    """Нечётные простые p < limit, делящие 2^k − 1 или 2^k + 1 при k ≤ K, и гарантированные
    (меньше первого непокрытого) — перебором, без плана сита модели."""
    flags = bytearray([1]) * limit
    flags[0:2] = b"\0\0"
    for i in range(2, int(limit ** 0.5) + 1):
        if flags[i]:
            flags[i * i::i] = bytearray(len(range(i * i, limit, i)))
    primes = [p for p in range(3, limit) if flags[p]]
    covered = [p for p in primes if any(pow(2, k, p) in (1, p - 1) for k in range(1, K + 1))]
    first_uncovered = next(p for p in primes if p not in set(covered))
    return covered, [p for p in covered if p < first_uncovered]


def sieve_comparator_values(plan):
    """Для каждого покрытого простого p и каждого t, при котором взвешенная сумма остатка
    (вес бита j — 2^j mod p, как в схеме) может равняться t·p, — одно N с такой суммой.
    Так каждое сравнение «сумма = t·p» в схеме срабатывает хотя бы раз: случайные N
    до части таких сравнений почти не доходят (одно на сотни тысяч)."""
    values = []
    for p in plan.covered:
        kind, k = plan.route[p]
        weights = [pow(2, j, p) for j in range(k)]
        layers = [1]  # layers[j]: достижимые суммы по битам 0..j-1 (битовая маска)
        for w in weights:
            layers.append(layers[-1] | (layers[-1] << w))
        for t in range(sum(weights) // p + 1):
            s = t * p
            if not layers[-1] >> s & 1:
                continue
            r = 0
            for j in reversed(range(k)):
                if not layers[j] >> s & 1:  # без бита j сумма s недостижима — бит нужен
                    r |= 1 << j
                    s -= weights[j]
            if kind == "cyc" and r == (1 << k) - 1:
                continue  # остаток «−0» схема сворачивает в 0
            values.append(r)  # N = r < 2^k ± 1, поэтому остаток N по маршруту равен r
        if kind == "neg":
            values.append(1 << k)  # остаток 2^k: единственное значение со старшим битом
    return values


def fold_sieve32(rng):
    plan = SievePlan(31)
    primes, certain = covered_primes(31)
    if primes != plan.covered or certain != plan.certain:  # схема собрана по плану модели: план сверяется отдельно
        raise ValueError("план сита модели не совпал с перебором: покрытые или гарантированные простые")
    values = list(range(1 << 16)) + [67 * 257, 262143, 255255, M32] + EDGES + sieve_comparator_values(plan)
    for p in primes:  # числа с заведомым делителем p
        values += [p * rng.randrange(1, M32 // p + 1) for _ in range(200)]
    values += [rng.getrandbits(32) for _ in range(30_000)]
    hits, found, smallest = [], [], []
    for n in values:  # делимость прямо через n mod p, без плана свёрток модели
        hits.append(sum(1 << i for i, p in enumerate(primes) if n % p == 0))
        first = next((p for p in certain if n % p == 0), None)
        found.append(int(first is not None))
        smallest.append(first or 0)
    return {"n": values}, {"hits": hits, "found": found, "smallest": smallest}, \
        (f"эталон n mod p; все N < 2^16, ловушки, каждое сравнение «сумма = t·p» схемы, "
         f"по 200 кратных каждого из {len(primes)} простых, 30 000 случайных")


def center_check32(rng):
    engine = Engine(seed=rng.getrandbits(32))  # зерно влияет только на путь поиска делителя, не на ответ
    rows = [(0, 0, 0), (1, 1, 1), (M32, M32, 1), (M32, 1, M32), (M32, 65537, 65535), (2, 1, 2)]
    for _ in range(10_000):
        n = rng.randrange(2, 1 << 32)
        res = engine.largest_proper_divisor(n)
        rows += [(n, res.answer, res.spf),
                 (n, res.answer ^ (1 << rng.randrange(32)), res.spf),
                 (n, res.answer, res.spf ^ (1 << rng.randrange(32)))]
    rows += [(rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)) for _ in range(10_000)]
    binary, channels, ok = [], [], []
    for n, a, p in rows:
        want = engine.center_check(n, a, p)
        binary.append(int(want["binary"]))
        channels.append(sum(int(want[f"mod {m}"]) << i for i, m in enumerate(engine.rns.moduli)))
        ok.append(int(all(want.values())))
    return _columns(rows, ("n", "answer", "spf")), {"binary_ok": binary, "channel_ok": channels, "ok": ok}, \
        "10 000 верных ответов, 20 000 с внесённой ошибкой, 10 000 случайных троек; все флаги"


CASES = {
    "ring_adder32": ring_adder32,
    "negator32": negator32,
    "rotator32": rotator32,
    "ctz32": ctz32,
    "fold32_k16": fold32_k16,
    "nfold32_k16": nfold32_k16,
    "to_rns32": to_rns32,
    "fold_sieve32": fold_sieve32,
    "center_check32": center_check32,
}
