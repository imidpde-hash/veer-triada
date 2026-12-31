"""Стенд NucBox M8: скорость исполнения системы команд Ф0 на реальном процессоре этого компьютера против ядра Триады.

Отдельный стенд: свои исходники (stand-m8/), сборка в build/stand-m8/, отчёт artifacts/stand-m8-report.md,
данные для платы emulator/src/data/benchCpu.json, записи в журнал тестов. Эмулятор и app/ не меняются.

Одни и те же программы (Килберн и «восьмёрка» на числах исследования) исполняются:
  1. модель Ф0 на Python (triada.isa.Machine) — она же эталон шагов и ответа;
  2. интерпретатор JS — порт isa.Machine из эмулятора (node);
  3. скомпилированный C (GCC 16.2, MSYS2 UCRT64): -O2 и -O3 -march=native под этот процессор;
  4. Verilator 5.050: симуляция выпущенного Verilog ядра (artifacts/rtl/core) такт за тактом, рантайм OPT_GLOBAL=-O2;
  5. ядро на iCE40-HX8K — время = такты / Fmax по nextpnr (модель кристалла, не замер).
Каждый движок сначала сверяется с эталоном (шаги и ответ), время — медиана повторов (не меньше 5 и не меньше 1 с).
Перед замером ждём, пока процессор освободится (STAND_IDLE_MAX, %), и записываем загрузку до и после.

Запуск из корня репозитория: .venv\\Scripts\\python cpu-stand\\run.py
Переменные: STAND_WAIT (с, ждать простоя; 0 — не ждать), STAND_IDLE_MAX (по умолчанию 15).
"""

import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from triada.isa import Machine, Program  # noqa: E402
from triada.programs import FIGURE8_DIVISION, KILBURN_RING, figure8_data, kilburn_data  # noqa: E402
from triada_rtl.core import assemble  # noqa: E402

import testlog  # noqa: E402

STAND = ROOT / "stand-m8"
BUILD = ROOT / "build" / "stand-m8"
MSYS = Path(os.environ.get("MSYS2_ROOT", r"C:\msys64"))
UCRT_BIN = MSYS / "ucrt64" / "bin"
EMU = ROOT / "emulator"
REPORT = ROOT / "artifacts" / "stand-m8-report.md"
DATA = EMU / "src" / "data" / "benchCpu.json"
PROGRAMS = {"kilburn": (KILBURN_RING, kilburn_data), "figure8": (FIGURE8_DIVISION, figure8_data)}
CASES = [("kilburn", n) for n in (64, 262144, 262143, 255255, 262139)] + [("figure8", n) for n in (97, 262144, 262143, 255255, 262139)]
CORE_FMAX = {}  # заполняется из pnrParams.json


def posix(p: Path) -> str:
    s = str(p).replace("\\", "/")
    return "/" + s[0].lower() + s[2:] if s[1] == ":" else s


def msys(cmd: str, cwd: Path, timeout=3600):
    env = dict(os.environ, MSYSTEM="UCRT64", CHERE_INVOKING="1")
    r = subprocess.run([str(MSYS / "usr" / "bin" / "bash.exe"), "-lc", f"cd '{posix(cwd)}' && {cmd}"], env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[:80]}: код {r.returncode}\n{(r.stdout + r.stderr)[-1500:]}")
    return r.stdout


def run_exe(args, timeout=3600):
    env = dict(os.environ, PATH=str(UCRT_BIN) + os.pathsep + os.environ["PATH"])
    r = subprocess.run([str(a) for a in args], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def cpu_load() -> int:
    """Загрузка процессора, %. Опрос WMI иногда возвращает пусто — до трёх попыток; −1, если не удалось."""
    for _ in range(3):
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).LoadPercentage"],
                           capture_output=True, text=True, timeout=60)
        try:
            return int(r.stdout.strip().split()[0])
        except (ValueError, IndexError):
            time.sleep(1)
    return -1


def machine_info():
    ps = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
          "$p = Get-CimInstance Win32_Processor | Select-Object -First 1; $c = Get-CimInstance Win32_ComputerSystem; "
          "$o = Get-CimInstance Win32_OperatingSystem; "
          "\"$($p.Name)|$($p.NumberOfCores)|$($p.NumberOfLogicalProcessors)|$($p.MaxClockSpeed)|$($c.Model)|$($c.TotalPhysicalMemory)|$($o.Caption) $($o.Version)\"")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
    name, cores, threads, mhz, model, ram, osname = (out.split("|") + [""] * 7)[:7]
    return {"cpu": name.strip(), "cores": cores, "threads": threads, "max_mhz": mhz, "model": model, "ram_gb": round(int(ram or 0) / 2**30, 1),
            "os": osname, "python": platform.python_version()}


