"""Сверка последовательного ядра с моделью Ф0 (isa.Machine) и синтез ядра.

Запуск из app: ..\\.venv\\Scripts\\python -m triada_rtl.core_verify [--long]
--long добавляет программу Килберна на числах исследования (около 45 мин в симуляторе Amaranth).
Отчёт: artifacts/core-report.md. Код выхода 0 — расхождений нет и контроли сработали.
"""

import platform
import random
import sys
import time

import amaranth

from triada.isa import Program
from triada.programs import FIGURE8_DIVISION, KILBURN_RING, figure8_data, kilburn_data
from triada.ring import Ring

from .core import CONDS, OPCODES, ARG_BITS, Core, assemble
from .coresim import Case, image_for, reference, run_core
from .synth import synthesize, yosys_version
from .toolchain import ROOT

SEED = 20261031
REPORT = ROOT / "artifacts" / "core-report.md"
CORE_RTL = ROOT / "artifacts" / "rtl" / "core"
RING = Ring(32)

# Числа исследования (artifacts/phase0-report.md): N -> шаги
KILBURN_STEPS = {262144: 1_966_082, 262143: 2_752_505, 255255: 2_680_181, 262139: 13_078_949}
FIGURE8_STEPS = {262144: 6, 262143: 302, 255255: 302, 262139: 74_761}

KILBURN = Program(KILBURN_RING)
FIGURE8 = Program(FIGURE8_DIVISION)

FOLD_KS = (1, 2, 3, 5, 7, 8, 13, 16, 17, 24, 31, 32)
SPECIALS = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFF, 0x10000, 0x10001)


def num(x) -> str:
    return f"{x:,}".replace(",", " ")


def compare(program, cases, outcomes, canonical_zero=True, cells=()):
    """Сравнивает каждый снимок и итог ядра с моделью. -> (сравнений, список расхождений)."""
    count, bad = 0, []
    for i, (case, out) in enumerate(zip(cases, outcomes)):
        for t, (acc, memory) in sorted(out.snapshots.items()):
            count += 1
            status, _, ref_acc, ref_mem = reference(program, case.data, t, canonical_zero, cells)
            if status == "fault" or (ref_acc, ref_mem) != (acc, memory):
                bad.append(f"случай {i}, такт {t}")
        count += 1
        if out.status == "fault":
            before = reference(program, case.data, out.steps, canonical_zero, cells)
            after = reference(program, case.data, out.steps + 1, canonical_zero, cells)
            ok = before[0] == "hang" and before[2:] == (out.acc, out.memory) and after[0] == "fault"
        else:
            ok = reference(program, case.data, case.limit, canonical_zero, cells) == (
                out.status, out.steps, out.acc, out.memory)
        if not ok:
            bad.append(f"случай {i}, итог ({out.status}, {out.steps} шагов)")
    return count, bad


def _check(program, cases, canonical_zero=True, image=None):
    image = image or image_for(program, cases)
    outcomes = run_core(program, cases, canonical_zero, image=image)
    count, bad = compare(program, cases, outcomes, canonical_zero, image.cells)
    cycles = sum(o.steps for o in outcomes)
    return outcomes, count, bad, cycles


def random_program(rng):
    """Случайная программа со всеми командами и данные к ней. В конце два STP: TST перед концом не выходит за программу."""
    cells = ["A", "B", "C", "D", "ANS"]
    length = rng.randint(3, 24)
    lines = []
    for i in range(length):
        op = rng.choice(["LDA", "STO", "ADD", "ADD", "NEG", "ROT", "TST", "TST", "JMP", "CTZ", "FOLD", "NFOLD", "STP"])
        if op in ("LDA", "STO", "ADD"):
            arg = rng.choice(cells)
        elif op == "ROT":
            arg = rng.randint(-40, 40)
        elif op in ("FOLD", "NFOLD"):
            arg = rng.choice(FOLD_KS)
        elif op == "TST":
            arg = rng.choice(sorted(CONDS))
        elif op == "JMP":
            arg = f"L{rng.randrange(length + 2)}"
        else:
            arg = ""
        lines.append(f"L{i}:\n    {op} {arg}".rstrip())
    lines += [f"L{length}:\n    STP", f"L{length + 1}:\n    STP"]
    data = {c: rng.choice(SPECIALS) if rng.random() < 0.4 else rng.getrandbits(32) for c in cells}
    return Program("\n".join(lines)), data


