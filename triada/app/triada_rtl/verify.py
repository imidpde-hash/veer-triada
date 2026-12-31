"""Прогон проверки Ф1: сверка схемы с моделью Ф0, синтез, сверка синтезированной схемы, отчёт.

Запуск из папки app в окружении проекта:  ..\\.venv\\Scripts\\python -m triada_rtl.verify
Код выхода 0 — окружение совпадает с lock-файлом, расхождений нет, все блоки синтезированы,
формальная проверка не нашла ошибок. Ключ --no-formal пропускает формальную часть (для отладки;
такой прогон не считается проверкой без замечаний).

Пять уровней проверки:
1. Схема (Amaranth) против модели Ф0 в симуляторе Amaranth.
2. Синтез в Yosys: Verilog в artifacts/rtl, нетлисты вентилей и LUT4 iCE40.
3. Нетлисты против модели Ф0 в независимом симуляторе (gatesim), с контролем внесённой ошибкой.
4. Формально (SAT, все входы): схема против спецификации-формулы, нетлисты против схемы.
5. Окружение: версии пакетов .venv против requirements.lock.txt.
"""

import base64
import hashlib
import json
import platform
import random
import re
import shutil
import sys
import time
from datetime import datetime
from importlib import metadata
from pathlib import Path

import amaranth
from amaranth.sim import Simulator

from triada.lpd import Engine
from triada.ring import Ring, fold, nfold
from triada.rns import RNS
from triada.sieve import FoldSieve as SievePlan

from . import __version__
from .blocks import CenterCheck, Ctz, Fold, FoldBank, FoldSieve, Negator, NFold, RingAdder, Rotator, ToRNS
from .cases import CASES, sieve_comparator_values
from .formal import prove_netlist, prove_spec, prove_text
from .gatesim import CHUNK, Netlist
from .synth import GATES_ABC, LUT4_ABC, VERILOG_DIR, synthesize, yosys_version
from .toolchain import BUILD, ROOT

SEED = 20261030
REPORT = ROOT / "artifacts" / "phase1-report.md"
LOCK = ROOT / "app" / "requirements.lock.txt"


def num(x, digits=None) -> str:
    if digits is None:
        return f"{x:,}".replace(",", " ")
    return f"{x:,.{digits}f}".replace(",", " ").replace(".", ",")


def simulate(dut, vectors, step):
    """Прогоняет векторы через схему; step(ctx, v) возвращает (сравнений, расхождений)."""
    total = [0, 0]
    sim = Simulator(dut)

    async def bench(ctx):
        for v in vectors:
            cases, bad = step(ctx, v)
            total[0] += cases
            total[1] += bad

    sim.add_testbench(bench)
    sim.run()
    return total[0], total[1]


# --- 1. сверки в симуляторе Amaranth: каждая возвращает cases, bad, note


def check_ring_adder(ctx):
    rng, cases, bad = ctx["rng"], 0, 0
    for canonical in (True, False):
        model, dut = Ring(8, canonical_zero=canonical), RingAdder(8, canonical_zero=canonical)

        def step(c, v, model=model, dut=dut):
            c.set(dut.a, v[0])
            c.set(dut.b, v[1])
            return 1, c.get(dut.s) != model.add(*v)

        got = simulate(dut, [(a, b) for a in range(256) for b in range(256)], step)
        cases, bad = cases + got[0], bad + got[1]
    model, dut = Ring(32), RingAdder(32)

    def step32(c, v):
        c.set(dut.a, v[0])
        c.set(dut.b, v[1])
        return 1, c.get(dut.s) != model.add(*v)

    vectors = [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(20_000)]
    vectors += [(5, model.neg(5)), (2**32 - 1, 0), (2**32 - 1, 2**32 - 1), (2**31, 2**31)]
    got = simulate(dut, vectors, step32)
    return dict(cases=cases + got[0], bad=bad + got[1],
                note="8 бит: все пары, с гашением «−0» и без; 32 бита: 20 000 случайных пар и края")