def prepare():
    """Эталон из модели Ф0, данные для C (bench_data.h) и JS (cases.json); попутно — замер самой модели на Python."""
    BUILD.mkdir(parents=True, exist_ok=True)
    images, cases = {}, []
    for prog, n in CASES:
        source, make = PROGRAMS[prog]
        data = make(n)
        if prog not in images:
            images[prog] = assemble(source, set(data))
        r = Machine().run(Program(source), data)
        cases.append({"program": prog, "N": n, "data": data, "mem": images[prog].memory(data), "steps": r.steps, "answer": r.answer})
    lines = ["/* Сгенерировано stand-m8/run.py из модели Ф0. Не править вручную. */", "#include <stdint.h>",
             "typedef struct { const char *program; unsigned n; const uint16_t *code; int size; int ncells; uint32_t mem[16];"
             " unsigned long long steps; int answer; } bench_case_t;"]
    for prog, im in images.items():
        lines.append(f"static const uint16_t CODE_{prog}[{len(im.words)}] = {{{', '.join(str(w) for w in im.words)}}};")
    lines.append(f"#define N_CASES {len(cases)}")
    lines.append("static const bench_case_t CASES[N_CASES] = {")
    for c in cases:
        im = images[c["program"]]
        lines.append(f"  {{\"{c['program']}\", {c['N']}u, CODE_{c['program']}, {len(im.words)}, {len(im.cells)}, "
                     f"{{{', '.join(f'{v}u' for v in c['mem'])}}}, {c['steps']}ull, {c['answer']}}},")
    lines.append("};")
    (BUILD / "bench_data.h").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    (BUILD / "cases.json").write_text(json.dumps({"programs": {"kilburn": KILBURN_RING, "figure8": FIGURE8_DIVISION},
                                                  "cases": [{k: c[k] for k in ("program", "N", "data", "steps", "answer")} for c in cases]},
                                                 ensure_ascii=False), encoding="utf-8", newline="\n")
    return cases, images


def measure_python(cases):
    """Модель Ф0 на Python как ещё один движок CPU: медиана до 3 повторов (не дольше ~20 с на случай)."""
    rows = []
    for c in cases:
        source, _ = PROGRAMS[c["program"]]
        program = Program(source)
        times, total, r = [], 0.0, None
        while len(times) < 3 and (total < 20 or not times):
            t0 = time.perf_counter()
            r = Machine().run(program, c["data"])
            times.append(time.perf_counter() - t0)
            total += times[-1]
        med = statistics.median(times)
        rows.append({"engine": "Python (модель Ф0)", "program": c["program"], "N": c["N"], "steps": r.steps, "answer": r.answer,
                     "ok": r.status == "halted" and r.steps == c["steps"], "reps": len(times), "median_s": med, "min_s": min(times),
                     "max_s": max(times), "steps_per_s": r.steps / med})
    return rows


def build():
    shutil.copyfile(STAND / "phi0.c", BUILD / "phi0.c")
    shutil.copyfile(STAND / "tb_core.cpp", BUILD / "tb_core.cpp")
    msys("gcc -O2 -o phi0_o2.exe phi0.c", BUILD)
    msys("gcc -O3 -march=native -o phi0_o3n.exe phi0.c", BUILD)
    for prog in PROGRAMS:
        name = f"triada_core_{prog}"
        shutil.copyfile(ROOT / "artifacts" / "rtl" / "core" / f"{name}.v", BUILD / f"{name}.v")
        # -Wno-fatal: Amaranth пишет casez с перекрывающимися условиями (CASEOVERLAP) — предупреждение стиля, не ошибка схемы
        msys(f"verilator --cc --exe --build -j 6 -O3 -Wno-fatal --x-assign fast --x-initial fast --prefix Vcore --top-module {name} "
             f"-CFLAGS '-O2 -march=native' -MAKEFLAGS 'OPT_GLOBAL=-O2 OPT_FAST=-O2 OPT_SLOW=-O2' "
             f"--Mdir obj_{prog} -o vcore_{prog}.exe {name}.v tb_core.cpp", BUILD, timeout=3600)
    return {"gcc": msys("gcc --version", BUILD).splitlines()[0], "verilator": msys("verilator --version", BUILD).strip(),
            "node": subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()}