def all_ops_program():
    """Программа, где есть каждая команда (FOLD 16 и NFOLD 16 — как блоки Ф1), для размера полного ядра."""
    return Program("""\
    LDA A
    ADD B
    NEG
    ROT 5
    CTZ
    FOLD 16
    NFOLD 16
    TST Z
    TST N
    TST L
    STO ANS
    JMP END
END:
    STP
""")


# ---------------------------------------------------------------- проверки

def check_kilburn_all(state):
    cases = [Case(kilburn_data(N), 10**7) for N in range(2, 257)]
    _, count, bad, cycles = _check(KILBURN, cases)
    return len(cases), count, bad, cycles, "все N от 2 до 256: шаги, аккумулятор, все ячейки, ответ"


def check_figure8_all(state):
    cases = [Case(figure8_data(N), 10**7) for N in range(2, 1025)]
    _, count, bad, cycles = _check(FIGURE8, cases)
    return len(cases), count, bad, cycles, "все N от 2 до 1024"


def _research(program, make, table):
    cases = [Case(make(N), 10**8) for N in table]
    outcomes, count, bad, cycles = _check(program, cases)
    rows = []
    for (N, steps), out in zip(table.items(), outcomes):
        answer = RING.decode(out.memory["ANS"])
        if out.steps != steps or out.status != "halted":
            bad.append(f"N = {N}: {out.steps} шагов, в исследовании {steps}")
        rows.append(f"N = {num(N)}: {num(out.steps)} шагов, ответ {num(answer)}")
    return len(cases), count, bad, cycles, "; ".join(rows)


def check_figure8_research(state):
    return _research(FIGURE8, figure8_data, FIGURE8_STEPS)


def check_kilburn_research(state):
    return _research(KILBURN, kilburn_data, KILBURN_STEPS)


def check_lockstep(state):
    count = cycles = 0
    bad = []
    runs = [(KILBURN, kilburn_data, 64), (KILBURN, kilburn_data, 97), (FIGURE8, figure8_data, 97), (FIGURE8, figure8_data, 255)]
    for program, make, N in runs:
        limit = 10**5
        steps = reference(program, make(N), limit)[1]
        case = Case(make(N), limit, tuple(range(steps + 1)))
        _, c, b, cy = _check(program, [case])
        count, cycles = count + c, cycles + cy
        bad += [f"{'Килберн' if program is KILBURN else 'восьмёрка'} N = {N}: {x}" for x in b]
    return len(runs), count, bad, cycles, "Килберн N = 64, 97; восьмёрка N = 97, 255: состояние после каждого такта"


def check_random_programs(state):
    rng = state["rng"]
    count = cycles = 0
    bad, statuses, ops = [], {}, set()
    total = 300
    for i in range(total):
        program, data = random_program(rng)
        ops |= {ins.op for ins in program.code}
        limit = 64
        _, c, b, cy = _check(program, [Case(data, limit, tuple(range(limit + 1)))])
        status = reference(program, data, limit)[0]
        statuses[status] = statuses.get(status, 0) + 1
        count, cycles = count + c, cycles + cy
        bad += [f"программа {i}: {x}" for x in b]
    missing = set(OPCODES) - ops
    if missing:
        bad.append(f"команды не встретились: {sorted(missing)}")
    detail = (f"{total} программ по 3–26 команд, все {len(OPCODES)} команд, k свёрток из {FOLD_KS}, предел 64 такта, "
              f"состояние после каждого такта; итог: " + ", ".join(f"{k} {v}" for k, v in sorted(statuses.items())))
    return total, count, bad, cycles, detail


def check_negative_zero_trap(state):
    """Без гашения «−0» Килберн на N = 64 зависает в модели; ядро без гашения должно зависнуть так же."""
    limit = 20_000
    case = Case(kilburn_data(64), limit, tuple(range(0, limit + 1, 997)))
    outcomes, count, bad, cycles = _check(KILBURN, [case], canonical_zero=False)
    if outcomes[0].status != "hang":
        bad.append(f"ядро без гашения: {outcomes[0].status}, ожидалось зависание")
    with_zero = run_core(KILBURN, [Case(kilburn_data(64), limit)])[0]
    if RING.decode(with_zero.memory["ANS"]) != 32:
        bad.append("ядро с гашением не дало 32")
    return 2, count + 1, bad, cycles + with_zero.steps, (
        f"без гашения: зависание, состояние совпало с моделью на {count} снимках до {num(limit)} такта; с гашением: ответ 32")


