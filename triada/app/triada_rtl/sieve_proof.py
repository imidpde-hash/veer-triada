"""Формальная проверка FOLD-сита по звеньям (задача 004).

Целиком fold_sieve32 против n mod p SAT не доказывается за отведённое время (Ф1).
Здесь сито разбито на звенья, каждое доказывается SAT для всех входов:

1. Свёртка: r = n mod (2^k − 1) для cyc, n mod (2^k + 1) для neg, 35 доказательств.
2. Делимость остатка: hit = (r mod p == 0) для всех k-битных r, по одному на каждое покрытое простое p, 47 доказательств.
3. Выбор: found и smallest по битам hits, 1 доказательство (спецификация — наименьший из гарантированных простых с hit = 1).

Связка звеньев: если p | m и r = n mod m, то r mod p = n mod p, поэтому hit_p = (n mod p == 0).
Звено 3 доказывается по копии выражения из blocks.FoldSieve (blocks.py не меняется, чтобы не сдвинуть SHA-256 Ф1).

Отчёт: artifacts/sieve-proof-report.md. Код выхода 0 — все звенья доказаны.
"""

import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from amaranth.back import rtlil
from amaranth.hdl import Cat, Module
from amaranth.lib import wiring
from amaranth.lib.wiring import In, Out

from triada.sieve import FoldSieve as SievePlan

from .blocks import Fold, NFold, _divisible_expr, _residue_width
from .formal import _error, _miter, _ports_rtl, _run, _targets, prove_text
from .toolchain import BUILD, ROOT, run_yosys

REPORT = ROOT / "artifacts" / os.environ.get("SIEVE_REPORT", "sieve-proof-report.md")


def emit(name, component):
    """Verilog модуля name из Amaranth (как в synth.py: rtlil -> proc -> flatten -> write_verilog)."""
    BUILD.mkdir(exist_ok=True)
    (BUILD / f"{name}.il").write_text(rtlil.convert(component, name=name, emit_src=False), encoding="utf-8", newline="\n")
    run_yosys(f"read_rtlil /work/{name}.il; hierarchy -check -top {name}; proc; flatten; opt; check -assert; "
              f"write_verilog -noattr /work/{name}.v")


class Div(wiring.Component):
    """hit = (r mod p == 0) для k-битного r; та же схема, что в blocks._divisible_expr."""

    def __init__(self, k, p):
        self.k, self.p = k, p
        super().__init__({"r": In(k), "hit": Out(1)})

    def elaborate(self, platform):
        m = Module()
        m.d.comb += self.hit.eq(_divisible_expr(self.r, self.p))
        return m


class Select(wiring.Component):
    """found и smallest по битам hits; копия выражения из blocks.FoldSieve.elaborate."""

    def __init__(self, primes, idx, certain, n_hits):
        self.primes, self.idx, self.certain = primes, idx, certain
        self.width = max(certain).bit_length()
        super().__init__({"hits": In(n_hits), "found": Out(1), "smallest": Out(self.width)})

    def elaborate(self, platform):
        from amaranth.hdl import Const, Mux
        m = Module()
        flags = {p: self.hits[self.idx[p]] for p in self.certain}
        smallest = Const(0, self.width)
        for p in reversed(self.certain):
            smallest = Mux(flags[p], p, smallest)
        m.d.comb += [self.smallest.eq(smallest), self.found.eq(Cat(*(flags[p] for p in self.certain)).any())]
        return m


def prove_gates(name, spec_text, timeout_s, stem=None):
    """Как formal.prove_text, но перед SAT разворачиваем делители в вентили (techmap).

    Причина: для свёртки с k = 29 SAT-проход на RTL-уровне падает в Yosys с «call stack exhausted»
    (журнал: build/neg_* и probe_c29.spec.log). После techmap тот же miter доказывается за секунды.
    formal.py не меняется, поэтому Ф1 остаётся с прежним методом. Контроль — отдельно (check_control).
    """
    stem = stem or name
    (BUILD / f"{stem}.spec.v").write_text(spec_text, encoding="utf-8", newline="\n")
    try:
        pairs = _targets(name, _ports_rtl(stem, name))
    except (RuntimeError, KeyError, ValueError, OSError) as exc:
        return _error(f"не удалось получить порты {stem}.v: {exc}")
    miter = _miter("spec", name, pairs)
    script = [f"read_verilog /work/{stem}.spec.v", f"read_verilog /work/{stem}.v", *miter[:3],
              "techmap", "opt -fast", *miter[3:]]
    result = _run(script, len(pairs), timeout_s, f"{stem}.spec.log")
    result["method"] = "techmap"
    return result