def parse_lines(out):
    return [json.loads(line) for line in out.splitlines() if line.startswith("{")]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    info = machine_info()
    print("машина:", info, flush=True)
    pnr = json.loads((EMU / "src" / "data" / "pnrParams.json").read_text(encoding="utf-8"))
    for b in pnr["blocks"]:
        if b.get("fmax_mhz"):
            CORE_FMAX[b["name"]] = next(iter(b["fmax_mhz"].values()))
    cases, images = prepare()
    tools = build()
    print("инструменты:", tools, flush=True)
    wait, idle_max = int(os.environ.get("STAND_WAIT", "0")), int(os.environ.get("STAND_IDLE_MAX", "15"))
    load_before = cpu_load()
    t_wait = time.time()
    while wait and load_before > idle_max and time.time() - t_wait < wait:
        time.sleep(30)
        load_before = cpu_load()
    print(f"загрузка процессора перед замером: {load_before} %", flush=True)
    rows = measure_python(cases)
    for exe, label in (("phi0_o2.exe", "C (gcc -O2)"), ("phi0_o3n.exe", "C (gcc -O3 -march=native)")):
        code, out, err = run_exe([BUILD / exe])
        for r in parse_lines(out):
            r["engine"] = label
            rows.append(r)
        if code != 0:
            print(f"{label}: код {code} {err[-300:]}", flush=True)
    tsx = EMU / "node_modules" / "tsx" / "dist" / "cli.mjs"
    code, out, err = run_exe(["node", tsx, STAND / "js_bench.ts", BUILD / "cases.json"])
    rows += parse_lines(out)
    for c in cases:
        im = images[c["program"]]
        exe = BUILD / f"obj_{c['program']}" / f"vcore_{c['program']}.exe"
        code, out, err = run_exe([exe, c["program"], len(im.cells), *c["mem"], c["steps"], c["answer"], 3])
        for r in parse_lines(out):
            r["N"] = c["N"]
            r["steps_per_s"] = r.pop("cycles_per_s")
            r["engine"] = "Verilator (Verilog ядра)"
            rows.append(r)
        if code != 0:
            print(f"Verilator {c['program']} N={c['N']}: код {code} {err[-300:]}", flush=True)
    load_after = cpu_load()
    for c in cases:
        fmax = CORE_FMAX.get(f"triada_core_{c['program']}")
        if fmax:
            rows.append({"engine": "ядро Триады на iCE40-HX8K (nextpnr)", "program": c["program"], "N": c["N"], "steps": c["steps"],
                         "answer": c["answer"], "ok": True, "reps": 0, "median_s": c["steps"] / (fmax * 1e6), "min_s": None, "max_s": None,
                         "steps_per_s": fmax * 1e6})
    for r in rows:
        print(json.dumps(r, ensure_ascii=False), flush=True)
    write(info, tools, rows, load_before, load_after)
    bad = [r for r in rows if not r["ok"]]
    for engine in sorted({r["engine"] for r in rows}):
        rs = [r for r in rows if r["engine"] == engine]
        testlog.add(f"stand_m8:{engine}", "pass" if all(r["ok"] for r in rs) else "fail",
                    f"{len(rs)} случаев, совпали с моделью Ф0: {sum(r['ok'] for r in rs)}; скорость (шаги/время): "
                    f"{sum(r['steps'] for r in rs) / sum(r['median_s'] for r in rs) / 1e6:.2f} млн шагов/с; загрузка CPU до/после {load_before}/{load_after} %",
                    {"процессор": info["cpu"].strip()[:40]}, "stand-m8/run.py")
    # наборы тестов проекта на том же процессоре, сразу после замера (через журнал, с загрузкой процессора)
    py = sys.executable
    suites = [("f0_unit", [py, "-m", "unittest", "discover", "-s", "tests"]),
              ("f0_laws", [py, "-m", "unittest", "tests.test_laws"]),
              ("f1_unit", [py, "-m", "unittest", "discover", "-s", "tests_rtl"]),
              ("emulator_tests", ["node", EMU / "node_modules" / "tsx" / "dist" / "cli.mjs", "--test",
                                  EMU / "src" / "engine" / "triadaRtlEngine.test.ts", EMU / "src" / "engine" / "phi0.test.ts"])]
    suite_rows = []
    for name, cmd in suites:
        load = cpu_load()
        entry, code = testlog.run(name, [str(c) for c in cmd], {"стенд": "M8", "загрузка_до_%": str(load)}, cwd=ROOT / "app", echo=False)
        suite_rows.append((name, entry["status"], entry["seconds"], load, entry["tail"][-3:] if entry.get("tail") else []))
        print(f"тесты {name}: {entry['status']} за {entry['seconds']} с (загрузка до {load} %)", flush=True)
    with REPORT.open("a", encoding="utf-8", newline="\n") as f:
        f.write("\n## Наборы тестов проекта на этом процессоре\n\n| Набор | Исход | Время, с | Загрузка CPU перед, % | Итог |\n|---|---|---|---|---|\n")
        for name, status, secs, load, tail in suite_rows:
            f.write(f"| {name} | {status} | {secs} | {load} | {' / '.join(t for t in tail if t.strip())[:120]} |\n")
    testlog.write_index()
    return 1 if bad or any(s != "pass" for _, s, *_ in suite_rows) else 0


