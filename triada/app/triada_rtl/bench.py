"""Замеры задачи 003: размер и глубина схемы «Триады» против двоичных баз.

Всё считается одной цепочкой Yosys и одним кодом разбора нетлистов:
  * блоки «Триады» — готовые нетлисты Ф1 из build/ (их Verilog не пересобирается);
  * базы (baseline.py) — синтезируются здесь тем же synthesize(), Verilog кладётся в artifacts/bench/rtl.

Для каждой базы проверяется, что она считает ту же функцию, что блок «Триады»:
  * свой симулятор вентилей (gatesim) на тех же векторах и эталонах, что в Ф1 (cases.py), для обоих нетлистов;
  * SAT (Yosys, все входы): Verilog блока против Verilog базы, где это укладывается во время.
Без такого равенства сравнение размера ничего не значило бы.

Глубина — число ячеек на самом длинном пути нетлиста: для iCE40 отдельно ячеек SB_LUT4 и ячеек SB_CARRY
(два разных пути), для вентилей — всех ячеек. Это оценка, не задержка: частота и задержка после
размещения и разводки — Ф2.

Запуск: cd app && ..\\.venv\\Scripts\\python -m triada_rtl.bench [--only ключ,ключ] [--no-sat] [--sat-timeout 300]
Результаты накапливаются в artifacts/bench-area.json, отчёт artifacts/bench-area.md пересобирается из него.
"""

import argparse
import json
import platform
import random
import re
import shutil
import sys
import time
from datetime import datetime

import amaranth

from . import baseline as B
from .cases import CASES
from .formal import prove_text
from .gatesim import Netlist
from .synth import sha256, synthesize, yosys_version
from .toolchain import BUILD, ROOT

BENCH_RTL = ROOT / "artifacts" / "bench" / "rtl"
REPORT = ROOT / "artifacts" / "bench-area.md"
DATA = ROOT / "artifacts" / "bench-area.json"
FINDINGS = ROOT / "work" / "task-003" / "findings.md"
SEED = 20261112
M32 = (1 << 32) - 1

# Размеры блоков «Триады» из отчёта Ф1 (artifacts/phase1-report.md, раздел 2): ячейки synth, LUT4, перенос.
PHASE1 = {
    "ring_adder32": (314, 108, 63), "fold32_k16": (148, 54, 32), "nfold32_k16": (171, 73, 48),
    "to_rns32": (470, 184, 114), "fold_sieve32": (18104, 7239, 2294), "center_check32": (14033, 6247, 616),
}


def _ref_adder_case(rng):
    rows = [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(20_000)] + [(M32, 1), (M32, M32), (0, 0)]
    return {"a": [r[0] for r in rows], "b": [r[1] for r in rows]}, {"s": [(a + b) & M32 for a, b in rows]}, \
        "20 000 случайных пар и края; эталон (a + b) mod 2^32"


