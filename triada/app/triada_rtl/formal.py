"""Формальная проверка в Yosys: встроенный SAT-решатель (minisat), для всех входов сразу.

1. Схема против спецификации. Спецификация каждого блока записана заново,
   формулой по определению (остаток от деления, вычитание модуля, сдвиг), и
   не повторяет устройство схемы (свёртки, кольцевой перенос, ступени поворота).
2. Схема после синтеза против исходной: вентили (synth) и LUT4/перенос iCE40
   (synth_ice40) против Verilog блока. Модели SB_LUT4 и SB_CARRY — дословно из
   cells_sim.v поставки Yosys.

Каждый выход доказывается отдельной задачей SAT, у сита — каждый бит hits.
Список выходов берётся у самого Yosys (write_json), а не разбором текста:
если выход не найден, доказательство не может пройти «пустым».

Исходы: "proved" — доказано для всех входов; "fail" — опровергнуто, в detail
контрпример; "timeout" — не уложилось в отведённое время; "error" — сбой
инструмента или неверная постановка (нет выходов, порты не совпали и т. п.).

Предел времени внешний: процесс Yosys снимается целиком. Ключ -timeout у sat
в сборке YoWASP не срабатывает (проверено: при -timeout 2 решение шло 156 с).
"""

import json
import os
import re
import time
from pathlib import Path

from triada.sieve import FoldSieve as SievePlan

from .toolchain import BUILD, run_yosys_raw

__all__ = ["SPECS", "ICE40_MODELS", "spec_verilog", "sieve_cover", "prove_spec", "prove_text", "prove_netlist"]

_SUCCESS = "SAT proof finished - no model found: SUCCESS!"
_FAIL = "SAT proof finished - model found: FAIL!"

_SIMPLE = {
    "ring_adder32": (
        "s = (a + b) mod M, M = 2^32 − 1: t = a + b; t ≥ 2M → t − 2M, t ≥ M → t − M, иначе t",
        "module spec(input [31:0] a, input [31:0] b, output [31:0] s);\n"
        "  wire [32:0] t = {1'b0, a} + {1'b0, b};\n"
        "  assign s = (t >= 33'd8589934590) ? t - 33'd8589934590\n"
        "           : (t >= 33'd4294967295) ? t - 33'd4294967295 : t;\n"
        "endmodule\n",
    ),
    "negator32": (
        "s = (−a) mod M, M = 2^32 − 1: a = 0 → 0, иначе M − a",
        "module spec(input [31:0] a, output [31:0] s);\n"
        "  assign s = (a == 32'd0) ? 32'd0 : 32'd4294967295 - a;\n"
        "endmodule\n",
    ),
    "rotator32": (
        "s = a · 2^k mod M, M = 2^32 − 1: t = hi + lo, где hi и lo — старшие и младшие 32 бита a · 2^k; "
        "t ≥ M → t − M, иначе t. Биты hi и lo не пересекаются, поэтому hi + lo = hi | lo — отчасти "
        "это сам поворот; связь «поворот = a · 2^k mod M» держится на 2^32 ≡ 1 (mod M) и проверена в Ф0",
        "module spec(input [31:0] a, input [4:0] k, output [31:0] s);\n"
        "  wire [63:0] wide = {32'd0, a} << k;\n"
        "  wire [32:0] t = {1'b0, wide[63:32]} + {1'b0, wide[31:0]};\n"
        "  assign s = (t >= 33'd4294967295) ? t - 33'd4294967295 : t;\n"
        "endmodule\n",
    ),
    "ctz32": (
        "count = popcount((a & −a) − 1): число нулей в конце слова, для нуля 32",
        "module spec(input [31:0] a, output [5:0] count);\n"
        "  wire [31:0] below = (a & (~a + 32'd1)) - 32'd1;\n"
        "  integer i;\n"
        "  reg [5:0] c;\n"
        "  always @* begin\n"
        "    c = 6'd0;\n"
        "    for (i = 0; i < 32; i = i + 1) c = c + below[i];\n"
        "  end\n"
        "  assign count = c;\n"
        "endmodule\n",
    ),
    "fold32_k16": (
        "r = x mod 65535",
        "module spec(input [31:0] x, output [15:0] r);\n"
        "  assign r = x % 32'd65535;\n"
        "endmodule\n",
    ),
    "nfold32_k16": (
        "r = x mod 65537",
        "module spec(input [31:0] x, output [16:0] r);\n"
        "  assign r = x % 32'd65537;\n"
        "endmodule\n",
    ),
    "to_rns32": (
        "r0..r3 = x mod 65535, 65536, 65537, 131071",
        "module spec(input [31:0] x, output [15:0] r0, output [15:0] r1, output [16:0] r2, output [16:0] r3);\n"
        "  assign r0 = x % 32'd65535;\n"
        "  assign r1 = x % 32'd65536;\n"
        "  assign r2 = x % 32'd65537;\n"
        "  assign r3 = x % 32'd131071;\n"
        "endmodule\n",
    ),
}

SPECS = tuple(_SIMPLE) + ("fold_sieve32",)
_SPLIT_BITS = {"fold_sieve32": {"hits"}}  # выходы, которые доказываются по битам