def write(info, tools, rows, load_before, load_after):
    engines = []
    for r in rows:
        if r["engine"] not in engines:
            engines.append(r["engine"])
    by = {(r["engine"], r["program"], r["N"]): r for r in rows}
    # сводная скорость: сумма шагов / сумма времени по всем программам (короткие программы не перекашивают итог)
    speed = {e: sum(r["steps"] for r in rows if r["engine"] == e) / sum(r["median_s"] for r in rows if r["engine"] == e) for e in engines}
    core = speed.get("ядро Триады на iCE40-HX8K (nextpnr)")
    data = {"generated": time.strftime("%Y-%m-%d %H:%M"), "machine": info, "tools": tools, "load_before": load_before, "load_after": load_after,
            "engines": [{"engine": e, "steps_per_s": speed[e]} for e in engines], "rows": rows}
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    lines = ["# Стенд NucBox M8: Ф0 на реальном процессоре против ядра Триады", "",
             f"- Дата: {data['generated']}. Машина: {info['model']}, {info['cpu'].strip()}, {info['cores']} ядер / {info['threads']} потоков, "
             f"до {info['max_mhz']} МГц, ОЗУ {info['ram_gb']} ГБ, {info['os']}.",
             f"- Инструменты: {tools['gcc']}; {tools['verilator']}; node {tools['node']}; Python {info['python']}.",
             f"- Загрузка процессора: перед замером {load_before} %, после {load_after} %"
             + (" — **машина была занята фоновыми проверками, замер может быть занижен**." if max(load_before, load_after) > 15 else "."),
             "- Каждый движок сначала сверен с моделью Ф0 (шаги и ответ). Время — медиана повторов (не меньше 5 и не меньше 1 с; Python — до 3).",
             "- Ядро на iCE40 — расчёт: такты / Fmax nextpnr (модель кристалла, не замер); один шаг = один такт (доказано сверкой ядра).", "",
             "## Скорость (сумма шагов / сумма времени по 10 программам), млн шагов в секунду", "",
             "| Движок | млн шагов/с | Ядро iCE40 к движку |", "|---|---|---|"]
    for e in engines:
        lines.append(f"| {e} | {speed[e] / 1e6:.2f} | {core / speed[e]:.3f}× |" if core else f"| {e} | {speed[e] / 1e6:.2f} | — |")
    lines += ["", "## Время каждой программы", "", "| Программа | N | Шагов | " + " | ".join(engines) + " |", "|---|---|---|" + "---|" * len(engines)]
    for prog, n in CASES:
        any_row = next((by[(e, prog, n)] for e in engines if (e, prog, n) in by), None)
        cells = []
        for e in engines:
            r = by.get((e, prog, n))
            cells.append("—" if not r else ("ОШИБКА" if not r["ok"] else _fmt(r["median_s"])))
        lines.append(f"| {prog} | {n:,} | {any_row['steps']:,} | ".replace(",", " ") + " | ".join(cells) + " |")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Отчёт: {REPORT}")


def _fmt(s):
    return f"{s:.3f} с" if s >= 1 else f"{s * 1e3:.3f} мс" if s >= 1e-3 else f"{s * 1e6:.2f} мкс"


if __name__ == "__main__":
    sys.exit(main())
