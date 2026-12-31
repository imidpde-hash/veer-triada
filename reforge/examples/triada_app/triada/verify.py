"""Прогон проверки Ф0: все проверки и отчёт artifacts/phase0-report.md.

Запуск из папки app:  python -m triada.verify
Код выхода 0 — расхождений нет.
"""

import platform
import random
import sys
import time
from collections import Counter
from datetime import datetime
from math import isqrt
from pathlib import Path

from . import __version__
from .isa import Machine
from .lpd import Engine
from .programs import FIGURE8_DIVISION, KILBURN_RING, figure8_data, kilburn_data
from .ring import Ring, fold, nfold
from .rns import RNS
from .sieve import FoldSieve, primes_upto
from .timing import RING_1948, RING_X1E6, SSEM_1948, TRIADA_X1E6, nuclear_trigger_budget

SEED = 20261029
ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "artifacts" / "phase0-report.md"

# Числа из исследования в чате 2026-10-29: ответ, шаги Килберна на кольце, шаги восьмёрки.
EXPECTED_ISA = {
    262144: (131072, 1_966_082, 6),
    262143: (87381, 2_752_505, 302),
    255255: (85085, 2_680_181, 302),
    262139: (1, 13_078_949, 74_761),
}
EXPECTED_SIEVE = {16: (23, 37), 31: (47, 67)}
PATHS = ("CTZ", "FOLD", "MR", "RHO")


def num(x, digits=None) -> str:
    """Число в русской записи: пробел между тысячами, запятая в дробях."""
    if digits is None:
        return f"{x:,}".replace(",", " ")
    return f"{x:,.{digits}f}".replace(",", " ").replace(".", ",")


def dur(seconds: float) -> str:
    """Длительность с подходящей единицей."""
    for unit, scale in (("мин", 60), ("с", 1), ("мс", 1e-3), ("мкс", 1e-6), ("нс", 1e-9)):
        if seconds >= scale:
            return f"{num(seconds / scale, 2)} {unit}"
    return f"{num(seconds / 1e-12, 2)} пс"


def _ctz_reference(a: int, n: int) -> int:
    t = 0
    while t < n and not (a >> t) & 1:
        t += 1
    return t


def _spf_table(limit: int) -> list:
    spf = list(range(limit + 1))
    for i in range(2, isqrt(limit) + 1):
        if spf[i] == i:
            for j in range(i * i, limit + 1, i):
                if spf[j] == j:
                    spf[j] = i
    return spf


def _lpd_trial(n: int, primes: list) -> int:
    for p in primes:
        if p * p > n:
            return 1
        if n % p == 0:
            return n // p
    return 1


# --- проверки: каждая возвращает cases, bad, note и при желании details


def check_ring_n8(ctx):
    r = Ring(8)
    m = r.mask
    cases = bad = 0
    for a in range(m + 1):
        for b in range(m + 1):
            for got, want in ((r.add(a, b), (a + b) % m), (r.sub(a, b), (a - b) % m)):
                cases += 1
                bad += got == m or r.residue(got) != want
        cases += 1
        bad += r.residue(r.neg(a)) != (-a) % m
        for k in range(8):
            cases += 1
            bad += r.residue(r.rot(a, k)) != a * (1 << k) % m
    lim = r.sign_bit - 1
    for x in range(-lim, lim + 1):
        cases += 1
        bad += r.decode(r.encode(x)) != x
        for y in range(-lim, lim + 1):
            if -lim <= x + y <= lim:
                cases += 1
                bad += r.decode(r.add(r.encode(x), r.encode(y))) != x + y
    return dict(cases=cases, bad=bad, note="все пары слов: +, −, инверсия, поворот; знаковый смысл без переполнения")


def check_ring_n16(ctx):
    r = Ring(16)
    m = r.mask
    cases = bad = 0
    for a in range(m + 1):
        cases += 2
        bad += r.residue(r.neg(a)) != (-a) % m
        bad += r.ctz(a) != _ctz_reference(a, 16)
        for k in range(1, 16):
            cases += 1
            bad += r.residue(r.rot(a, k)) != a * (1 << k) % m
    return dict(cases=cases, bad=bad, note="все слова: инверсия, CTZ, поворот на 1..15")