# ключ: (название, блок «Триады», [базы]); база: (метка, описание, имя, фабрика, как проверять, SAT)
ITEMS = [
    ("ring_adder32", "Кольцевой сумматор, 32 бита", [
        ("B1", "(a + b) mod (2^32 − 1) вычитанием модуля", "base_ring_adder32_formula", lambda: B.RingAdderFormula(32), "ring_adder32", True),
        ("масштаб", "обычный сумматор mod 2^32 (другая функция)", "base_bin_adder32", lambda: B.BinAdder32(32), "ref_adder", False),
        ("B3", "условная сумма: два сумматора параллельно и выбор по переносу", "base_ring_adder32_condsum", lambda: B.RingAdderCondSum(32), "ring_adder32", True),
    ]),
    ("fold32_k16", "FOLD: x mod 65535, вход 32 бита", [
        ("B1", "x % 65535", "base_fold32_k16_formula", lambda: B.ModFormula(32, 65535), "fold32_k16", True),
        ("B2", "взвешенная сумма битов + сведение", "base_fold32_k16_sum", lambda: B.ModSum(32, 65535), "fold32_k16", True),
        ("B3", "метод Баррета (умножение на ⌊2^32 / m⌋ и поправка)", "base_fold32_k16_barrett", lambda: B.ModBarrett(32, 65535), "fold32_k16", True),
    ]),
    ("nfold32_k16", "NFOLD: x mod 65537, вход 32 бита", [
        ("B1", "x % 65537", "base_nfold32_k16_formula", lambda: B.ModFormula(32, 65537), "nfold32_k16", True),
        ("B2", "взвешенная сумма битов + сведение", "base_nfold32_k16_sum", lambda: B.ModSum(32, 65537), "nfold32_k16", True),
        ("B3", "метод Баррета (умножение на ⌊2^32 / m⌋ и поправка)", "base_nfold32_k16_barrett", lambda: B.ModBarrett(32, 65537), "nfold32_k16", True),
    ]),
    ("to_rns32", "Перевод в 4 канала RNS", [
        ("B1", "x % m по четырём модулям", "base_to_rns32_formula", lambda: B.ToRNSFormula(32, 16), "to_rns32", True),
        ("B2", "взвешенная сумма по каждому каналу", "base_to_rns32_sum", lambda: B.ToRNSSum(32, 16), "to_rns32", True),
        ("B3", "метод Баррета по каждому каналу", "base_to_rns32_barrett", lambda: B.ToRNSBarrett(32, 16), "to_rns32", True),
    ]),
    ("fold_sieve32", "FOLD-сито, 47 простых", [
        ("B1", "n % p == 0 для каждого p", "base_fold_sieve32_formula", lambda: B.SieveFormula(31, 32), "fold_sieve32", False),
        ("B2", "взвешенная сумма всех 32 битов по каждому p", "base_fold_sieve32_sum", lambda: B.SieveSum(31, 32), "fold_sieve32", False),
        ("B3", "обратное по модулю 2^32: (n · p⁻¹) ≤ ⌊(2^32 − 1) / p⌋", "base_fold_sieve32_inverse", lambda: B.SieveInverse(31, 32), "fold_sieve32", False),
    ]),
    ("center_check32", "Центр сверки (с умножителем 32×32)", [
        ("B1", "только двоичная сверка answer · spf == N", "base_center_binary32", lambda: B.CenterBinary(32), "center_check32", False),
        ("B2", "двойная двоичная сверка (две копии, вторая по половинкам)", "base_center_dmr32", lambda: B.CenterDMR(32), "center_check32", False),
        ("B3", "двоичная сверка и один канал mod 65535", "base_center_res65535_32", lambda: B.CenterRes(32, 65535), "center_check32", False),
        ("B4", "двоичная сверка и один малый канал mod 255", "base_center_res255_32", lambda: B.CenterRes(32, 255), "center_check32", False),
    ]),
]


def measure(path, top):
    """Размер и глубина по нетлисту Yosys (JSON): тем же кодом для Триады и баз."""
    nl = Netlist(path, top=top)
    lut, carry, gate = {}, {}, {}
    for kind, _, ins, out in nl.cells:
        lut[out] = max((lut.get(i, 0) for i in ins), default=0) + (kind == "SB_LUT4")
        carry[out] = max((carry.get(i, 0) for i in ins), default=0) + (kind == "SB_CARRY")
        gate[out] = max((gate.get(i, 0) for i in ins), default=0) + 1
    outs = [net for bits in nl.outputs.values() for net in bits]
    deepest = lambda table: max((table.get(n, 0) for n in outs), default=0)
    return {
        "cells": sum(nl.cell_types.values()), "lut4": nl.cell_types.get("SB_LUT4", 0), "carry": nl.cell_types.get("SB_CARRY", 0),
        "depth_lut": deepest(lut), "depth_carry": deepest(carry), "depth_gate": deepest(gate),
    }


def measure_pair(stem):
    gates = measure(BUILD / f"{stem}.gates.json", stem)
    ice = measure(BUILD / f"{stem}.ice40.json", stem)
    return {"cells": gates["cells"], "lut4": ice["lut4"], "carry": ice["carry"], "other": ice["cells"] - ice["lut4"] - ice["carry"],
            "depth_lut": ice["depth_lut"], "depth_carry": ice["depth_carry"], "depth_gate": gates["depth_gate"]}


def gatesim_check(stem, case):
    """Нетлисты вентилей и iCE40 против эталона на тех же векторах, что в Ф1 (общие выходы)."""
    maker = _ref_adder_case if case == "ref_adder" else CASES[case]
    inputs, expected, note = maker(random.Random(f"{SEED}/{case}"))
    result = {"vectors": len(next(iter(inputs.values()))), "note": note}
    for kind in ("gates", "ice40"):
        out = Netlist(BUILD / f"{stem}.{kind}.json", top=stem).run(inputs)
        shared = [k for k in expected if k in out]
        if not shared:
            raise ValueError(f"{stem}: нет общих выходов с эталоном")
        result[kind] = {"outputs": shared, "mismatches": sum(a != b for k in shared for a, b in zip(out[k], expected[k]))}
    return result