def sieve_cover(K=31, limit=1 << 16):
    """Независимо от модели: нечётные простые p < limit, делящие 2^k − 1 или 2^k + 1
    при некотором k = 1..K (их ловит FOLD или NFOLD), и гарантированные — покрытые
    простые меньше первого непокрытого."""
    flags = bytearray([1]) * limit
    flags[0:2] = b"\x00\x00"
    for i in range(2, int(limit ** 0.5) + 1):
        if flags[i]:
            flags[i * i::i] = bytearray(len(flags[i * i::i]))
    odd = [p for p in range(3, limit, 2) if flags[p]]
    covered = [p for p in odd if any(pow(2, k, p) in (1, p - 1) for k in range(1, K + 1))]
    first_gap = next(p for p in odd if p not in set(covered))
    return covered, [p for p in covered if p < first_gap]


def _sieve_spec(K=31):
    covered, certain = sieve_cover(K)
    plan = SievePlan(K)
    if covered != list(plan.covered) or certain != list(plan.certain):
        raise ValueError("покрытие сита в модели Ф0 не совпало с независимым расчётом")
    width = max(certain).bit_length()
    index = {p: i for i, p in enumerate(covered)}
    lines = [f"module spec(input [31:0] n, output [{len(covered) - 1}:0] hits, output found, output [{width - 1}:0] smallest);"]
    for i, p in enumerate(covered):
        lines.append(f"  assign hits[{i}] = (n % 32'd{p}) == 32'd0;")
    lines.append("  assign found = " + " | ".join(f"hits[{index[p]}]" for p in certain) + ";")
    choice = f"{width}'d0"
    for p in reversed(certain):
        choice = f"(hits[{index[p]}] ? {width}'d{p} : {choice})"
    lines.append(f"  assign smallest = {choice};")
    lines.append("endmodule")
    note = (f"hits[i] = (n mod p_i = 0) для {len(covered)} простых {covered[0]}..{covered[-1]}; "
            f"found и smallest — есть ли и какое наименьшее из {len(certain)} простых "
            f"{certain[0]}..{certain[-1]} делит n, иначе 0. Список простых посчитан заново "
            f"(p | 2^k ∓ 1, k ≤ {K}) и сверен с моделью")
    return note, "\n".join(lines) + "\n"


def spec_verilog(name):
    """(описание формулы, текст Verilog модуля spec)."""
    if name == "fold_sieve32":
        return _sieve_spec()
    return _SIMPLE[name]


def _ports_json(path: Path, module: str) -> dict:
    """Порты модуля из JSON Yosys: {имя: (направление, ширина)}."""
    ports = json.loads(path.read_text(encoding="utf-8"))["modules"][module]["ports"]
    return {p: (d["direction"], len(d["bits"])) for p, d in ports.items()}


def _ports_rtl(stem: str, name: str) -> dict:
    """Порты по самому Yosys: read_verilog и write_json."""
    out = BUILD / f"{stem}.ports.json"
    code, _, err = run_yosys_raw(["-q", "-p", f"read_verilog /work/{stem}.v; write_json /work/{stem}.ports.json"], 300)
    if code != 0:
        raise RuntimeError(f"Yosys не прочитал {stem}.v: {err.strip()[-500:]}")
    return _ports_json(out, name)


def _targets(name, ports):
    split = _SPLIT_BITS.get(name, set())
    pairs = []
    for port, (direction, width) in ports.items():
        if direction != "output":
            continue
        if port in split and width > 1:
            pairs += [(f"gold_{port}[{i}]", f"gate_{port}[{i}]") for i in range(width)]
        else:
            pairs.append((f"gold_{port}", f"gate_{port}"))
    return pairs


def _counterexample(log: str) -> str:
    """Уравнение, которое не доказано, и значения сигналов из таблицы sat."""
    start = log.find(_FAIL)
    eq = re.findall(r"Import proof-constraint: (.+)", log[:start])
    rows = re.findall(r"^\s+\\(\S+)\s+-?\d+\s+([0-9a-fx]+)\s+[01x]+\s*$", log[start:], re.M)
    shown = ", ".join(f"{sig} = 0x{value}" for sig, value in rows)
    return (f"не выполняется {eq[-1].strip()}; " if eq else "") + (f"контрпример: {shown}" if shown else log[start:start + 2000])


def _classify(code: int, log: str, expected: int) -> tuple:
    """(исход, пояснение) по коду выхода и журналу Yosys."""
    if expected <= 0:
        return "error", "нет ни одной задачи для доказательства"
    if _FAIL in log:
        return "fail", _counterexample(log)
    trap = next((line.strip() for line in log.splitlines() if "wasm trap" in line), None)
    if trap:
        return "error", f"сбой WebAssembly в Yosys: {trap}"
    done = log.count(_SUCCESS)
    if code == 0 and done == expected:
        return "proved", ""
    errors = [line.strip() for line in log.splitlines() if line.strip().startswith("ERROR")]
    return "error", errors[-1] if errors else f"код выхода {code}, доказано задач {done} из {expected}"


