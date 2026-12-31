"""Полный перебор входов звена схемы в своём побитово-параллельном симуляторе (задача 004).

Для звеньев сита, которые SAT не берёт за часы (свёртки с малым k, делимость на 59, 61, 233, 1321),
проверяются все входы: 2^32 для свёртки, 2^w для делимости (w ≤ 30). Для конечной области это равносильно
доказательству. Схема — Verilog звена (тот же, что в sieve_proof), развёрнутый Yosys в простые вентили без
оптимизации (`techmap`), считается gatesim-подобным циклом без Amaranth.

Скорость: за проход идёт 2^16 входов подряд. Младшие 16 бит входа на проходе одинаковы (готовые колонки),
старшие постоянны (все нули или все единицы). Ожидаемый ответ — тоже колонки: для делимости биты на кратных p,
для свёртки биты чисел (s + i) mod m; обе строятся сдвигом заранее посчитанной длинной маски.

Запуск: python -m triada_rtl.exhaustive [имя ...]   (без имён — 11 недоказанных звеньев)
Отчёт: artifacts/sieve-exhaustive-report.md; код выхода 0 — все звенья совпали, контроли сработали.
"""

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from triada.sieve import FoldSieve as SievePlan

from .blocks import Fold, NFold
from .gatesim import _GATES, _lut4
from .gatesim import Netlist
from .sieve_proof import Div, emit
from .toolchain import BUILD, ROOT, run_yosys

LOG2 = 16
CHUNK = 1 << LOG2
MASK = (1 << CHUNK) - 1
REPORT = ROOT / "artifacts" / "sieve-exhaustive-report.md"
DEFAULT = ["res_neg4", "res_neg5", "res_neg6", "res_cyc7", "res_neg7", "res_neg8", "res_neg9",
           "div_59", "div_61", "div_233", "div_1321"]


def lowered(name, component):
    """Verilog звена -> простые вентили Yosys (techmap без оптимизации логики) -> JSON."""
    emit(name, component)
    run_yosys(f"read_verilog /work/{name}.v; hierarchy -check -top {name}; proc; flatten; techmap; opt_clean; "
              f"check -assert; write_json /work/{name}.tm.json")
    return Netlist(BUILD / f"{name}.tm.json", top=name)


def _low_columns():
    """Колонки младших LOG2 бит для i = 0..CHUNK−1: бит i колонки j = бит j числа i."""
    cols = []
    for j in range(LOG2):
        period = 1 << (j + 1)
        block = ((1 << (1 << j)) - 1) << (1 << j)  # в периоде: сначала 2^j нулей, потом 2^j единиц
        pattern = 0
        for start in range(0, CHUNK, period):
            pattern |= block << start
        cols.append(pattern)
    return cols


def _residue_masks(m, width):
    """L_j: бит t установлен, если бит j числа (t mod m) равен 1, t < CHUNK + m."""
    masks = [0] * width
    for t in range(CHUNK + m):
        v = t % m
        for j in range(width):
            if v >> j & 1:
                masks[j] |= 1 << t
    return masks


def _multiples_mask(p):
    out = 0
    for t in range(0, CHUNK + p, p):
        out |= 1 << t
    return out


def _evaluate(net, columns):
    nets = {"0": 0, "1": MASK, **columns}
    for kind, init, ins, out in net.cells:
        args = [nets[n] for n in ins]
        nets[out] = _lut4(MASK, init, *args) if kind == "SB_LUT4" else _GATES[kind][1](MASK, *args)
    return nets


def check(net, in_port, out_port, width, expected, flip_cell=None):
    """Все 2^width входов. expected(base) -> список колонок выхода. -> (проверено входов, первый контрпример или None)."""
    if flip_cell is not None:  # контроль: после одной внутренней ячейки ставится инверсия
        import copy
        cells = list(net.cells)
        kind, init, ins, out = cells[flip_cell]
        cells[flip_cell:flip_cell + 1] = [(kind, init, ins, f"{out}_pre"), ("$_NOT_", None, [f"{out}_pre"], out)]
        net = copy.copy(net)
        net.cells = cells
    in_bits = net.inputs[in_port]
    out_bits = net.outputs[out_port]
    low = _low_columns()
    checked = 0
    for base in range(0, 1 << width, CHUNK):
        cols = {}
        for j, bit in enumerate(in_bits):
            if j < LOG2:
                cols[bit] = low[j] if j < width else 0
            else:
                cols[bit] = MASK if base >> j & 1 else 0
        nets = _evaluate(net, cols)
        want = expected(base)
        count = min(CHUNK, (1 << width) - base)
        valid = (1 << count) - 1
        for j, bit in enumerate(out_bits):
            got = nets[bit] if not isinstance(bit, str) else (MASK if bit == "1" else 0)
            diff = (got ^ (want[j] if j < len(want) else 0)) & valid
            if diff:
                i = (diff & -diff).bit_length() - 1
                return checked + i, base + i
        checked += count
    return checked, None


