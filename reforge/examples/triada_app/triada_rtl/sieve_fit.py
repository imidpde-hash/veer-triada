"""Наибольшая ширина свёрток K, при которой FOLD-сито помещается в iCE40-HX8K (максимальный параметр платы).

Сито K = 31 (47 простых, артефакт Ф1) требует 8 229 логических ячеек при 7 680 у HX8K (nextpnr, 2026-10-31).
Здесь для нескольких K: синтез тем же путём, что в Ф1 (synth.synthesize: тот же сценарий ABC), размещение и
трассировка nextpnr, покрытие простых из плана модели Ф0. Verilog пишется в build/sieve_fit, артефакты Ф1 не трогаются.

Запуск из app: python -m triada_rtl.sieve_fit [K ...]. Отчёт: artifacts/sieve-fit-report.md, данные — emulator/src/data/sieveFit.json.
"""

import json
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from triada.sieve import FoldSieve as SievePlan

from .blocks import FoldSieve
from .pnr import PNR, run_nextpnr, summarize
from .synth import synthesize
from .toolchain import BUILD, ROOT

OUT = BUILD / "sieve_fit"
REPORT = ROOT / "artifacts" / "sieve-fit-report.md"
DATA = ROOT / "emulator" / "src" / "data" / "sieveFit.json"


def one(K):
    name = f"fold_sieve32_k{K}"
    t0 = time.perf_counter()
    size = synthesize(name, FoldSieve(K, 32), out_dir=OUT)
    PNR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BUILD / f"{name}.ice40.json", PNR / f"{name}.ice40.json")
    code, out, err = run_nextpnr(["--hx8k", "--package", "ct256", "--json", f"/work/{name}.ice40.json",
                                  "--report", f"/work/{name}.report.json", "--log", f"/work/{name}.pnr.log",
                                  "--seed", "1", "--freq", "12", "--timing-allow-fail", "-q"])
    log = (PNR / f"{name}.pnr.log").read_text(encoding="utf-8", errors="replace") if (PNR / f"{name}.pnr.log").exists() else ""
    found = re.search(r"ICESTORM_LC:\s+(\d+)/\s*(\d+)", log)
    need = int(found.group(1)) if found else None
    rep = PNR / f"{name}.report.json"
    r = {"name": name, "code": code, "seconds": 0}
    if code == 0 and rep.exists():
        r["report"] = json.loads(rep.read_text(encoding="utf-8"))
    else:
        r["error"] = " / ".join(log.strip().splitlines()[-3:])[-300:]
    s = summarize(r)
    plan = SievePlan(K)
    return {"K": K, "primes": len(plan.covered), "certain": len(plan.certain), "certain_max": max(plan.certain),
            "first_uncovered": plan.first_uncovered, "lut4": size["ice40_lut4"], "carry": size["ice40_carry"],
            "lc_needed": need, "placed": s["placed"], "critical": s.get("critical"), "error": s.get("error"),
            "seconds": round(time.perf_counter() - t0, 1)}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ks = [int(k) for k in sys.argv[1:]] or [16, 20, 22, 24, 26, 28, 30]
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(one, ks))
    for r in rows:
        print(json.dumps({k: v for k, v in r.items() if k != "critical"}, ensure_ascii=False), flush=True)
    fits = [r for r in rows if r["placed"]]
    best = max(fits, key=lambda r: r["K"]) if fits else None
    DATA.write_text(json.dumps({"generated": time.strftime("%Y-%m-%d %H:%M"), "device": "hx8k", "lc_available": 7680,
                                "k31": {"K": 31, "primes": 47, "certain": 17, "lc_needed": 8229, "placed": False},
                                "rows": rows, "best": best}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    lines = ["# FOLD-сито на iCE40-HX8K: наибольшее K, которое помещается", "",
             f"- Дата: {time.strftime('%Y-%m-%d %H:%M')}, время {time.perf_counter() - t0:.0f} с; синтез — как в Ф1, размещение — nextpnr-ice40, HX8K CT256, зерно 1.",
             "- K = 31 (артефакт Ф1): 8 229 логических ячеек из 7 680 — не помещается.", "",
             "| K | Простых покрыто | Гарантированных (наибольшее) | Первое непокрытое | LUT4 | Перенос | Ячеек нужно | Размещено | Путь, нс (без площадок) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        c = r["critical"] or {}
        lines.append(f"| {r['K']} | {r['primes']} | {r['certain']} ({r['certain_max']}) | {r['first_uncovered']} | {r['lut4']} | {r['carry']} | "
                     f"{r['lc_needed']} | {'да' if r['placed'] else 'нет'} | {c.get('ns', '—')} ({c.get('core_ns', '—')}) |")
    lines += ["", f"Наибольшее K, которое помещается: {best['K'] if best else 'нет'}" +
              (f" — {best['primes']} простых, гарантированно до {best['certain_max']}." if best else ".")]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Отчёт: {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