def check_ring_n32(ctx):
    rng = ctx["rng"]
    r = Ring(32)
    m = r.mask
    lim = r.sign_bit - 1
    cases = bad = 0
    for _ in range(100_000):
        a, b = rng.getrandbits(32), rng.getrandbits(32)
        k = rng.randrange(-32, 33)
        for got, want in (
            (r.add(a, b), (a + b) % m),
            (r.sub(a, b), (a - b) % m),
            (r.neg(a), (-a) % m),
            (r.rot(a, k), a * pow(2, k, m) % m),
        ):
            cases += 1
            bad += got == m or r.residue(got) != want
        x, y = rng.randint(-lim, lim), rng.randint(-lim, lim)
        if -lim <= x + y <= lim:
            cases += 1
            bad += r.decode(r.add(r.encode(x), r.encode(y))) != x + y
    return dict(cases=cases, bad=bad, note="100 000 случайных пар")


def check_fold_exhaustive(ctx):
    cases = bad = 0
    for k in range(1, 17):
        cyc, neg = (1 << k) - 1, (1 << k) + 1
        for x in range(1 << 16):
            cases += 2
            bad += fold(x, k) != x % cyc
            bad += nfold(x, k) != x % neg
    return dict(cases=cases, bad=bad, note="все x < 2^16, k = 1..16")


def check_fold_random(ctx):
    rng = ctx["rng"]
    cases = bad = 0
    for _ in range(100_000):
        x, k = rng.getrandbits(32), rng.randint(1, 31)
        cases += 2
        bad += fold(x, k) != x % ((1 << k) - 1)
        bad += nfold(x, k) != x % ((1 << k) + 1)
    return dict(cases=cases, bad=bad, note="100 000 случайных 32-битных x, k = 1..31")


def check_rns_roundtrip(ctx):
    cases = bad = 0
    for n in (4, 6):
        s = RNS(n)
        for x in range(s.M):
            r = s.to_rns(x)
            cases += 2
            bad += s.from_rns(r) != x
            bad += not s.consistent(r)
    return dict(cases=cases, bad=bad, note="n = 4 и 6: все числа законного диапазона")