def sat_check(triada, stem, timeout):
    """Verilog блока «Триады» против Verilog базы (модуль базы переименован в spec), для всех входов."""
    pair = f"cmp_{stem}"
    shutil.copyfile(BUILD / f"{triada}.v", BUILD / f"{pair}.v")
    text = (BUILD / f"{stem}.v").read_text(encoding="utf-8")
    spec = re.sub(rf"\bmodule {re.escape(stem)}\b", "module spec", text, count=1)
    if spec == text:
        return {"status": "error", "detail": f"в {stem}.v не найден module {stem}", "seconds": 0.0}
    res = prove_text(triada, spec, timeout, stem=pair)
    return {"status": res["status"], "seconds": round(res["seconds"], 1), "detail": res["detail"]}


def load():
    return json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else {"triada": {}, "bases": {}}


def save(data):
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def run_item(data, key, sat, sat_timeout, synth_timeout, stems=None):
    title, bases = next((t, b) for k, t, b in ITEMS if k == key)
    data["triada"][key] = measure_pair(key)
    print(f"[{key}] Триада: {data['triada'][key]}", flush=True)
    for tag, text, stem, make, case, do_sat in bases:
        if stems and stem not in stems:
            continue
        entry = {"item": key, "tag": tag, "text": text}
        t0 = time.perf_counter()
        try:
            synth = synthesize(stem, make(), BENCH_RTL, synth_timeout)
        except (TimeoutError, RuntimeError) as exc:  # Yosys не уложился во время или упал (например, стек ABC в WebAssembly)
            status = "timeout" if isinstance(exc, TimeoutError) else "error"
            entry |= {"synth": status, "detail": str(exc)[-300:].replace("\n", " ")}
            data["bases"][stem] = entry
            save(data)
            print(f"[{key}] {stem}: синтез не удался ({status}): {entry['detail'][:160]}", flush=True)
            continue
        entry |= {"synth": "ok", "synth_seconds": round(synth["seconds"], 1), "verilog": synth["verilog"], "sha256": synth["sha256"]}
        entry["size"] = measure_pair(stem)
        entry["gatesim"] = gatesim_check(stem, case)
        if sat and do_sat:
            entry["sat"] = sat_check(key, stem, sat_timeout)
        elif do_sat:
            entry["sat"] = {"status": "skipped", "detail": "--no-sat"}
        else:
            entry["sat"] = {"status": "not_run", "detail": "SAT для такой пары не запускалась: у блока Ф1 тоже нет формального доказательства (не укладывается во время) или функция другая"}
        data["bases"][stem] = entry
        save(data)
        print(f"[{key}] {stem}: {entry['size']}, gatesim {entry['gatesim']['gates']['mismatches']}/{entry['gatesim']['ice40']['mismatches']}, "
              f"SAT {entry['sat']['status']}, {time.perf_counter() - t0:.0f} с", flush=True)


def _n(value):
    return f"{value:,}".replace(",", " ")


def _ratio(base, triada):
    return "—" if not triada else f"×{base / triada:.2f}".replace(".", ",")


def _equal(entry):
    g = entry["gatesim"]
    sim = f"вентили {g['gates']['mismatches']} / iCE40 {g['ice40']['mismatches']} расх. на {_n(g['vectors'])} векторах"
    sat = entry["sat"]
    names = {"proved": "SAT: доказано", "fail": "SAT: ОПРОВЕРГНУТО", "timeout": "SAT: не уложилось", "error": "SAT: ошибка",
             "skipped": "SAT: пропущено", "not_run": "SAT: не запускалась"}
    return f"{sim}; {names.get(sat['status'], sat['status'])}" + (f" ({sat['seconds']} с)" if sat.get("seconds") else "")


