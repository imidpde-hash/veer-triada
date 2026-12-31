"""Нетлист центра сверки (вентили или iCE40) против выпущенного артефакта center_check32.v — для всех входов.

SAT напрямую не берёт умножитель 32×32 (Ф1). Здесь miter (артефакт против нетлиста) разворачивается в вентили
и проходит SAT-sweeping ABC (`&fraig`): эквивалентные внутренние узлы находятся и склеиваются по доказательству
SAT. Нетлист получен из того же Verilog синтезом (ABC без шагов на SAT), его структура близка к исходной —
на этом и держится метод. После склейки выход «расхождение» доказывается равным 0 командой `sat -prove`.

Запуск из app: python -m triada_rtl.netlist_cec [gates|ice40] [предел, с]. Отчёт: artifacts/center-netlist-cec-report.md.
"""

import shutil
import sys
import time
from pathlib import Path

from .formal import _ice40_models, _run
from .toolchain import BUILD, ROOT

F1_BUILD = Path(__file__).resolve().parents[1] / "build"
REPORT = ROOT / "artifacts" / "center-netlist-cec-report.md"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    kind = sys.argv[1] if len(sys.argv) > 1 else "gates"
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 1800
    BUILD.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "artifacts" / "rtl" / "center_check32.v", BUILD / "cec_gold.v")
    shutil.copyfile(F1_BUILD / f"center_check32.{kind}.json", BUILD / f"cec_gate.{kind}.json")
    script = ["read_verilog /work/cec_gold.v", "rename center_check32 gold",
              f"read_json /work/cec_gate.{kind}.json", "rename center_check32 gate"]
    if kind == "ice40":
        script.append(f"techmap -map /work/{_ice40_models()} t:SB_LUT4 t:SB_CARRY")
    # сценарий ABC — файлом: Yosys делит строку -p по «;», встроенный сценарий с «;» разорвался бы (попытка 2026-10-31)
    (BUILD / "cec_fraig.abc").write_text("strash\n&get -n\n&fraig -x\n&put\ndc2\n", encoding="utf-8", newline="\n")
    script += ["proc", "opt_clean", "miter -equiv -flatten -make_outputs -ignore_gold_x gold gate miter", "hierarchy -top miter",
               "techmap", "opt -fast", "abc -script /work/cec_fraig.abc", "opt -full",
               "sat -verify -prove trigger 0 -show-inputs miter"]
    t0 = time.perf_counter()
    r = _run(script, 1, limit, f"cec_{kind}.log")
    lines = ["# Нетлист центра сверки против артефакта (SAT-sweeping ABC)", "",
             f"- Дата: {time.strftime('%Y-%m-%d %H:%M')}, нетлист `{kind}` (Ф1), предел {limit} с",
             "- Метод: miter артефакт `center_check32.v` против нетлиста → простые вентили → ABC `&fraig -x` (склейка эквивалентных узлов"
             " по доказательству SAT) → `sat -prove trigger 0`.", "",
             f"Исход: **{r['status']}**, {r['seconds']:.1f} с. {r.get('detail', '')}"]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{r['status']} за {time.perf_counter() - t0:.1f} с: {r.get('detail', '')[:300]}")
    return 0 if r["status"] == "proved" else 1


if __name__ == "__main__":
    sys.exit(main())