def check_negator(ctx):
    cases = bad = 0
    for canonical in (True, False):
        model, dut = Ring(16, canonical_zero=canonical), Negator(16, canonical_zero=canonical)

        def step(c, a, model=model, dut=dut):
            c.set(dut.a, a)
            return 1, c.get(dut.s) != model.neg(a)

        got = simulate(dut, range(1 << 16), step)
        cases, bad = cases + got[0], bad + got[1]
    return dict(cases=cases, bad=bad, note="16 бит: все слова, с гашением «−0» и без")


def check_rotator(ctx):
    rng = ctx["rng"]
    cases = bad = 0
    runs = [(8, canonical, [(a, k) for a in range(256) for k in range(8)]) for canonical in (True, False)]
    runs.append((32, True, [(rng.getrandbits(32), rng.randrange(32)) for _ in range(20_000)]))
    for n, canonical, vectors in runs:
        model, dut = Ring(n, canonical_zero=canonical), Rotator(n, canonical_zero=canonical)

        def step(c, v, model=model, dut=dut):
            c.set(dut.a, v[0])
            c.set(dut.k, v[1])
            return 1, c.get(dut.s) != model.rot(*v)

        got = simulate(dut, vectors, step)
        cases, bad = cases + got[0], bad + got[1]
    return dict(cases=cases, bad=bad, note="8 бит: все слова и сдвиги, с гашением «−0» и без; 32 бита: 20 000 случайных")


def check_ctz(ctx):
    rng = ctx["rng"]
    cases = bad = 0
    for n, vectors in (
        (16, range(1 << 16)),
        (32, [0] + [1 << i for i in range(32)] + [rng.getrandbits(32) for _ in range(20_000)]),
    ):
        model, dut = Ring(n), Ctz(n)

        def step(c, a, model=model, dut=dut):
            c.set(dut.a, a)
            return 1, c.get(dut.count) != model.ctz(a)

        got = simulate(dut, vectors, step)
        cases, bad = cases + got[0], bad + got[1]
    return dict(cases=cases, bad=bad, note="16 бит: все слова; 32 бита: ноль, все одиночные биты, 20 000 случайных")


def _fold_step(dut, ks):
    def step(c, x):
        c.set(dut.x, x)
        bad = 0
        for k in ks:
            bad += c.get(getattr(dut, f"cyc{k}")) != fold(x, k)
            bad += c.get(getattr(dut, f"neg{k}")) != nfold(x, k)
        return 2 * len(ks), bad
    return step


def check_fold_exhaustive(ctx):
    ks = list(range(1, 17))
    dut = FoldBank(16, ks)
    cases, bad = simulate(dut, range(1 << 16), _fold_step(dut, ks))
    return dict(cases=cases, bad=bad, note="все x < 2^16, FOLD и NFOLD для k = 1..16")


def check_fold_random(ctx):
    rng = ctx["rng"]
    ks = list(range(1, 32))
    dut = FoldBank(32, ks)
    vectors = [0, 2**32 - 1] + [rng.getrandbits(32) for _ in range(20_000)]
    cases, bad = simulate(dut, vectors, _fold_step(dut, ks))
    return dict(cases=cases, bad=bad, note="20 000 случайных 32-битных x, k = 1..31")


def check_to_rns(ctx):
    rng = ctx["rng"]
    model, dut = RNS(16), ToRNS(32, 16)

    def step(c, x):
        c.set(dut.x, x)
        got = tuple(c.get(getattr(dut, f"r{i}")) for i in range(len(model.moduli)))
        return 1, got != model.to_rns(x)

    vectors = [0, 1, 262144, 131072, 2**32 - 1] + [rng.getrandbits(32) for _ in range(50_000)]
    cases, bad = simulate(dut, vectors, step)
    return dict(cases=cases, bad=bad, note="50 000 случайных 32-битных и края; все 4 канала сразу")


