"""Размещение и трассировка iCE40 (nextpnr-ice40, YoWASP): настоящие задержки и Fmax блоков «Триады».

Вход — iCE40-нетлисты Yosys (`*.ice40.json`): 9 блоков Ф1 (те, что проверены в Ф1) и 3 последовательных ядра.
Кристалл по умолчанию — iCE40-HX8K, корпус CT256 (наибольший в семействе HX). nextpnr запускается в песочнице
проекта, как Yosys: кэш и временные файлы в .cache, видна только папка build/pnr.

Запуск из app: python -m triada_rtl.pnr [блок ...]. Отчёт: artifacts/pnr-report.md, данные — build/pnr/*.report.json
и emulator/src/data/pnrParams.json.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .toolchain import BUILD, CACHE, ROOT, _kill_tree

F1_BUILD = Path(__file__).resolve().parents[2] / "build"
PNR = BUILD / "pnr"
REPORT = ROOT / "artifacts" / "pnr-report.md"
DATA = ROOT / "emulator" / "src" / "data" / "pnrParams.json"
BLOCKS = [("ring_adder32", F1_BUILD), ("negator32", F1_BUILD), ("rotator32", F1_BUILD), ("ctz32", F1_BUILD),
          ("fold32_k16", F1_BUILD), ("nfold32_k16", F1_BUILD), ("to_rns32", F1_BUILD), ("fold_sieve32", F1_BUILD),
          ("center_check32", F1_BUILD), ("triada_core_kilburn", BUILD), ("triada_core_figure8", BUILD),
          ("triada_core_allops", BUILD)]
DEVICE = os.environ.get("PNR_DEVICE", "hx8k")
PACKAGE = os.environ.get("PNR_PACKAGE", "ct256")
SEED = int(os.environ.get("PNR_SEED", "1"))


def run_nextpnr(args, timeout=7200):
    exe = Path(sys.executable).with_name("yowasp-nextpnr-ice40" + (".exe" if os.name == "nt" else ""))
    if not exe.exists():
        raise FileNotFoundError(f"нет {exe}: установите yowasp-nextpnr-ice40 в .venv проекта (install-check)")
    PNR.mkdir(parents=True, exist_ok=True)
    for path in (CACHE / "yowasp", CACHE / "tmp"):
        path.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="pnr_", dir=CACHE / "tmp"))
    env = dict(os.environ, YOWASP_CACHE_DIR=str(CACHE / "yowasp"), TMP=str(tmp), TEMP=str(tmp), YOWASP_MOUNT="/work=.")
    proc = subprocess.Popen([str(exe), *args], cwd=PNR, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        proc.communicate()
        return 124, "", f"не уложилось в {timeout} с"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return proc.returncode, out, err


def place(name, src):
    PNR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src / f"{name}.ice40.json", PNR / f"{name}.ice40.json")
    t0 = time.perf_counter()
    code, out, err = run_nextpnr([f"--{DEVICE}", "--package", PACKAGE, "--json", f"/work/{name}.ice40.json",
                                  "--asc", f"/work/{name}.asc", "--report", f"/work/{name}.report.json",
                                  "--log", f"/work/{name}.pnr.log", "--seed", str(SEED), "--freq", "12",
                                  "--timing-allow-fail", "-q"])
    result = {"name": name, "code": code, "seconds": round(time.perf_counter() - t0, 1)}
    rep = PNR / f"{name}.report.json"
    if code == 0 and rep.exists():
        result["report"] = json.loads(rep.read_text(encoding="utf-8"))
    else:
        log = PNR / f"{name}.pnr.log"
        tail = (log.read_text(encoding="utf-8", errors="replace") if log.exists() else out + err).strip().splitlines()[-8:]
        result["error"] = " / ".join(tail)[-600:]
    return result


def summarize(r):
    """Из отчёта nextpnr: занятость, Fmax по тактовым доменам, самый длинный путь (в том числе вход → выход)."""
    rep = r.get("report")
    if not rep:
        return {"name": r["name"], "placed": False, "error": r.get("error", f"код {r['code']}"), "seconds": r["seconds"]}
    util = {k: v for k, v in rep.get("utilization", {}).items() if v.get("used")}
    fmax = {clk: round(v.get("achieved", 0.0), 2) for clk, v in rep.get("fmax", {}).items()}
    worst = None
    for cp in rep.get("critical_paths", []):
        path = cp.get("path", [])
        total = sum(seg.get("delay", 0.0) for seg in path)
        logic = sum(seg.get("delay", 0.0) for seg in path if seg.get("type") == "logic")
        route = sum(seg.get("delay", 0.0) for seg in path if seg.get("type") == "routing")
        # площадки ввода-вывода: сегменты, начинающиеся или кончающиеся на ячейке SB_IO
        io = sum(seg.get("delay", 0.0) for seg in path
                 if "$sb_io" in str(seg.get("from", {}).get("cell", "")) or "$sb_io" in str(seg.get("to", {}).get("cell", "")))
        cand = {"from": cp.get("from"), "to": cp.get("to"), "ns": round(total, 3), "logic_ns": round(logic, 3), "routing_ns": round(route, 3),
                "io_ns": round(io, 3), "core_ns": round(total - io, 3), "segments": len(path)}
        if worst is None or cand["ns"] > worst["ns"]:
            worst = cand
    return {"name": r["name"], "placed": True, "seconds": r["seconds"], "utilization": util, "fmax_mhz": fmax, "critical": worst}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    want = set(sys.argv[1:])
    jobs = [(n, s) for n, s in BLOCKS if not want or n in want]
    workers = int(os.environ.get("PNR_WORKERS", "4"))
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda job: place(*job), jobs))
    rows = [summarize(r) for r in results]
    for s in rows:
        print(json.dumps(s, ensure_ascii=False)[:400], flush=True)
    DATA.write_text(json.dumps({"generated": time.strftime("%Y-%m-%d %H:%M"), "device": DEVICE, "package": PACKAGE, "seed": SEED,
                                "tool": "nextpnr-ice40 0.11.1 (yowasp 0.11.1.0.post826)", "blocks": rows}, ensure_ascii=False, indent=1) + "\n",
                    encoding="utf-8", newline="\n")
    lines = ["# Размещение и трассировка iCE40 (nextpnr)", "",
             f"- Дата: {time.strftime('%Y-%m-%d %H:%M')}, время {time.perf_counter() - t0:.0f} с; кристалл iCE40-{DEVICE.upper()}, корпус {PACKAGE}, зерно {SEED}.",
             "- Инструмент: nextpnr-ice40 0.11.1 (YoWASP), временная модель — из базы кристалла (chipdb) nextpnr, не измерение на плате.",
             "- Для комбинационных блоков Fmax нет (нет тактов): дан самый длинный путь «вход → выход» в нс. Для ядер — Fmax такта.", "",
             "| Блок | Размещён | Логических ячеек | Fmax, МГц | Самый длинный путь, нс | без площадок ввода-вывода, нс | логика / трассы, нс | Время P&R, с |",
             "|---|---|---|---|---|---|---|---|"]
    for s in rows:
        if not s["placed"]:
            lines.append(f"| `{s['name']}` | НЕТ: {s['error'][:150]} | — | — | — | — | — | {s['seconds']} |")
            continue
        lc = s["utilization"].get("ICESTORM_LC", {})
        c = s["critical"] or {}
        lines.append(f"| `{s['name']}` | да | {lc.get('used', '—')} из {lc.get('available', '—')} | "
                     f"{', '.join(f'{v}' for v in s['fmax_mhz'].values()) or '—'} | {c.get('ns', '—')} | {c.get('core_ns', '—')} | {c.get('logic_ns', '—')} / {c.get('routing_ns', '—')} | {s['seconds']} |")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Отчёт: {REPORT}")
    return 0 if all(s["placed"] for s in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
