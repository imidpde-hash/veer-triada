"""Синтез блоков в Yosys: Verilog, нетлисты и размер схемы (общая логика и LUT4 для iCE40).

Для каждого блока:
1. RTLIL из Amaranth -> proc, flatten, opt -> Verilog в artifacts/rtl. Это выпускаемая схема.
2. Этот же Verilog читается заново и синтезируется дважды: в простые вентили Yosys
   и в LUT4 + перенос для iCE40. Оба нетлиста пишутся в build/*.json: их сверяют
   с моделью Ф0 (gatesim) и формально с Verilog (formal).

ABC: стандартные сценарии Yosys без шагов на основе SAT (&fraig, scorr, dch, mfs2).
С ними умножитель 32×32 центра сверки не синтезировался и за 20 минут, без них — за секунды.
"""

import hashlib
import re
import shutil
import time
from pathlib import Path

from amaranth.back import rtlil

from .toolchain import BUILD, ROOT, run_yosys, run_yosys_args

__all__ = ["VERILOG_DIR", "GATES_ABC", "LUT4_ABC", "synthesize", "yosys_version", "sha256"]

VERILOG_DIR = ROOT / "artifacts" / "rtl"
GATES_ABC = "strash; dc2; dretime; strash; &get -n; &nf; &put"  # вентили: сценарий Yosys без &fraig, scorr, &dch
LUT4_ABC = "strash; dc2; dretime; strash; if; lutpack -S 1"  # LUT4: сценарий Yosys -lut без &fraig, scorr, dch, mfs2
_TOTAL = re.compile(r"^\s*(\d+)\s+cells\s*$")
_CELL = re.compile(r"^\s*(\d+)\s{2,}(\S+)\s*$")


def _parse_stat(text: str) -> dict:
    cells, total = {}, None
    for line in text.splitlines():
        if total is None:
            m = _TOTAL.match(line)
            if m:
                total = int(m.group(1))
            continue
        m = _CELL.match(line)
        if m:
            cells[m.group(2)] = cells.get(m.group(2), 0) + int(m.group(1))
    return {"total": total or 0, "cells": cells}


def sha256(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def yosys_version() -> str:
    return run_yosys_args(["-V"]).strip()


def _write(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")  # Yosys не принимает CRLF


def synthesize(name: str, component, verilog_dir=None, timeout: int = 3600, out_dir=None) -> dict:
    """Пишет Verilog в artifacts/rtl (или в verilog_dir), нетлисты в build и возвращает размер схемы после синтеза."""
    t0 = time.perf_counter()
    target = Path(verilog_dir or out_dir) if (verilog_dir or out_dir) else VERILOG_DIR  # out_dir: имя параметра из ветки local-testing
    _write(BUILD / f"{name}.il", rtlil.convert(component, name=name, emit_src=False))
    _write(BUILD / "gates.abc", GATES_ABC + "\n")
    _write(BUILD / "lut4.abc", LUT4_ABC + "\n")
    run_yosys("; ".join([
        f"read_rtlil /work/{name}.il", f"hierarchy -check -top {name}", "proc", "flatten", "opt", "check -assert",
        f"write_verilog -noattr /work/{name}.v",
        # вентили — из выпущенного Verilog, не из памяти
        "design -reset", f"read_verilog /work/{name}.v",
        f"synth -flatten -top {name} -noabc", "abc -script /work/gates.abc", "opt -fast", "check -assert",
        f"tee -q -o /work/{name}.generic.txt stat", f"write_json /work/{name}.gates.json",
        # iCE40: synth_ice40 как есть, кроме сценария ABC на шаге map_luts
        "design -reset", f"read_verilog /work/{name}.v",
        f"synth_ice40 -top {name} -run begin:map_luts",
        "check -latchonly -assert", "techmap -map +/ice40/latches_map.v",
        "abc -lut 4 -script /work/lut4.abc", "ice40_wrapcarry -unwrap",
        "techmap -map +/ice40/ff_map.v", "clean", "opt_lut -tech ice40",
        f"synth_ice40 -top {name} -run map_cells:",
        f"tee -q -o /work/{name}.ice40.txt stat", f"write_json /work/{name}.ice40.json",
    ]), timeout)
    target.mkdir(parents=True, exist_ok=True)
    artifact = target / f"{name}.v"
    shutil.copyfile(BUILD / f"{name}.v", artifact)
    generic = _parse_stat((BUILD / f"{name}.generic.txt").read_text(encoding="utf-8", errors="replace"))
    ice40 = _parse_stat((BUILD / f"{name}.ice40.txt").read_text(encoding="utf-8", errors="replace"))
    return {
        "generic_cells": generic["total"],
        "ice40_lut4": ice40["cells"].get("SB_LUT4", 0),
        "ice40_carry": ice40["cells"].get("SB_CARRY", 0),
        "ice40_other": {k: v for k, v in ice40["cells"].items() if k not in ("SB_LUT4", "SB_CARRY")},
        "verilog": artifact.relative_to(ROOT).as_posix(),
        "sha256": sha256(artifact),
        "seconds": time.perf_counter() - t0,
    }