def check_sieve(ctx):
    rng = ctx["rng"]
    plan, dut = SievePlan(31), FoldSieve(31, 32)

    def step(c, n):
        c.set(dut.n, n)
        hits = c.get(dut.hits)
        got = [p for i, p in enumerate(dut.primes) if hits >> i & 1]
        first = plan.smallest_certain(n)  # без находки схема обязана выдать smallest = 0
        return 3, ((got != plan.divisors(n)) + (bool(c.get(dut.found)) != (first is not None))
                   + (c.get(dut.smallest) != (first or 0)))

    vectors = list(range(1 << 16)) + [67 * 257, 262143, 255255, 2**32 - 1]
    vectors += [rng.getrandbits(32) for _ in range(20_000)]
    vectors += sieve_comparator_values(plan)  # каждое сравнение «сумма = t·p» схемы срабатывает хотя бы раз
    cases, bad = simulate(dut, vectors, step)
    return dict(cases=cases, bad=bad,
                note=f"все N < 2^16, 20 000 случайных 32-битных и каждое сравнение «сумма = t·p»: "
                     f"делимость на {len(dut.primes)} простых, флаг находки и наименьший делитель")


def check_center(ctx):
    rng, engine = ctx["rng"], Engine(seed=SEED)
    dut = CenterCheck(32, 16)

    def step(c, v):
        n, a, p = v
        c.set(dut.n, n)
        c.set(dut.answer, a)
        c.set(dut.spf, p)
        want = engine.center_check(n, a, p)
        channels = c.get(dut.channel_ok)
        got = {"binary": bool(c.get(dut.binary_ok))}
        got.update({f"mod {m}": bool(channels >> i & 1) for i, m in enumerate(engine.rns.moduli)})
        return 1, (got != want) + (bool(c.get(dut.ok)) != all(want.values()))

    vectors = []
    for _ in range(10_000):
        n = rng.randrange(2, 1 << 32)
        res = engine.largest_proper_divisor(n)
        vectors.append((n, res.answer, res.spf))
        vectors.append((n, res.answer ^ (1 << rng.randrange(32)), res.spf))
        vectors.append((n, res.answer, res.spf ^ (1 << rng.randrange(32))))
    cases, bad = simulate(dut, vectors, step)
    return dict(cases=cases, bad=bad,
                note="10 000 верных ответов и 20 000 с внесённой ошибкой; все флаги сверены с моделью")


CHECKS = [
    ("Кольцевой сумматор", check_ring_adder),
    ("Инверсия (минус)", check_negator),
    ("Поворот", check_rotator),
    ("CTZ", check_ctz),
    ("FOLD и NFOLD: полный перебор x < 2^16", check_fold_exhaustive),
    ("FOLD и NFOLD: случайные 32-битные", check_fold_random),
    ("Перевод в вычеты RNS", check_to_rns),
    ("FOLD-сито", check_sieve),
    ("Центр сверки", check_center),
]

BLOCKS = [
    ("ring_adder32", "Кольцевой сумматор, 32 бита", lambda: RingAdder(32)),
    ("negator32", "Инверсия, 32 бита", lambda: Negator(32)),
    ("rotator32", "Поворот, 32 бита", lambda: Rotator(32)),
    ("ctz32", "CTZ, 32 бита", lambda: Ctz(32)),
    ("fold32_k16", "FOLD mod 65535, вход 32 бита", lambda: Fold(32, 16)),
    ("nfold32_k16", "NFOLD mod 65537, вход 32 бита", lambda: NFold(32, 16)),
    ("to_rns32", "Перевод в 4 канала RNS", lambda: ToRNS(32, 16)),
    ("fold_sieve32", "FOLD-сито, 47 простых", lambda: FoldSieve(31, 32)),
    ("center_check32", "Центр сверки (с умножителем 32×32)", lambda: CenterCheck(32, 16)),
]
TITLES = {name: title for name, title, _ in BLOCKS}
NETLISTS = (("gates", "вентили"), ("ice40", "iCE40"))

# --- 4. формальная проверка: какие доказательства запускать для каждого блока.
# Пределы по замерам 2026-10-30: спецификация до 47 с (под нагрузкой), нетлисты до 1,6 с.
FORMAL_LIMITS = {"spec": 180, "gates": 60, "ice40": 60}
FORMAL = {name: ("spec", "gates", "ice40")
          for name in ("ring_adder32", "negator32", "rotator32", "ctz32", "fold32_k16", "nfold32_k16", "to_rns32")}
