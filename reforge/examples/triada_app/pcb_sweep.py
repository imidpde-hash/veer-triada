"""Свип параметров виртуальной платы Triada Silicon PCB (движок эмулятора) с записью в журнал тестов.

Запуск из app (нужны Node и установленный эмулятор):
    python pcb_sweep.py
Папка эмулятора — EMULATOR_DIR (по умолчанию копия emulator/ в репозитории), метка отчёта — PCB_TAG
(copy — копия в репозитории, original — исходная папка эмулятора).
Движок эмулятора только читается. Результат: artifacts/testlog/pcb/<метка>/{summary.json, grid.csv.gz}, artifacts/pcb-sweep-report-<метка>.md,
записи в artifacts/testlog/journal.jsonl (запуск и по записи на каждый инвариант, неудачи остаются открытыми).
"""

import json
import os
import sys
from pathlib import Path

import testlog

ROOT = Path(__file__).resolve().parents[1]
EMU = Path(os.environ.get("EMULATOR_DIR", str(ROOT / "emulator")))
TAG = os.environ.get("PCB_TAG", "copy")
OUT = ROOT / "artifacts" / "testlog" / "pcb" / TAG
REPORT = ROOT / "artifacts" / f"pcb-sweep-report-{TAG}.md"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    tsx = EMU / "node_modules" / "tsx" / "dist" / "cli.mjs"
    if not tsx.exists():
        print(f"нет {tsx}: установите зависимости эмулятора (npm install --legacy-peer-deps)")
        return 2
    os.environ["EMULATOR_DIR"], os.environ["OUT_DIR"] = str(EMU), str(OUT)
    entry, code = testlog.run("pcb_sweep", ["node", str(tsx), str(ROOT / "app" / "pcb" / "sweep.mts")],
                              {"точек": "23040", "эмулятор": TAG}, cwd=EMU)
    if code != 0:
        testlog.write_index()
        return code
    summary = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    for c in summary["checks"]:
        status = "pass" if c["violations"] == 0 else "fail"
        example = f"; пример: {json.dumps(c['examples'][0], ensure_ascii=False)[:200]}" if c["examples"] else ""
        testlog.add(f"pcb_{c['id']}", status, f"{c['title']}: нарушений {c['violations']} из {c['total']}{example}",
                    {"эмулятор": TAG}, "свип виртуальной платы")
    testlog.write_index()
    write_report(summary, entry)
    bad = [c for c in summary["checks"] if c["violations"]]
    print(f"\nИнвариантов {len(summary['checks'])}, нарушено {len(bad)}: {', '.join(c['id'] for c in bad) or 'нет'}")
    print(f"Отчёт: {REPORT}")
    return 0


def write_report(s, entry):
    r = s["ranges"]
    lines = ["# Свип виртуальной платы Triada Silicon PCB", "",
             f"- Эмулятор: `{EMU}` (метка {TAG})",
             f"- Запуск: журнал `{entry['id']}`, коммит {entry['commit']}{'*' if entry.get('dirty') else ''}, {s['generated']}",
             f"- Точек: {s['points']:,}".replace(",", " ") + f" (ядра {len(s['axes']['kernels'])}, частота шага {s['axes']['freq']}, пыль {s['axes']['dust']} %, "
             f"среда {s['axes']['ambient']} °C, плюс логические: работа, пакет DMA, SB1, SB3, SB4). Данные: `artifacts/testlog/pcb/grid.csv.gz`.",
             "- Движок эмулятора только читался. Модель оценочная: числа не измерены на железе.", "",
             "## Инварианты", "", "| ID | Что проверяется | Проверок | Нарушений | Итог |", "|---|---|---|---|---|"]
    for c in s["checks"]:
        lines.append(f"| {c['id']} | {c['title']} | {c['total']} | {c['violations']} | {'ok' if not c['violations'] else '**НЕ ВЫПОЛНЕНО**'} |")
    lines += ["", "## Что показали нарушения", ""]
    for c in s["checks"]:
        if c["violations"]:
            lines.append(f"- **{c['id']}**: {c['title']}." + (f" {c['note']}." if c.get("note") else ""))
            if c["examples"]:
                lines.append(f"  Пример: `{json.dumps(c['examples'][0], ensure_ascii=False)[:300]}`")
    lines += ["", "## Диапазоны по всему пространству параметров", "", "| Величина | Мин | Макс |", "|---|---|---|"]
    names = {"fmaxF": "Fmax ПЛИС, МГц", "fmaxA": "Fmax ASIC, ГГц", "temp": "Температура кристалла, °C", "ripple": "Пульсации, мВ",
             "jitter": "Джиттер, пс", "vdd": "VDD ядра, В", "speedF": "Ускорение ПЛИС против CPU, ×", "speedA": "Ускорение ASIC против CPU, ×",
             "phi0": "Совпадение с Ф0, %"}
    lines += [f"| {names[k]} | {r[k]['min']} | {r[k]['max']} |" for k in names]
    lines += ["", f"Различных значений «совпадения с Ф0»: {len(s['phi0Values'])}: {s['phi0Values']}.", "",
              "## Чувствительность: меняется один параметр от базовой точки", "",
              f"Базовая точка: {s['sensitivityBaseline']}. Fmax ПЛИС в ней {s['baselineOut']['fmaxF']} МГц, ASIC {s['baselineOut']['fmaxA']} ГГц, "
              f"температура {s['baselineOut']['temp']} °C.", "",
              "| Параметр | Значение | ΔFmax ПЛИС, МГц | ΔFmax ASIC, ГГц | Δпульсации, мВ | ΔT, °C | Δджиттер, пс | Δсовп. с Ф0, % | Δускорение ПЛИС | Крит. команда |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    lines += [f"| {x['axis']} | {x['value']} | {x['dFmaxF']} | {x['dFmaxA']} | {x['dRipple']} | {x['dTemp']} | {x['dJitter']} | {x['dPhi0']} | {x['dSpeedF']} | {x['crit']} |"
              for x in s["sensitivity"]]
    lines += ["", "## Пакетный прогон 10 000 тактов (детерминизм и скорость симуляции)", "",
              "| Ядро | Пакет DMA | SB1 | SHA-256 (начало) | Симулятор, такт/с | ПЛИС, мкс | ASIC, мкс | CPU, мкс |", "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {t['kernel']} | {t['burst']} | {t['sb1']} | `{t['sha']}` | {t['cps']:,} | {t['fpgaUs']} | {t['asicUs']} | {t['cpuUs']} |".replace(",", " ")
              for t in s["turbo"]]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sys.exit(main())