def report(data):
    lines = [
        "# Замеры «Триады» против двоичных баз (задача 003)",
        "",
        f"- Дата: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Amaranth {amaranth.__version__}, Python {platform.python_version()}, {yosys_version()}",
        f"- Зерно векторов: {SEED}",
        "- Команда: `cd app && ..\\.venv\\Scripts\\python -m triada_rtl.bench`",
        "- Цепочка: тот же `synthesize()` и те же сценарии ABC, что в Ф1 (вентили Yosys; LUT4 и перенос iCE40). Нетлисты «Триады» — готовые, из Ф1.",
        "- Размер блоков «Триады», посчитанный здесь, сверен с отчётом Ф1: "
        + ("совпал по всем блокам." if all(
            (t["cells"], t["lut4"], t["carry"]) == PHASE1[k] for k, t in data["triada"].items() if k in PHASE1)
           else "**не совпал** (см. столбцы ниже; причина не выяснена)."),
        "",
        "Базы: **B1** — прямая формула по определению; **B2** — взвешенная сумма битов и сведение, не использует вид модуля 2^k ± 1. "
        "Сильные базы (задача 008): **B3** — то, что написал бы инженер: условная сумма у сумматора, метод Баррета у остатков, "
        "делимость умножением на обратное по модулю 2^32 (Гранлунд — Монтгомери) у сита; у центра сверки B2 — двойная двоичная сверка "
        "(вторая копия по половинкам, чтобы Yosys не слил копии), B3 — двоичная сверка и один канал mod 65535, B4 — двоичная сверка и один малый канал mod 255. "
        "Последовательные делители не рассматривались.",
        "",
        "«Уровней LUT» и «ячеек переноса на пути» — два разных самых длинных пути нетлиста iCE40; «уровней вентилей» — самый длинный путь "
        "нетлиста из простых вентилей. Это оценка глубины, не задержка.",
        "",
    ]
    for key, title, bases in ITEMS:
        if key not in data["triada"]:
            continue
        t = data["triada"][key]
        lines += [f"## {title}", "",
                  "| Схема | Ячеек (synth) | LUT4 | Перенос | Уровней LUT | Ячеек переноса на пути | Уровней вентилей | LUT4 к «Триаде» | Равенство функции |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---|",
                  f"| **Триада** (блок Ф1) | {_n(t['cells'])} | {_n(t['lut4'])} | {_n(t['carry'])} | {t['depth_lut']} | {t['depth_carry']} | {t['depth_gate']} | ×1,00 | эталон |"]
        for tag, text, stem, *_ in bases:
            e = data["bases"].get(stem)
            if e is None:
                continue
            if e["synth"] != "ok":
                why = ("не уложился во время" if e["synth"] == "timeout"
                       else "упал" + (" (переполнение стека WebAssembly в ABC)" if "call stack exhausted" in e["detail"] else "") + ", размера нет")
                lines.append(f"| {tag}: {text} | синтез {why} | | | | | | | |")
                continue
            s = e["size"]
            lines.append(f"| {tag}: {text} | {_n(s['cells'])} | {_n(s['lut4'])} | {_n(s['carry'])} | {s['depth_lut']} | {s['depth_carry']} | "
                         f"{s['depth_gate']} | {_ratio(s['lut4'], t['lut4'])} | {_equal(e)} |")
        lines.append("")
    lines += [
        "## Не измерено",
        "",
        "- Частота и задержка после размещения и разводки, потребление: Ф2 (нужен nextpnr; установка — через install-check по решению Имре).",
        "- Польза проверки по вычетам для обнаружения сбоев железа: в исправной схеме флаг `ok` с каналами и без них совпадает; выигрыш виден только на внесённых неисправностях.",
        "- Последовательные базы (один делитель, много тактов): мало площади, много тактов — другой компромисс, не синтезировались.",
        "- Одна цепочка (Yosys + ABC без шагов на SAT) и одна ПЛИС (iCE40): на другой цепочке или ПЛИС числа и их соотношение могут отличаться.",
        "",
    ]
    if FINDINGS.exists():
        lines += ["## Выводы", "", FINDINGS.read_text(encoding="utf-8").strip(), ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="ключи блоков через запятую; по умолчанию все")
    ap.add_argument("--no-sat", action="store_true")
    ap.add_argument("--sat-timeout", type=int, default=300)
    ap.add_argument("--synth-timeout", type=int, default=1800)
    ap.add_argument("--stems", default="", help="имена баз через запятую (только они); по умолчанию все базы выбранных блоков")
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args(argv)
    keys = [k for k, _, _ in ITEMS]
    chosen = [k for k in args.only.split(",") if k] or keys
    unknown = [k for k in chosen if k not in keys]
    if unknown:
        sys.exit(f"неизвестные ключи: {unknown}; есть: {keys}")
    data = load()
    if not args.report_only:
        for key in chosen:
            run_item(data, key, not args.no_sat, args.sat_timeout, args.synth_timeout, {s for s in args.stems.split(",") if s} or None)
            save(data)
    report(data)
    print(f"отчёт: {REPORT}")


if __name__ == "__main__":
    main()