def check_fault(state):
    """Выход за конец программы: модель бросает исключение, ядро ставит fault на том же шаге."""
    programs = [
        ("LDA X\nTST Z\nSTP", {"X": 0}),           # пропуск последней команды
        ("LDA X\nTST N\nSTP", {"X": 0x80000000}),
        ("LDA X\nADD X\nSTO X", {"X": 5}),         # нет STP
        ("JMP E\nSTP\nE:\nLDA X\nTST L\nSTP", {"X": 3}),
    ]
    count, bad = 0, []
    for i, (source, data) in enumerate(programs):
        program = Program(source)
        outcomes, c, b, _ = _check(program, [Case(data, 100)])
        count += c
        if outcomes[0].status != "fault":
            b.append(f"статус {outcomes[0].status}")
        bad += [f"программа {i}: {x}" for x in b]
    return len(programs), count, bad, 0, "пропуск последней команды, нет STP, переход к концу"


def controls(state):
    """Сверка должна находить ошибку: ядро без гашения «−0» против модели с гашением и испорченное ПЗУ."""
    found = {}
    rng = random.Random(SEED + 1)
    hits = 0
    for _ in range(60):
        program, data = random_program(rng)
        limit = 64
        case = Case(data, limit, tuple(range(limit + 1)))
        image = image_for(program, [case])
        outcomes = run_core(program, [case], canonical_zero=False, image=image)
        hits += bool(compare(program, [case], outcomes, True, image.cells)[1])
    found["ядро без гашения «−0» против модели с гашением, 60 случайных программ"] = hits
    case = Case(kilburn_data(64), 10**5)
    image = image_for(KILBURN, [case])
    words = list(image.words)
    z, n = CONDS["Z"], CONDS["N"]
    words = [w ^ (z ^ n) if w >> ARG_BITS == OPCODES["TST"] and w & 3 in (z, n) else w for w in words]
    broken = type(image)(tuple(words), image.cells, image.fold_ks, image.nfold_ks)
    outcomes = run_core(KILBURN, [case], image=broken)
    found["ПЗУ Килберна с переставленными условиями TST Z и TST N"] = len(compare(KILBURN, [case], outcomes, True, image.cells)[1])
    return found