def residue_spec(cyc, k):
    m = (1 << k) - 1 if cyc else (1 << k) + 1
    width = k if cyc else k + 1
    return (f"module spec(input [31:0] x, output [{width - 1}:0] r);\n"
            f"  assign r = x % 32'd{m};\n"
            f"endmodule\n")


def div_spec(k, p):
    return (f"module spec(input [{k - 1}:0] r, output hit);\n"
            f"  assign hit = (r % 32'd{p}) == 32'd0;\n"
            f"endmodule\n")


def residue_wsum_spec(cyc, k):
    """Другая запись той же функции — распределительный закон: x mod m = (Σ x_i · (2^i mod m)) mod m.
    Сумма весов мала (не больше 32·(m − 1)), поэтому остаток берётся от короткого числа. Закон проверен численно
    (35 модулей, 20 000 случайных x на модуль, нарушений 0) и следует из того, что взятие остатка совместимо со сложением."""
    m = (1 << k) - 1 if cyc else (1 << k) + 1
    width = k if cyc else k + 1
    w = [pow(2, i, m) for i in range(32)]
    sw = max(sum(w), m).bit_length()
    terms = " + ".join(f"(x[{i}] ? {sw}'d{w[i]} : {sw}'d0)" for i in range(32) if w[i])
    return (f"module spec(input [31:0] x, output [{width - 1}:0] r);\n"
            f"  wire [{sw - 1}:0] s = {terms};\n"
            f"  assign r = s % {sw}'d{m};\n"
            f"endmodule\n")


def div_inv_spec(width, p):
    """Делимость через умножение на обратный элемент (Granlund, Montgomery 1994): для нечётного p и r < 2^32
    p | r тогда и только тогда, когда r · p^−1 mod 2^32 ≤ ⌊(2^32 − 1) / p⌋. Проверено численно для всех 47 простых
    (все r < 2^18, 300 000 случайных r и 2 000 кратных на простое, нарушений 0)."""
    inv, lim = pow(p, -1, 1 << 32), ((1 << 32) - 1) // p
    return (f"module spec(input [{width - 1}:0] r, output hit);\n"
            f"  wire [31:0] rr = r;\n"
            f"  wire [31:0] t = rr * 32'd{inv};\n"
            f"  assign hit = t <= 32'd{lim};\n"
            f"endmodule\n")


def select_spec(plan_certain, idx, n_hits, width):
    """Спецификация по определению: found — есть ли хоть один гарантированный простой с hit;
    smallest — наименьший такой простой, иначе 0 (цикл по возрастанию, без цепочки мультиплексоров)."""
    mask = sum(1 << idx[p] for p in plan_certain)
    lines = [f"module spec(input [{n_hits - 1}:0] hits, output found, output [{width - 1}:0] smallest);",
             f"  reg [{width - 1}:0] best;",
             "  always @* begin",
             f"    best = {width}'d0;"]
    for p in plan_certain:  # по возрастанию: последний подходящий — наименьший
        lines.append(f"    if (hits[{idx[p]}] && (best == {width}'d0 || best > {width}'d{p})) best = {width}'d{p};")
    lines += ["  end",
              "  assign smallest = best;",
              f"  assign found = (hits & {n_hits}'h{mask:x}) != {n_hits}'d0;",
              "endmodule", ""]
    return "\n".join(lines)


def _components(plan, only=None, variant="spec"):
    """Все задачи: (звено, имя, описание). Описание — простые числа, чтобы передать в другой процесс.
    only — имена звеньев (без суффикса), variant: spec — по определению (x % m), alt — другая запись (вес. сумма,
    обратный элемент), both — обе. Контроли идут всегда и для каждого варианта."""
    base = [("1 свёртка", f"res_{kind}{k}", ("res", kind == "cyc", k)) for kind, k in plan.plan]
    for p in plan.covered:
        kind, k = plan.route[p]
        base.append(("2 делимость", f"div_{p}", ("div", k if kind == "cyc" else k + 1, p)))
    base.append(("3 выбор", "fold_sieve_select", ("sel",)))
    if only:
        base = [j for j in base if j[1] in only]
    jobs = []
    if variant in ("spec", "both"):
        jobs += [("0 контроль", "ctl_cyc13", ("ctl_res",)), ("0 контроль", "ctl_div", ("ctl_div",))] + base
    if variant in ("alt", "both"):
        jobs += [("0 контроль", "ctl_cyc13_a", ("ctl_res_alt",)), ("0 контроль", "ctl_div_a", ("ctl_div_alt",))]
        jobs += [(stage, name + "_a", (what[0] + "_alt",) + what[1:]) for stage, name, what in base if what[0] in ("res", "div")]
    return jobs