FORMAL_SKIPPED = {
    "fold_sieve32": "не запускалась: не уложилось ни целиком, ни по битам (600–900 с на часть), ни через формулу "
                    "делимости умножением; покрыто симуляцией схемы и обоих нетлистов, включая каждое сравнение «сумма = t·p»",
    "center_check32": "не запускалась: умножитель 32×32 — заведомо трудная задача для SAT (не уложилось за 600 с); "
                      "покрыто симуляцией схемы и обоих нетлистов",
}
STATUS = {"proved": "доказано", "fail": "ОПРОВЕРГНУТО", "timeout": "не доказано (время)", "error": "ошибка запуска"}


# --- 3. нетлисты против модели Ф0


MUTANTS = 16  # внутренних подмен на нетлист: мера силы набора векторов


def _invert(net, index):
    """Копия нетлиста, где выход ячейки index инвертирован."""
    kind, init, ins, out = net.cells[index]
    mutant = object.__new__(Netlist)
    mutant.__dict__.update(net.__dict__)
    mutant.cells = net.cells[:index] + [(kind, init, ins, "mutant"), ("$_NOT_", None, ["mutant"], out)] + net.cells[index + 1:]
    return mutant


def _output_bits(net):
    return {bit for bits in net.outputs.values() for bit in bits if isinstance(bit, int)}


def _mutant(net):
    """Инверсия ячейки, питающей выход блока: проверяет, что сравнение вообще подключено."""
    outputs = _output_bits(net)
    for i, cell in enumerate(net.cells):
        if cell[3] in outputs:
            return _invert(net, i)
    raise ValueError("ни одна ячейка не питает выход блока")


def _mismatches(got, expected):
    return sum(g != e for port in expected for g, e in zip(got[port], expected[port], strict=True))


def _internal_score(net, inputs, expected, rng):
    """Сколько из MUTANTS случайных внутренних инверсий находит набор векторов.
    Не пойманная подмена — либо слабость набора, либо логически избыточная ячейка."""
    outputs = _output_bits(net)
    internal = [i for i, cell in enumerate(net.cells) if cell[3] not in outputs]
    picks = rng.sample(internal, min(MUTANTS, len(internal)))
    head = {p: v[:CHUNK] for p, v in inputs.items()}
    head_expected = {p: v[:CHUNK] for p, v in expected.items()}
    caught = 0
    for i in picks:
        mutant = _invert(net, i)
        caught += bool(_mismatches(mutant.run(head), head_expected) or _mismatches(mutant.run(inputs), expected))
    return caught, len(picks)


def check_netlist(name):
    inputs, expected, note = CASES[name](random.Random(f"{SEED}/{name}"))
    vectors = len(next(iter(inputs.values())))
    result = {"vectors": vectors, "comparisons": vectors * len(expected), "note": note}
    for kind, _ in NETLISTS:
        net = Netlist(BUILD / f"{name}.{kind}.json", top=name)
        if set(net.outputs) != set(expected) or set(net.inputs) != set(inputs):
            raise ValueError(f"{name}.{kind}: порты {sorted(net.inputs)} -> {sorted(net.outputs)} не совпадают с эталоном")
        result[kind] = _mismatches(net.run(inputs), expected)
        result[f"{kind}_mutant"] = _mismatches(_mutant(net).run(inputs), expected)  # должна найтись
        result[f"{kind}_internal"] = _internal_score(net, inputs, expected, random.Random(f"{SEED}/{name}/{kind}/mutants"))
    return result


# --- 4. контроль формальной проверки: заведомо неверное обязано быть опровергнуто

_DUAL = {"$_AND_": "$_NAND_", "$_NAND_": "$_AND_", "$_OR_": "$_NOR_", "$_NOR_": "$_OR_", "$_XOR_": "$_XNOR_",
         "$_XNOR_": "$_XOR_", "$_MUX_": "$_NMUX_", "$_NMUX_": "$_MUX_", "$_BUF_": "$_NOT_", "$_NOT_": "$_BUF_"}