def run_job(job):
    name, mode = job
    plan = SievePlan(31)
    t0 = time.perf_counter()
    if name.startswith("res_"):
        kind, k = name[4:7], int(name[7:])
        cyc = kind == "cyc"
        m = (1 << k) - 1 if cyc else (1 << k) + 1
        width_out = k if cyc else k + 1
        net = lowered(f"ex_{name}", Fold(32, k) if cyc else NFold(32, k))
        modulus = m + 1 if mode == "control" else m  # контроль: ожидание по неверному модулю
        masks = _residue_masks(modulus, max(width_out, modulus.bit_length()))
        expected = lambda base: [(L >> (base % modulus)) & MASK for L in masks]
        in_port, out_port, width = "x", "r", 32
    else:
        p = int(name[4:])
        kind, k = plan.route[p]
        width = k if kind == "cyc" else k + 1
        net = lowered(f"ex_{name}", Div(width, p))
        q = p + 2 if mode == "control" else p
        mult = _multiples_mask(q)
        expected = lambda base: [(mult >> (base % q)) & MASK]
        in_port, out_port = "r", "hit"
    flip = len(net.cells) // 2 if mode == "mutant" else None
    checked, bad = check(net, in_port, out_port, width, expected, flip)
    return {"name": name, "mode": mode, "width": width, "cells": len(net.cells), "checked": checked,
            "counterexample": bad, "seconds": round(time.perf_counter() - t0, 1)}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    names = sys.argv[1:] or DEFAULT
    jobs = [(n, "check") for n in names] + [("res_cyc7", "control"), ("div_59", "control"), ("div_59", "mutant")]
    workers = int(os.environ.get("EXH_WORKERS", str(min(len(jobs), 11))))
    t0 = time.perf_counter()
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for r in pool.map(run_job, jobs):
            rows.append(r)
            print(json.dumps(r, ensure_ascii=False), flush=True)
    checks = [r for r in rows if r["mode"] == "check"]
    controls = [r for r in rows if r["mode"] != "check"]
    ok = all(r["counterexample"] is None and r["checked"] == 1 << r["width"] for r in checks)
    control_ok = all(r["counterexample"] is not None for r in controls)
    lines = ["# Полный перебор недоказанных звеньев сита (задача 004)", "",
             f"- Дата: {time.strftime('%Y-%m-%d %H:%M')}, общее время {time.perf_counter() - t0:.0f} с, процессов {workers}",
             "- Метод: Verilog звена → `techmap` Yosys (простые вентили, без оптимизации) → свой побитово-параллельный "
             "симулятор, все входы подряд по 65 536 за проход. Ожидаемый ответ — по определению: r = x mod m, hit = (r mod p = 0).",
             "- Для конечной области полный перебор равносилен доказательству; опора — `techmap` Yosys и свой симулятор "
             "(у Ф1 он проверен контролями), а не SAT.", "",
             "| Звено | Режим | Ширина входа | Вентилей | Проверено входов | Контрпример | Секунды |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| `{r['name']}` | {r['mode']} | {r['width']} | {r['cells']} | {r['checked']:,} | "
                     f"{'нет' if r['counterexample'] is None else r['counterexample']} | {r['seconds']} |".replace(",", " "))
    lines += ["", f"Итог: звеньев совпало {sum(1 for r in checks if r['counterexample'] is None)} из {len(checks)} на всех входах; "
              f"контроли (неверное ожидание, сломанный вентиль) нашли расхождение: {'да' if control_ok else 'НЕТ'}."]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"\nИтог: совпало {sum(1 for r in checks if r['counterexample'] is None)} из {len(checks)}; контроли: {control_ok}")
    return 0 if ok and control_ok else 1


if __name__ == "__main__":
    sys.exit(main())