def run_job(args):
    """Один доказательный прогон в отдельном процессе. Сначала RTL (быстрее), при сбое Yosys — через techmap."""
    stage, name, what, limit = args
    plan = SievePlan(31)
    covered, certain = plan.covered, plan.certain
    idx = {p: i for i, p in enumerate(covered)}
    t = time.perf_counter()
    if what[0] == "ctl_res":
        emit(name, Fold(32, 13))
        spec = residue_spec(True, 13).replace("32'd8191", "32'd8192")
    elif what[0] == "ctl_div":
        emit(name, Div(5, 7))
        spec = div_spec(5, 7).replace("32'd7)", "32'd11)")
    elif what[0] == "ctl_res_alt":
        emit(name, Fold(32, 13))
        spec = residue_wsum_spec(True, 13).replace("'d8191;", "'d8192;")  # неверный модуль: обязано быть опровергнуто
    elif what[0] == "ctl_div_alt":
        emit(name, Div(5, 7))
        spec = div_inv_spec(5, 11)  # схема проверяет 7, спецификация — 11: обязано быть опровергнуто
    elif what[0] == "res_alt":
        _, cyc, k = what
        emit(name, Fold(32, k) if cyc else NFold(32, k))
        spec = residue_wsum_spec(cyc, k)
    elif what[0] == "div_alt":
        _, width, p = what
        emit(name, Div(width, p))
        spec = div_inv_spec(width, p)
    elif what[0] == "res":
        _, cyc, k = what
        emit(name, Fold(32, k) if cyc else NFold(32, k))
        spec = residue_spec(cyc, k)
    elif what[0] == "div":
        _, width, p = what
        emit(name, Div(width, p))
        spec = div_spec(width, p)
    else:
        emit(name, Select(covered, idx, certain, len(covered)))
        spec = select_spec(certain, idx, len(covered), max(certain).bit_length())
    result = prove_text(name, spec, limit)
    method = "rtl"
    if result["status"] == "error":  # например, «call stack exhausted» при k = 29
        first = result.get("detail", "")
        result = prove_gates(name, spec, limit)
        method = "techmap (RTL: " + first[:60] + ")"
    return stage, name, result["status"], f"{method}; {result.get('detail', '')}".strip("; "), time.perf_counter() - t


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    workers = int(os.environ.get("SIEVE_WORKERS", "10"))
    limit = int(os.environ.get("SIEVE_LIMIT", "3600"))
    plan = SievePlan(31)
    covered, certain = plan.covered, plan.certain
    only = {x for x in os.environ.get("SIEVE_ONLY", "").split(",") if x} or None
    variant = os.environ.get("SIEVE_VARIANT", "spec")
    jobs = [(stage, name, what, limit) for stage, name, what in _components(plan, only, variant)]
    rows = []
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(run_job, jobs):
            rows.append(row)
            print(f"{row[2]:8s} {row[0]} {row[1]}: {row[4]:.1f} с {row[3]}", flush=True)
    total = time.perf_counter() - t0

    controls = [r for r in rows if r[0].startswith("0 ")]
    rows_main = [r for r in rows if not r[0].startswith("0 ")]
    proved = sum(1 for r in rows_main if r[2] == "proved")
    control_ok = bool(controls) and all(r[2] == "fail" for r in controls)
    print(f"\nИтог: доказано {proved} из {len(rows_main)} звеньев; контроли опровергнуты: {control_ok}; {total:.0f} с")
    lines = ["# Формальная проверка FOLD-сита по звеньям (задача 004)", "",
             f"- Дата: {time.strftime('%Y-%m-%d %H:%M')}, процессов {workers}, лимит на звено {limit} с, общее время {total:.0f} с",
             f"- Звенья: свёрток {len(plan.plan)}, простых {len(covered)} (делимость), выбор 1. "
             f"Гарантированных простых {len(certain)}: {certain[0]}..{certain[-1]}.",
             "- Связка: r = n mod m и p | m дают hit_p = (n mod p == 0). Звено 3 — по копии выражения из blocks.FoldSieve.",
             "- Метод: SAT-решатель Yosys, miter схема против спецификации, для всех входов. Сначала на уровне RTL; "
             "если Yosys падает (свёртка с k = 29: «call stack exhausted») — после techmap в вентили.",
             "",
             "| Звено | Объект | Исход | Секунды | Метод и пояснение |", "|---|---|---|---|---|"]
    lines += [f"| {s} | `{w}` | {st} | {sec:.1f} | {d} |" for s, w, st, d, sec in rows]
    lines += ["", f"Итог: доказано {proved} из {len(rows_main)} звеньев; контроли опровергнуты: {'да' if control_ok else 'НЕТ'}."]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Отчёт: {REPORT}")
    return 0 if proved == len(rows_main) and control_ok else 1


if __name__ == "__main__":
    sys.exit(main())