def formal_controls():
    """Испорченный нетлист сумматора и неверная спецификация FOLD: оба исхода обязаны быть «fail»."""
    name = "ring_adder32"
    data = json.loads((BUILD / f"{name}.gates.json").read_text(encoding="utf-8"))
    module = data["modules"][name]
    outputs = {b for p in module["ports"].values() if p["direction"] == "output" for b in p["bits"] if isinstance(b, int)}
    cell = next(c for c in module["cells"].values() if c["type"] in _DUAL and c["connections"]["Y"][0] in outputs)
    cell["type"] = _DUAL[cell["type"]]  # одна ячейка на выходе заменена своим дополнением
    (BUILD / f"neg_{name}.gates.json").write_text(json.dumps(data), encoding="utf-8", newline="\n")
    shutil.copyfile(BUILD / f"{name}.v", BUILD / f"neg_{name}.v")
    netlist = prove_netlist(name, "gates", FORMAL_LIMITS["gates"], stem=f"neg_{name}")
    shutil.copyfile(BUILD / "fold32_k16.v", BUILD / "neg_fold32_k16.v")
    wrong = ("module spec(input [31:0] x, output [15:0] r);\n"
             "  assign r = x % 32'd65534;\n"  # неверный модуль вместо 65535
             "endmodule\n")
    spec = prove_text("fold32_k16", wrong, FORMAL_LIMITS["spec"], stem="neg_fold32_k16")
    return {"Испорченный нетлист сумматора (одна ячейка на выходе — дополнение)": netlist,
            "Неверная спецификация FOLD (x mod 65534 вместо 65535)": spec}


# --- 5. окружение


def _norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _file_hash(path, mode):
    return base64.urlsafe_b64encode(hashlib.new(mode, Path(path).read_bytes()).digest()).rstrip(b"=").decode()


def check_environment():
    """Версии из lock-файла, SHA-256 установленных файлов по их RECORD, лишние пакеты."""
    pinned = {}
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\;]+)", line.strip())
        if m:
            pinned[_norm(m.group(1))] = m.group(2)
    mismatched, files, bad_files = [], 0, []
    for name, version in sorted(pinned.items()):
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            mismatched.append((name, version, None))
            continue
        if dist.version != version:
            mismatched.append((name, version, dist.version))
        for f in dist.files or ():
            if f.hash is None:  # RECORD не даёт хэша (например, .pyc)
                continue
            files += 1
            try:
                ok = _file_hash(f.locate(), f.hash.mode) == f.hash.value
            except OSError:
                ok = False
            if not ok:
                bad_files.append(f"{name}: {f}")
    installed = {_norm(d.metadata["Name"]) for d in metadata.distributions() if d.metadata["Name"]}
    extra = sorted(installed - set(pinned) - {"pip"})
    return {"pinned": len(pinned), "mismatched": mismatched, "files": files, "bad_files": bad_files, "extra": extra}


# --- отчёт


def _md(text) -> str:
    """Свободный текст в ячейке таблицы Markdown: «|» иначе делит ячейку."""
    return str(text).replace("|", "\\|")