def check_rns_ops(ctx):
    rng = ctx["rng"]
    s = RNS(16)
    cases = bad = 0
    for _ in range(100_000):
        a, b = rng.randrange(s.M), rng.randrange(s.M)
        ra, rb = s.to_rns(a), s.to_rns(b)
        for got, want in (
            (s.add(ra, rb), (a + b) % s.M),
            (s.sub(ra, rb), (a - b) % s.M),
            (s.mul(ra, rb), a * b % s.M),
        ):
            cases += 1
            bad += s.from_rns(got) != want
        if a + b < s.M:
            cases += 1
            bad += not s.consistent(s.add(ra, rb))
    overflow = 0
    for _ in range(20_000):
        a = rng.randrange(2, s.M)
        lo, hi = -(-s.M // a), min(s.M, (s.M_all - 1) // a + 1)
        if lo >= hi:
            continue
        b = rng.randrange(lo, hi)
        cases += 1
        overflow += 1
        bad += s.consistent(s.mul(s.to_rns(a), s.to_rns(b)))
    return dict(cases=cases, bad=bad, note=f"n = 16: 100 000 пар; переполнение в [M, M_all) поймано в {num(overflow)} случаях")


def check_rrns(ctx):
    cases = bad = 0
    for n in (4, 5):
        s = RNS(n)
        for x in range(s.M):
            r = list(s.to_rns(x))
            for j, m in enumerate(s.moduli):
                orig = r[j]
                for v in range(m):
                    if v != orig:
                        r[j] = v
                        cases += 1
                        bad += s.consistent(r)
                r[j] = orig
    return dict(cases=cases, bad=bad, note="n = 4 и 5: каждое число, каждый канал, каждое неверное значение")


def check_sieve(ctx):
    cases = bad = 0
    details = []
    for K, (want_count, want_first) in EXPECTED_SIEVE.items():
        f = FoldSieve(K)
        odd_below = [p for p in primes_upto(f.first_uncovered - 1) if p > 2]
        cases += 3
        bad += len(f.covered) != want_count
        bad += f.first_uncovered != want_first
        bad += f.certain != odd_below
        for p, (kind, k) in f.route.items():
            cases += 1
            modulus = (1 << k) + 1 if kind == "neg" else (1 << k) - 1
            bad += modulus % p != 0
        details.append(
            f"K = {K}: покрыто {len(f.covered)} простых, сплошь от 3 до {f.certain[-1]}, "
            f"первое непокрытое {f.first_uncovered}"
        )
    return dict(cases=cases, bad=bad, note="покрытие простых и маршруты свёрток", details=details)


def check_lpd_exhaustive(ctx):
    engine = ctx["engine"]
    limit = 1 << 18
    spf = _spf_table(limit)
    paths = Counter()
    cases = bad = 0
    for n in range(2, limit + 1):
        res = engine.largest_proper_divisor(n)
        cases += 1
        bad += res.answer != n // spf[n] or res.spf != spf[n] or not res.verified
        paths[res.path] += 1
    ctx["paths_exhaustive"] = paths
    return dict(cases=cases, bad=bad, note="все N от 2 до 2^18 против решета; сверка в центре")


def check_lpd_random(ctx):
    engine, rng = ctx["engine"], ctx["rng"]
    primes = primes_upto(1 << 16)
    paths = Counter()
    cases = bad = 0
    for _ in range(20_000):
        n = rng.randrange(2, 1 << 32)
        res = engine.largest_proper_divisor(n)
        cases += 1
        bad += res.answer != _lpd_trial(n, primes) or not res.verified
        paths[res.path] += 1
    ctx["paths_random"] = paths
    return dict(cases=cases, bad=bad, note="20 000 случайных N < 2^32 против перебора делителей")


def check_center_faults(ctx):
    engine, rng = ctx["engine"], ctx["rng"]
    cases = bad = binary_missed = 0
    for _ in range(10_000):
        n = rng.randrange(2, 1 << 32)
        res = engine.largest_proper_divisor(n)
        for flip_answer in (True, False):
            bit = 1 << rng.randrange(32)
            a = res.answer ^ bit if flip_answer else res.answer
            p = res.spf if flip_answer else res.spf ^ bit
            checks = engine.center_check(n, a, p)
            cases += 1
            bad += all(v for k, v in checks.items() if k != "binary")
            binary_missed += checks["binary"]
    note = f"одиночная ошибка в ответе или делителе; двоичная сверка пропустила {binary_missed}"
    return dict(cases=cases, bad=bad + binary_missed, note=note)


def check_traps(ctx):
    engine = ctx["engine"]
    cases = bad = 0
    raw = Machine(Ring(32, canonical_zero=False), max_steps=2_000_000).run(KILBURN_RING, kilburn_data(64))
    ok = Machine().run(KILBURN_RING, kilburn_data(64))
    cases += 2
    bad += raw.status != "hang"
    bad += ok.status != "halted" or ok.answer != 32
    n = 67 * 257
    naive = n // engine.sieve.smallest_hit(n)
    res = engine.largest_proper_divisor(n)
    cases += 2
    bad += naive != 67
    bad += res.answer != 257
    details = [
        f"«−0», программа Килберна, N = 64: без гашения — зависание (стоп после {num(raw.steps)} шагов); "
        f"с гашением — ответ {ok.answer}, шагов: {num(ok.steps)}.",
        f"Сито без правила «меньше {engine.sieve.first_uncovered}», N = 67·257 = {num(n)}: ответ был бы {naive}; "
        f"конвейер даёт {res.answer} (путь {res.path}).",
    ]
    return dict(cases=cases, bad=bad, note="обе ловушки воспроизводятся и обходятся", details=details)


def check_isa_regression(ctx):
    engine = ctx["engine"]
    machine = Machine()
    rows = []
    cases = bad = 0
    for n, (answer, kil_steps, f8_steps) in EXPECTED_ISA.items():
        kil = machine.run(KILBURN_RING, kilburn_data(n))
        f8 = machine.run(FIGURE8_DIVISION, figure8_data(n))
        cases += 6
        bad += kil.status != "halted" or f8.status != "halted"
        bad += kil.answer != answer
        bad += f8.answer != answer
        bad += engine.largest_proper_divisor(n).answer != answer
        bad += kil.steps != kil_steps
        bad += f8.steps != f8_steps
        rows.append((n, kil.answer, kil.steps, f8.steps))
    ctx["isa_rows"] = rows
    return dict(cases=cases, bad=bad, note="ответы и число шагов совпадают с исследованием")


def check_isa_small(ctx):
    engine = ctx["engine"]
    machine = Machine()
    cases = bad = steps = 0
    for n in range(2, 4097):
        want = engine.largest_proper_divisor(n).answer
        f8 = machine.run(FIGURE8_DIVISION, figure8_data(n))
        cases += 1
        bad += f8.status != "halted" or f8.answer != want
        steps += f8.steps
        if n <= 1024:
            kil = machine.run(KILBURN_RING, kilburn_data(n))
            cases += 1
            bad += kil.status != "halted" or kil.answer != want
            steps += kil.steps
    return dict(cases=cases, bad=bad, note=f"восьмёрка для N ≤ 4096, Килберн для N ≤ 1024; {num(steps)} шагов эмулятора")


def check_timing(ctx):
    b = nuclear_trigger_budget()
    expected = (
        (SSEM_1948.instr_s, 1.224e-3),
        (RING_1948.instr_s, 1.088e-3),
        (RING_X1E6.instr_s, 1.088e-9),
        (TRIADA_X1E6.instr_s, 2.72e-10),
        (b["total"], 606.3333333333e-12),
        (RING_1948.time(1_966_082), 2139.097216),
    )
    bad = sum(abs(got - want) > abs(want) * 1e-9 for got, want in expected)
    return dict(cases=len(expected), bad=bad, note="такты SSEM, кольца, ×10^6 и бюджет запуска от ядра")


CHECKS = [
    ("Кольцо, 8 бит: полный перебор", check_ring_n8),
    ("Кольцо, 16 бит: унарные операции, полный перебор", check_ring_n16),
    ("Кольцо, 32 бита: случайные случаи", check_ring_n32),
    ("FOLD и NFOLD: полный перебор x < 2^16", check_fold_exhaustive),
    ("FOLD и NFOLD: случайные 32-битные", check_fold_random),
    ("RNS: восстановление, полный перебор", check_rns_roundtrip),
    ("RNS n = 16: операции и переполнение", check_rns_ops),
    ("Избыточный канал: все одиночные ошибки", check_rrns),
    ("FOLD-сито: покрытие", check_sieve),
    ("Наибольший делитель: все N ≤ 2^18", check_lpd_exhaustive),
    ("Наибольший делитель: случайные 32-битные", check_lpd_random),
    ("Центр сверки: внесённые ошибки", check_center_faults),
    ("Ловушки «−0» и сита", check_traps),
    ("Эмулятор: числа из исследования", check_isa_regression),
    ("Эмулятор: полный перебор малых N", check_isa_small),
    ("Модели тактов", check_timing),
]


def write_report(results, ctx, total_s):
    cases = sum(r["cases"] for r in results)
    bad = sum(r["bad"] for r in results)
    lines = [
        "# Отчёт Ф0 — эталонная модель «Триады»",
        "",
        f"- Дата прогона: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Модель {__version__}, Python {platform.python_version()}, {platform.system()} {platform.release()}",
        f"- Зерно случайности: {SEED}",
        "- Команда: `cd app && python -m triada.verify`",
        f"- Время прогона: {num(total_s, 1)} с",
        "",
        "## Итог",
        "",
        f"Проверок: {len(results)}. Случаев: {num(cases)}. Расхождений: {num(bad)}.",
        "",
        "Ф0 можно закрывать после принятия Имре." if bad == 0 else "Есть расхождения: Ф0 не закрыта.",
        "",
        "## Проверки",
        "",
        "| № | Проверка | Случаев | Расхождений | Время, с | Что проверено |",
        "|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(results, 1):
        lines.append(f"| {i} | {r['title']} | {num(r['cases'])} | {num(r['bad'])} | {num(r['seconds'], 1)} | {r['note']} |")

    ex, rnd = ctx.get("paths_exhaustive", Counter()), ctx.get("paths_random", Counter())
    ex_total, rnd_total = sum(ex.values()) or 1, sum(rnd.values()) or 1
    lines += [
        "",
        "## Пути конвейера «наибольший делитель»",
        "",
        "| Путь | Все N от 2 до 2^18 | 20 000 случайных N < 2^32 |",
        "|---|---|---|",
    ]
    for path in PATHS:
        lines.append(
            f"| {path} | {num(ex[path])} ({num(100 * ex[path] / ex_total, 1)} %) "
            f"| {num(rnd[path])} ({num(100 * rnd[path] / rnd_total, 1)} %) |"
        )

    lines += [
        "",
        "## Эмулятор команд: числа из исследования",
        "",
        "| N | Ответ | Килберн на кольце, шагов | Восьмёрка, шагов | Килберн, такты 1948 | Восьмёрка, такты 1948 | Восьмёрка ×10^6 |",
        "|---|---|---|---|---|---|---|",
    ]
    for n, answer, kil_steps, f8_steps in ctx.get("isa_rows", []):
        lines.append(
            f"| {num(n)} | {num(answer)} | {num(kil_steps)} | {num(f8_steps)} "
            f"| {dur(RING_1948.time(kil_steps))} | {dur(RING_1948.time(f8_steps))} "
            f"| {dur(RING_X1E6.time(f8_steps))} |"
        )

    details = [d for r in results for d in r.get("details", [])]
    lines += ["", "## Покрытие сита и ловушки", ""] + [f"- {d}" for d in details]

    b = {k: v * 1e12 for k, v in nuclear_trigger_budget().items()}
    lines += [
        "",
        "## Модели тактов (расчёт внутри модели, не физика)",
        "",
        f"- Команда: SSEM 1948 — {num(SSEM_1948.instr_s * 1e3, 3)} мс; кольцо 1948 — {num(RING_1948.instr_s * 1e3, 3)} мс; "
        f"кольцо ×10^6 — {num(RING_X1E6.instr_s * 1e9, 3)} нс; конвейер ×10^6 — {num(TRIADA_X1E6.instr_s * 1e12, 0)} пс.",
        f"- «Распад → проверенный ответ» для 2^18 при ×10^6: синхронизация {num(b['sync'], 2)} пс, проход {num(b['execute'], 2)}, "
        f"голосование {num(b['vote'], 2)}, проверка {num(b['verify'], 2)}; итого {num(b['total'], 2)} пс.",
        f"- Расхождение источника: 3,5 млн команд × {num(SSEM_1948.instr_s * 1e3, 3)} мс = "
        f"{num(SSEM_1948.time(3.5e6) / 60, 1)} мин, а в заметке 1-1.md — 52 мин (около 1 100 команд/с). Не проверено.",
        "",
        "## Не проверено в Ф0",
        "",
        "- SMT-доказательство (z3) для 32 бит: пакет не установлен, установка только через install-check.",
        "- Основания Миллера — Рабина 2, 7, 61 для всех N < 4 759 123 141: литература; здесь проверены все N ≤ 2^18 "
        "и 20 000 случайных 32-битных N.",
        "- Физика сценария ×10^6 и задержки ПЛИС, ASIC, SFQ: гипотезы для Ф2 и дальше.",
        "",
    ]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8", newline="\n")  # LF, как в репозитории
    return cases, bad


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ctx = {"rng": random.Random(SEED), "engine": Engine(seed=SEED)}
    results = []
    started = time.perf_counter()
    for title, check in CHECKS:
        t0 = time.perf_counter()
        out = check(ctx)
        out.update(title=title, seconds=time.perf_counter() - t0)
        results.append(out)
        mark = "OK " if out["bad"] == 0 else "ERR"
        print(f"{mark} {title}: случаев {num(out['cases'])}, расхождений {num(out['bad'])}, {num(out['seconds'], 1)} с", flush=True)
    cases, bad = write_report(results, ctx, time.perf_counter() - started)
    print(f"\nИтог: проверок {len(results)}, случаев {num(cases)}, расхождений {num(bad)}")
    print(f"Отчёт: {REPORT}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