def _run(script: list, expected: int, timeout_s: int, log_name: str) -> dict:
    log_path = BUILD / log_name
    t0 = time.perf_counter()
    try:
        log_path.unlink(missing_ok=True)
        code, out, err = run_yosys_raw(["-l", f"/work/{log_name}", "-p", "; ".join(script)], timeout=timeout_s)
    except TimeoutError:
        partial = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        return {"status": "timeout", "seconds": time.perf_counter() - t0, "proofs": expected,
                "detail": f"не уложилось в {timeout_s} с; доказано задач до остановки: {partial.count(_SUCCESS)} из {expected}"}
    except OSError as exc:  # например, журнал занят параллельной проверкой с тем же stem
        return dict(_error(f"не удалось запустить проверку: {exc}"), proofs=expected)
    status, detail = _classify(code, out + "\n" + err, expected)
    return {"status": status, "seconds": time.perf_counter() - t0, "proofs": expected, "detail": detail}


def _error(detail: str) -> dict:
    return {"status": "error", "seconds": 0.0, "proofs": 0, "detail": detail}


def _miter(gold: str, gate: str, pairs: list) -> list:
    return ["proc", "opt_clean",
            f"miter -equiv -flatten -make_outputs {gold} {gate} miter",
            "hierarchy -top miter",
            *(f"sat -verify -prove {a} {b} -show-inputs miter" for a, b in pairs)]


def prove_text(name: str, spec_text: str, timeout_s: int = 600, *, stem=None) -> dict:
    """Verilog блока build/{stem}.v (модуль name) против модуля spec из spec_text."""
    stem = stem or name
    (BUILD / f"{stem}.spec.v").write_text(spec_text, encoding="utf-8", newline="\n")
    try:
        pairs = _targets(name, _ports_rtl(stem, name))
    except (RuntimeError, KeyError, ValueError, OSError) as exc:
        return _error(f"не удалось получить порты {stem}.v: {exc}")
    script = [f"read_verilog /work/{stem}.spec.v", f"read_verilog /work/{stem}.v", *_miter("spec", name, pairs)]
    return _run(script, len(pairs), timeout_s, f"{stem}.spec.log")


def prove_spec(name: str, timeout_s: int = 600, *, stem=None) -> dict:
    """Блок против своей спецификации из SPECS."""
    try:
        note, text = spec_verilog(name)
    except ValueError as exc:
        return dict(_error(str(exc)), spec="")
    result = prove_text(name, text, timeout_s, stem=stem)
    result["spec"] = note
    return result


ICE40_MODELS = "ice40_lut_carry.v"


def _ice40_models() -> str:
    """Модели SB_LUT4 и SB_CARRY дословно из cells_sim.v поставки Yosys.

    Только эти две ячейки: techmap по всему cells_sim.v разворачивает и модели
    памяти и тянется минутами. Макрос ICE40_DEFAULT_ASSIGNMENT_0 пустой, как в
    варианте NO_ICE40_DEFAULT_ASSIGNMENTS самого cells_sim.v.
    """
    import yowasp_yosys

    source = Path(yowasp_yosys.__file__).parent / "share" / "ice40" / "cells_sim.v"
    text = source.read_text(encoding="utf-8")
    parts = []
    for cell in ("SB_LUT4", "SB_CARRY"):
        found = re.search(rf"^module {cell}\b.*?^endmodule\b", text, re.M | re.S)
        if not found:
            raise RuntimeError(f"в {source} нет модели {cell}")
        parts.append(found.group(0))
    tmp = BUILD / f"{ICE40_MODELS}.{os.getpid()}.tmp"
    tmp.write_text("`define ICE40_DEFAULT_ASSIGNMENT_0\n\n" + "\n\n".join(parts) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, BUILD / ICE40_MODELS)  # параллельные проверки пишут один и тот же текст
    return ICE40_MODELS


def prove_netlist(name: str, kind: str, timeout_s: int = 600, *, stem=None) -> dict:
    """Нетлист build/{stem}.{kind}.json (kind: gates или ice40) против build/{stem}.v."""
    if kind not in ("gates", "ice40"):
        raise ValueError(f"kind должен быть gates или ice40, а не {kind}")
    stem = stem or name
    try:
        ports = _ports_rtl(stem, name)
        net_ports = _ports_json(BUILD / f"{stem}.{kind}.json", name)
    except (RuntimeError, KeyError, ValueError, OSError) as exc:
        return _error(f"не удалось получить порты: {exc}")
    if net_ports != ports:
        return _error(f"порты нетлиста {stem}.{kind}.json не совпадают с {stem}.v: {net_ports} против {ports}")
    pairs = _targets(name, ports)
    script = [f"read_verilog /work/{stem}.v", f"rename {name} gold",
              f"read_json /work/{stem}.{kind}.json", f"rename {name} gate"]
    if kind == "ice40":
        try:
            script.append(f"techmap -map /work/{_ice40_models()} t:SB_LUT4 t:SB_CARRY")
        except (RuntimeError, OSError) as exc:
            return _error(str(exc))
    script += _miter("gold", "gate", pairs)
    return _run(script, len(pairs), timeout_s, f"{stem}.{kind}.log")