def write_report(state, total_s):
    results, sizes, gates, formal, env = state["results"], state["sizes"], state["gates"], state["formal"], state["env"]
    cases = sum(r["cases"] for r in results)
    bad = sum(r["bad"] for r in results)
    gate_bad = sum(g[k] for g in gates.values() for k, _ in NETLISTS)
    mutants_missed = sum(1 for g in gates.values() for k, _ in NETLISTS if g[f"{k}_mutant"] == 0)
    internal = [g[f"{k}_internal"] for g in gates.values() for k, _ in NETLISTS]
    proofs = [r for per in formal.values() for r in per.values()]
    formal_bad = sum(1 for r in proofs if r["status"] in ("fail", "error"))
    not_proved = sum(1 for r in proofs if r["status"] != "proved")
    controls = state["controls"]
    controls_ok = bool(controls) and all(r["status"] == "fail" for r in controls.values())
    env_ok = env["pinned"] > 0 and not env["mismatched"] and not env["bad_files"]
    clean = (bad == 0 and len(sizes) == len(BLOCKS) and len(gates) == len(BLOCKS) and gate_bad == 0
             and mutants_missed == 0 and formal_bad == 0 and env_ok and (controls_ok or state["formal_skipped"]))
    ok = clean and not_proved == 0 and not state["formal_skipped"]
    if ok:
        verdict = "Ф1 проверена без замечаний."
    elif clean and state["formal_skipped"]:
        verdict = "Расхождений нет; формальная проверка не запускалась (ключ --no-formal)."
    elif clean:
        verdict = f"Расхождений нет; формально не доказано (не уложилось во время): {not_proved}."
    else:
        verdict = "Есть расхождения, ошибки синтеза, формальной проверки или окружения: см. таблицы ниже."
    lines = [
        "# Отчёт Ф1 — схема «Триады» и сверка с моделью Ф0",
        "",
        f"- Дата прогона: {datetime.now():%Y-%m-%d %H:%M}",
        f"- triada_rtl {__version__}, Amaranth {state['versions']['amaranth']}, Python {platform.python_version()}, {platform.system()} {platform.release()}",
        f"- {state['versions']['yosys']}",
        f"- Окружение: пакетов в requirements.lock.txt — {env['pinned']}, расходятся с установленными — {len(env['mismatched'])}"
        + "".join(f"; {n}: нужно {v}, стоит {h}" for n, v, h in env["mismatched"])
        + f"; файлов пакетов сверено по SHA-256 из RECORD — {num(env['files'])}, не совпало — {len(env['bad_files'])}"
        + "".join(f" ({f})" for f in env["bad_files"][:5])
        + f"; других пакетов в .venv, кроме pip, — {', '.join(env['extra']) or 'нет'}",
        f"- Зерно случайности: {SEED}",
        "- Команда: `cd app && ..\\.venv\\Scripts\\python -m triada_rtl.verify`",
        f"- Время прогона: {num(total_s, 1)} с",
        "",
        "## Итог",
        "",
        f"1. Схема против модели Ф0 (симулятор Amaranth): сверок {len(results)}, сравнений {num(cases)}, расхождений {num(bad)}.",
        f"2. Синтез: блоков {len(sizes)} из {len(BLOCKS)}.",
        f"3. Схема после синтеза против модели Ф0 (свой симулятор вентилей): нетлистов {2 * len(gates)}, расхождений {num(gate_bad)}; "
        f"инверсия ячейки на выходе обнаружена в {2 * len(gates) - mutants_missed} из {2 * len(gates)}; "
        f"случайных внутренних инверсий поймано {sum(c for c, _ in internal)} из {sum(t for _, t in internal)}.",
        "4. Формальная проверка (SAT, все входы): не запускалась (ключ --no-formal)." if state["formal_skipped"] else
        f"4. Формальная проверка (SAT, все входы): доказательств {len(proofs)}, доказано {sum(r['status'] == 'proved' for r in proofs)}, "
        f"опровергнуто {sum(r['status'] == 'fail' for r in proofs)}, не уложилось во время {sum(r['status'] == 'timeout' for r in proofs)}, "
        f"ошибок запуска {sum(r['status'] == 'error' for r in proofs)}; контроль (заведомо неверное опровергнуто): "
        f"{sum(r['status'] == 'fail' for r in controls.values())} из {len(controls)}.",
        "",
        verdict,
        "",
        "## 1. Схема против модели Ф0 (симулятор Amaranth)",
        "",
        "| № | Блок | Сравнений | Расхождений | Время, с | Что проверено |",
        "|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(results, 1):
        lines.append(f"| {i} | {r['title']} | {num(r['cases'])} | {num(r['bad'])} | {num(r['seconds'], 1)} | {_md(r['note'])} |")
    lines += [
        "",
        "## 2. Размер схемы после синтеза (Yosys)",
        "",
        "| Блок | Логических ячеек (synth) | iCE40: LUT4 | iCE40: перенос | Время, с | Verilog | SHA-256 (начало) |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, title, _ in BLOCKS:
        s = sizes.get(name)
        if s:
            lines.append(f"| {title} | {num(s['generic_cells'])} | {num(s['ice40_lut4'])} | {num(s['ice40_carry'])} | "
                         f"{num(s['seconds'], 1)} | `{s['verilog']}` | `{s['sha256'][:16]}` |")
        else:
            lines.append(f"| {title} | ошибка синтеза | | | | | |")
    lines += [
        "",
        "Логические ячейки — простые элементы Yosys после `synth` (И, ИЛИ, исключающее ИЛИ, мультиплексор и т. п.).",
        "LUT4 и ячейки переноса — ресурсы ПЛИС Lattice iCE40 после `synth_ice40`. Все блоки комбинационные, триггеров нет.",
        "Оба синтеза читают выпущенный файл Verilog, а не схему в памяти. Полные SHA-256 — в `artifacts/rtl/SHA256SUMS`.",
        f"ABC: стандартные сценарии Yosys без шагов на основе SAT — вентили `{GATES_ABC}`, LUT4 `{LUT4_ABC}`.",
        "С полными сценариями (`&fraig`, `scorr`, `dch`, `mfs2`) умножитель центра сверки не синтезировался и за 20 минут.",
        "",
        "## 3. Схема после синтеза против модели Ф0 (свой симулятор вентилей `gatesim`)",
        "",
        "Нетлисты Yosys (JSON) считаются побитово-параллельно в Python, без симулятора Amaranth.",
        "Контроль подключения: в копии нетлиста инвертируется ячейка на выходе — проверка обязана найти расхождения.",
        f"Сила набора векторов: {MUTANTS} случайных внутренних ячеек инвертируются по одной; не пойманная подмена — "
        "либо слабость набора, либо логически избыточная ячейка.",
        "",
        "| Блок | Векторов | Сравнений | Расхождений: вентили / iCE40 | Инверсия на выходе | Внутренние инверсии поймано | Что проверено |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, title, _ in BLOCKS:
        g = gates.get(name)
        if g:
            control = " / ".join("найдена" if g[f"{k}_mutant"] else "НЕ НАЙДЕНА" for k, _ in NETLISTS)
            score = " / ".join("{} из {}".format(*g[f"{k}_internal"]) for k, _ in NETLISTS)
            lines.append(f"| {title} | {num(g['vectors'])} | {num(g['comparisons'])} | {num(g['gates'])} / {num(g['ice40'])} | "
                         f"{control} | {score} | {_md(g['note'])} |")
        else:
            lines.append(f"| {title} | не проверено | | | | | |")
    lines += [
        "",
        "## 4. Формальная проверка (SAT-решатель Yosys, все входы)",
        "",
        "Схема = спецификация: Verilog блока против формулы, записанной заново (не повторяет устройство схемы).",
        "Нетлист = схема: результат синтеза против выпущенного Verilog. Модели ячеек iCE40 — из поставки Yosys.",
        "",
        "| Блок | Спецификация | Схема = спецификация | Вентили = схема | iCE40 = схема |",
        "|---|---|---|---|---|",
    ]
    for name, title, _ in BLOCKS:
        per = formal.get(name)
        if per is None:
            reason = "не запускалась (ключ --no-formal)" if state["formal_skipped"] else FORMAL_SKIPPED.get(name, "не запускалась")
            lines.append(f"| {title} | — | {_md(reason)} | | |")
            continue
        cells = []
        for key in ("spec", "gates", "ice40"):
            r = per.get(key)
            cells.append(f"{STATUS[r['status']]}, {num(r['seconds'], 1)} с" if r else "—")
        spec = per.get("spec", {}).get("spec", "—")
        lines.append(f"| {title} | {_md(spec)} | {' | '.join(cells)} |")
    failures = [(name, key, r) for name, per in formal.items() for key, r in per.items() if r["status"] != "proved"]
    if failures:
        lines += ["", "Подробности недоказанного:", ""]
        for name, key, r in failures:
            detail = " ".join(r["detail"].split())[:400]
            lines.append(f"- {TITLES[name]}, {key}: {STATUS[r['status']]} — {detail}")
    if controls:
        lines += ["", "Контроль формальной проверки: заведомо неверное обязано быть опровергнуто.", "",
                  "| Что подано | Исход | Время, с | Контрпример (начало) |", "|---|---|---|---|"]
        for what, r in controls.items():
            mark = "опровергнуто — верно" if r["status"] == "fail" else f"{STATUS[r['status']]} — КОНТРОЛЬ НЕ ПРОЙДЕН"
            example = _md(" ".join(r["detail"].split())[:160])
            lines.append(f"| {_md(what)} | {mark} | {num(r['seconds'], 1)} | {example} |")
    lines += [
        "",
        "## Не проверено в Ф1",
        "",
        "- Частота и задержка схемы: нужен размещённый и разведённый проект для конкретной ПЛИС (Ф2).",
        "- Физическое устройство: плата и ПЛИС не изготавливались и не программировались; Ф1 — только описание схемы и его проверка.",
        "- Последовательное ядро, исполняющее систему команд, и Миллер — Рабин / Поллард — Брент в железе: следующий шаг.",
        "",
    ]
    REPORT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return ok


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    started = time.perf_counter()
    env = check_environment()
    print(f"ENV пакетов в lock-файле {env['pinned']}, расходятся {len(env['mismatched'])}; файлов по RECORD {env['files']}, "
          f"не совпало {len(env['bad_files'])}; других пакетов: {', '.join(env['extra']) or 'нет'}", flush=True)
    ctx = {"rng": random.Random(SEED)}
    results = []
    for title, check in CHECKS:
        t0 = time.perf_counter()
        out = check(ctx)
        out.update(title=title, seconds=time.perf_counter() - t0)
        results.append(out)
        mark = "OK " if out["bad"] == 0 else "ERR"
        print(f"{mark} {title}: сравнений {num(out['cases'])}, расхождений {num(out['bad'])}, {num(out['seconds'], 1)} с", flush=True)
    sizes = {}
    for name, title, build in BLOCKS:
        try:
            s = sizes[name] = synthesize(name, build())
            print(f"SYN {title}: {num(s['generic_cells'])} ячеек, iCE40 {num(s['ice40_lut4'])} LUT4 + {num(s['ice40_carry'])} перенос, "
                  f"{num(s['seconds'], 1)} с", flush=True)
        except Exception as exc:  # отчёт должен показать, какой блок не синтезировался
            print(f"ERR синтез {title}: {exc}", flush=True)
    sums = [f"{sizes[name]['sha256']}  {name}.v" for name, _, _ in BLOCKS if name in sizes]
    (VERILOG_DIR / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8", newline="\n")
    gates = {}
    for name, title, _ in BLOCKS:
        if name not in sizes:
            continue
        t0 = time.perf_counter()
        try:
            g = gates[name] = check_netlist(name)
        except Exception as exc:
            print(f"ERR нетлисты {title}: {exc}", flush=True)
            continue
        mark = "OK " if g["gates"] == g["ice40"] == 0 and g["gates_mutant"] and g["ice40_mutant"] else "ERR"
        print(f"{mark} нетлисты {title}: векторов {num(g['vectors'])}, расхождений {g['gates']} / {g['ice40']}, "
              f"контроль {g['gates_mutant']} / {g['ice40_mutant']}, внутренние {g['gates_internal'][0]}/{g['gates_internal'][1]} / "
              f"{g['ice40_internal'][0]}/{g['ice40_internal'][1]}, {num(time.perf_counter() - t0, 1)} с", flush=True)
    formal, skip_formal = {}, "--no-formal" in sys.argv[1:]
    for name, title, _ in BLOCKS:
        if skip_formal or name not in FORMAL or name not in sizes:
            continue
        per = formal[name] = {}
        for key in FORMAL[name]:
            r = per[key] = prove_spec(name, FORMAL_LIMITS[key]) if key == "spec" else prove_netlist(name, key, FORMAL_LIMITS[key])
            mark = "OK " if r["status"] == "proved" else ("ERR" if r["status"] in ("fail", "error") else "-- ")
            print(f"{mark} формально {title}, {key}: {STATUS[r['status']]}, {num(r['seconds'], 1)} с", flush=True)
    controls = {}
    if not skip_formal and "ring_adder32" in sizes and "fold32_k16" in sizes:
        controls = formal_controls()
        for what, r in controls.items():
            print(f"{'OK ' if r['status'] == 'fail' else 'ERR'} контроль: {what}: {STATUS[r['status']]}, {num(r['seconds'], 1)} с", flush=True)
    state = {"results": results, "sizes": sizes, "gates": gates, "formal": formal, "env": env, "formal_skipped": skip_formal,
             "controls": controls, "versions": {"amaranth": amaranth.__version__, "yosys": yosys_version()}}
    ok = write_report(state, time.perf_counter() - started)
    print(f"\nИтог: {'без замечаний' if ok else 'есть замечания'}. Отчёт: {REPORT}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