def synthesis():
    rows = {}
    cases = {
        "triada_core_kilburn": (KILBURN, kilburn_data(64)),
        "triada_core_figure8": (FIGURE8, figure8_data(64)),
        "triada_core_allops": (all_ops_program(), {"A": 0, "B": 0}),
    }
    for name, (program, data) in cases.items():
        image = assemble(program, set(data))
        rows[name] = synthesize(name, Core(image), out_dir=CORE_RTL)
        rows[name]["image"] = image
    sums = [f"{r['sha256']}  {name}.v" for name, r in rows.items()]
    (CORE_RTL / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8", newline="\n")
    return rows


def run_netlist(net, image, datas, limit):
    """Все прогоны на одном нетлисте сразу, по дорожке на прогон. -> [(status, steps, acc, memory)]."""
    lanes = len(datas)
    net.reset(lanes)
    mems = [image.memory(d) for d in datas]
    for i in range(len(image.cells)):
        net.tick({"load_en": [1] * lanes, "load_addr": [i] * lanes, "load_data": [m[i] for m in mems]})
    net.tick({"start": [1] * lanes})
    t = 0
    while t < limit:
        for _ in range(64):
            net.tick({})
        t += 64
        out = net.peek({})
        if all(h or f for h, f in zip(out["halted"], out["fault"])):
            break
    out = net.peek({})
    memory = [{} for _ in range(lanes)]
    for i, name in enumerate(image.cells):
        values = net.peek({"peek_addr": [i] * lanes})["peek_data"]
        for lane in range(lanes):
            memory[lane][name] = values[lane]
    return [("halted" if out["halted"][v] else "fault" if out["fault"][v] else "hang", out["steps"][v], out["acc"][v], memory[v])
            for v in range(lanes)]


def netlist_datasets(rng):
    allops = [{"A": rng.choice(SPECIALS) if rng.random() < 0.3 else rng.getrandbits(32),
               "B": rng.choice(SPECIALS) if rng.random() < 0.3 else rng.getrandbits(32)} for _ in range(2000)]
    return {
        "triada_core_kilburn": (KILBURN, [kilburn_data(N) for N in range(2, 257)], "Килберн, все N от 2 до 256"),
        "triada_core_figure8": (FIGURE8, [figure8_data(N) for N in range(2, 1025)], "восьмёрка, все N от 2 до 1024"),
        "triada_core_allops": (all_ops_program(), allops, "все команды, 2 000 случайных пар A, B"),
    }


def check_netlists(synth, rng):
    """Нетлисты после синтеза (вентили и iCE40) против модели Ф0: итог каждого прогона."""
    from .seqsim import SeqNetlist
    from .toolchain import BUILD

    rows, control = [], None
    for name, (program, datas, title) in netlist_datasets(rng).items():
        image = synth[name]["image"]
        expected = [reference(program, d, 10**6, True, image.cells) for d in datas]
        for kind, label in (("gates", "вентили"), ("ice40", "iCE40")):
            t = time.perf_counter()
            net = SeqNetlist(BUILD / f"{name}.{kind}.json")
            got = run_netlist(net, image, datas, 10**6)
            bad = [f"прогон {i}" for i, (g, e) in enumerate(zip(got, expected)) if g != e]
            cycles = max(g[1] for g in got)
            rows.append((f"`{name}` — {label}", title, len(datas), len(net.flops), cycles, bad, time.perf_counter() - t))
            if name == "triada_core_kilburn" and kind == "gates":
                acc0 = net.outputs["acc"][0]  # контроль: младший бит аккумулятора всегда 0
                net.flops = [(q, "0" if q == acc0 else d, *rest) for q, d, *rest in net.flops]
                got = run_netlist(net, image, datas, 10**5)
                control = sum(g != e for g, e in zip(got, expected))
    return rows, control


CHECKS = [
    ("Килберн: все N ≤ 256", check_kilburn_all),
    ("Восьмёрка: все N ≤ 1024", check_figure8_all),
    ("Восьмёрка: числа исследования", check_figure8_research),
    ("Такт в такт: Килберн и восьмёрка", check_lockstep),
    ("Случайные программы", check_random_programs),
    ("Ловушка «−0»", check_negative_zero_trap),
    ("Выход за конец программы", check_fault),
]
LONG = [("Килберн: числа исследования", check_kilburn_research)]


def write_report(results, found, synth, total_s, long_mode, nets):
    total_cases = sum(r[1] for r in results)
    total_cmp = sum(r[2] for r in results)
    total_bad = sum(len(r[3]) for r in results)
    total_cycles = sum(r[4] for r in results)
    lines = [
        "# Последовательное ядро «Триады»: сверка с моделью Ф0",
        "",
        f"- Дата: {time.strftime('%Y-%m-%d %H:%M')}, зерно {SEED}, режим {'полный (--long)' if long_mode else 'обычный'}",
        f"- Python {platform.python_version()}, Amaranth {amaranth.__version__}, {yosys_version()}",
        "- Команда: `cd app && ..\\.venv\\Scripts\\python -m triada_rtl.core_verify" + (" --long`" if long_mode else "`"),
        f"- Время: {total_s:.1f} с",
        "",
        "Эталон — `triada.isa.Machine`: итог и состояние после t шагов берутся из той же модели (`max_steps = t`).",
        "Один такт ядра = один шаг модели. Сравниваются статус, число шагов, аккумулятор и все ячейки памяти.",
        "",
        "## Сверка",
        "",
        "| Проверка | Случаев | Сравнений | Тактов ядра | Расхождений | Время, с | Что |",
        "|---|---|---|---|---|---|---|",
    ]
    for title, cases, count, bad, cycles, seconds, detail in results:
        lines.append(f"| {title} | {num(cases)} | {num(count)} | {num(cycles)} | {len(bad)} | {seconds:.1f} | {detail} |")
    lines += [
        "",
        f"Итог: проверок {len(results)}, случаев {num(total_cases)}, сравнений {num(total_cmp)}, тактов {num(total_cycles)}, "
        f"расхождений {total_bad}.",
        "",
    ]
    bad_lines = [f"- {r[0]}: {x}" for r in results for x in r[3][:10]]
    if bad_lines:
        lines += ["### Расхождения (первые 10 на проверку)", "", *bad_lines, ""]
    lines += ["## Контроли (сверка обязана найти ошибку)", "", "| Внесённая ошибка | Найдено расхождений |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in found.items()]
    lines += ["", "## Синтез (Yosys, ABC без шагов на SAT, как в Ф1)", "",
              "| Модуль | Программа | Команд | Ячеек | Вентили | iCE40 LUT4 | iCE40 перенос | Триггеры iCE40 | SHA-256 (начало) |",
              "|---|---|---|---|---|---|---|---|---|"]
    names = {"triada_core_kilburn": "Килберн", "triada_core_figure8": "восьмёрка", "triada_core_allops": "все команды, FOLD 16, NFOLD 16"}
    for name, r in synth.items():
        ffs = sum(v for k, v in r["ice40_other"].items() if k.startswith("SB_DFF"))
        other = {k: v for k, v in r["ice40_other"].items() if not k.startswith("SB_DFF")}
        extra = f" (+ {other})" if other else ""
        lines.append(f"| `{name}` | {names[name]} | {len(r['image'].words)} | {len(r['image'].cells)} | {num(r['generic_cells'])} | "
                     f"{num(r['ice40_lut4'])} | {num(r['ice40_carry'])} | {ffs}{extra} | `{r['sha256'][:16]}` |")
    lines += [
        "",
        "Verilog: `artifacts/rtl/core/*.v`, контрольные суммы `artifacts/rtl/core/SHA256SUMS`.",
        "ОЗУ ячеек читается асинхронно (одна команда за такт), поэтому в iCE40 оно ложится на триггеры, а не на блочную память.",
        "",
        "## Нетлисты после синтеза против модели Ф0",
        "",
        "Свой симулятор `triada_rtl.seqsim`: схема режется по триггерам, вентили и LUT4 считаются побитово-параллельно,",
        "каждый прогон — своя дорожка. Симулятор Amaranth не участвует. Сравниваются статус, шаги, аккумулятор и все ячейки.",
        "",
        "| Нетлист | Прогоны | Прогонов | Триггеров | Тактов (наибольший прогон) | Расхождений | Время, с |",
        "|---|---|---|---|---|---|---|",
    ]
    lines += [f"| {t} | {w} | {num(r)} | {f} | {num(c)} | {len(b)} | {s:.1f} |" for t, w, r, f, c, b, s in nets]
    lines += [
        "",
        "## Что не проверено",
        "",
        "- Нетлисты сверены по итогу прогона, не такт в такт; случайные программы на нетлисте не гонялись (у каждой своё ПЗУ — свой синтез).",
        "- Формальной проверки ядра нет. Блоки АЛУ внутри ядра — те же, что доказаны в Ф1 (кроме свёрток с k ≠ 16: они проверены только здесь, симуляцией).",
        "- Частота и задержка: только после размещения в ПЛИС (Ф2).",
        "- FOLD k и NFOLD k — только 1 ≤ k ≤ 32 (модель допускает любое k ≥ 1).",
    ]
    if not long_mode:
        lines.append("- Килберн на числах исследования (1,97–13,1 млн шагов) — только в режиме `--long`.")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    long_mode = "--long" in sys.argv[1:]
    state = {"rng": random.Random(SEED)}
    t0 = time.perf_counter()
    results = []
    for title, fn in CHECKS + (LONG if long_mode else []):
        t = time.perf_counter()
        cases, count, bad, cycles, detail = fn(state)
        seconds = time.perf_counter() - t
        results.append((title, cases, count, bad, cycles, seconds, detail))
        mark = "OK " if not bad else "ОШИБКА"
        print(f"{mark} {title}: случаев {num(cases)}, сравнений {num(count)}, тактов {num(cycles)}, расхождений {len(bad)}, {seconds:.1f} с", flush=True)
    found = controls(state)
    for k, v in found.items():
        print(f"{'OK ' if v else 'ОШИБКА'} контроль: {k}: найдено {v}", flush=True)
    synth = synthesis()
    for name, r in synth.items():
        print(f"OK  синтез {name}: {r['ice40_lut4']} LUT4, {r['ice40_carry']} перенос, {r['ice40_other']}, {r['seconds']:.0f} с", flush=True)
    nets, net_control = check_netlists(synth, random.Random(SEED + 2))
    for title, what, runs, flops, cycles, bad, seconds in nets:
        print(f"{'OK ' if not bad else 'ОШИБКА'} нетлист {title}: {what}, прогонов {runs}, расхождений {len(bad)}, {seconds:.1f} с", flush=True)
    found["нетлист вентилей Килберна: младший бит аккумулятора всегда 0 (прогонов с расхождением)"] = net_control
    print(f"{'OK ' if net_control else 'ОШИБКА'} контроль нетлиста: найдено {net_control}", flush=True)
    total = time.perf_counter() - t0
    write_report(results, found, synth, total, long_mode, nets)
    net_bad = sum(len(r[5]) for r in nets)
    failed = sum(len(r[3]) for r in results) + net_bad + sum(1 for v in found.values() if not v)
    print(f"\nИтог: расхождений {sum(len(r[3]) for r in results)}, в нетлистах {net_bad}, "
          f"контролей не сработало {sum(1 for v in found.values() if not v)}, {total:.1f} с")
    print(f"Отчёт: {REPORT}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
