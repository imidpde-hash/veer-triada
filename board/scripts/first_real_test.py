"""Первый реальный тест Триады на RTL-модели платы (Verilator).

Задача Manchester Baby (1948): наибольший собственный делитель N = 262 144.
Программы берутся из эталона Ф0 без изменений (KILBURN_RING и FIGURE8_DIVISION),
исполняются ядром SystemVerilog и сверяются с эталоном по шагам, аккумулятору и ответу.
Затем стенд повторяет прогон, выводит результаты на экран платы через видеопамять
и снимает фото платы. Текст на экране пишет стенд (хост), а не программа Triada.

Запуск:  python scripts/first_real_test.py
Вывод:   out/first_real_test/ (сценарии, журналы, фото, trace.fst, results.json)
"""
import datetime
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import regress as R  # noqa: E402

N = 262_144
MAX_STEPS = 5_000_000
OUT = R.ROOT / "out" / "first_real_test"
RERUN_KILBURN_MAX_S = 60.0   # повторять Килберна в визуальном прогоне, если он быстрый

# Шрифт 3x5: пять строк по три бита, старший бит — левый пиксель.
FONT = {
    "0": [7, 5, 5, 5, 7], "1": [2, 6, 2, 2, 7], "2": [7, 1, 7, 4, 7], "3": [7, 1, 7, 1, 7],
    "4": [5, 5, 7, 1, 1], "5": [7, 4, 7, 1, 7], "6": [7, 4, 7, 5, 7], "7": [7, 1, 1, 1, 1],
    "8": [7, 5, 7, 5, 7], "9": [7, 5, 7, 1, 7], "A": [2, 5, 7, 5, 5], "B": [6, 5, 6, 5, 6],
    "C": [3, 4, 4, 4, 3], "D": [6, 5, 5, 5, 6], "E": [7, 4, 6, 4, 7], "F": [7, 4, 6, 4, 4],
    "G": [3, 4, 5, 5, 3], "H": [5, 5, 7, 5, 5], "I": [7, 2, 2, 2, 7], "K": [5, 5, 6, 5, 5],
    "L": [4, 4, 4, 4, 7], "O": [2, 5, 5, 5, 2],
    "P": [6, 5, 6, 4, 4], "R": [6, 5, 6, 5, 5], "S": [3, 4, 2, 1, 6], "T": [7, 2, 2, 2, 2],
    "U": [5, 5, 5, 5, 7], "V": [5, 5, 5, 5, 2], "X": [5, 5, 2, 5, 5], "=": [0, 7, 0, 7, 0],
    "-": [0, 0, 7, 0, 0], " ": [0, 0, 0, 0, 0],
}
# В ширину 3 буквы M и N не различить: им отведено 5 пикселей.
WIDE = {"M": [17, 27, 21, 17, 17], "N": [17, 25, 21, 19, 17]}
BG, GREEN, AMBER, WHITE, RED = 0x06120CFF, 0x34D399FF, 0xFBBF24FF, 0xE5E7EBFF, 0xF43F5EFF


def prepare(src, data):
    img = R.assemble(src, sorted(data))
    dv = [(img.names[k], v) for k, v in data.items()]
    return img, dv


def program_lines(img, dv):
    """Только загрузка данных и программы (без питания, сброса и запуска)."""
    return R.scenario(img.words, dv, MAX_STEPS, len(img.words), img.ans_addr())[3:-3]


def run_sim(name, lines, extra_args=()):
    """Как regress.run_case, плюс дополнительные ключи стенда (например --trace 1)."""
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    scn = out / "case.scn"
    scn.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cmd = R.sim_command(
           "--cfg", "config/board_default.ini",
           "--scn", str(scn.relative_to(R.ROOT)).replace("\\", "/"),
           "--out", str(out.relative_to(R.ROOT)).replace("\\", "/"),
           "--set", "fault_enable=0", *extra_args)
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=str(R.ROOT), timeout=3600)
    return out, p.returncode, time.time() - t0


def all_halts(log_path):
    text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    return [{"name": m.group(2), "steps": int(m.group(3)), "acc": int(m.group(5), 16),
             "cycles": int(m.group(8)), "t_us": float(m.group(9))}
            for m in R.HALT_RE.finditer(text)]


def last_phys(log_path):
    lines = [s for s in Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines()
             if s.startswith("PHYS")]
    if not lines:
        return {}
    return {kv.split("=", 1)[0]: kv.split("=", 1)[1] for kv in lines[-1].split() if "=" in kv}


def screen_lines(rows):
    """Кадр 64x36 RGBA32: фон и строки текста 3x5 (M и N 5x5), запись словами по два пикселя."""
    w, h = 64, 36
    px = [BG] * (w * h)
    for r, (text, color) in enumerate(rows):
        y0, x = 1 + 6 * r, 1
        for ch in text:
            glyph, gw = (WIDE[ch], 5) if ch in WIDE else (FONT.get(ch, FONT[" "]), 3)
            for gy, bits in enumerate(glyph):
                for gx in range(gw):
                    if bits & (1 << (gw - 1 - gx)) and x + gx < w and y0 + gy < h:
                        px[(y0 + gy) * w + x + gx] = color
            x += gw + 1
    return [f"write 0x{R.VRAM + 8 * i:08X} 0x{(px[2 * i + 1] << 32) | px[2 * i]:016X}"
            for i in range(w * h // 2)]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    algos = {
        "kilburn": (R.KILBURN_RING, R.kilburn_data(N, R.RING), ()),
        "figure8": (R.FIGURE8_DIVISION, R.figure8_data(N, R.RING), ("--trace", "1")),
    }
    results = {"N": N, "started": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
               "algos": {}}
    images = {}

    # 1. Прогон на RTL и сверка с эталоном Ф0
    for name, (src, data, extra) in algos.items():
        img, dv = prepare(src, data)
        images[name] = (img, dv)
        f0_t0 = time.time()
        g = R.golden(src, data, MAX_STEPS)
        f0_s = time.time() - f0_t0
        lines = ["power on", "wait 300", "reset"] + program_lines(img, dv) + \
                ["run", f"waithalt {R.MAX_US:.0f}", f"read 0x{R.CORE_REG + 0x60:08X}"]
        out, rc, wall = run_sim(f"{name}_{N}", lines, extra)
        r = R.parse_log(out / "log.txt")
        problems = list(r["errs"]) + ([f"код возврата {rc}"] if rc else [])
        problems += R.check_stp(g, r) if g.get("kind") == "STP" else [f"эталон: {g}"]
        h = r["halt"] or {}
        ans = R.RING.decode(r["ans_raw"]) if h.get("ans_valid") and r["ans_raw"] is not None else None
        results["algos"][name] = {
            "ok": not problems, "problems": problems,
            "steps_rtl": h.get("steps"), "steps_f0": g.get("steps"),
            "acc_rtl": h.get("acc"), "acc_f0": g.get("acc"),
            "ans_rtl": ans, "ans_f0": g.get("answer"),
            "cycles": h.get("cycles"), "wall_s": round(wall, 2), "f0_python_s": round(f0_s, 3),
            "sim_t_us": all_halts(out / "log.txt")[-1]["t_us"] if all_halts(out / "log.txt") else None,
            "log": str((out / "log.txt").relative_to(OUT)).replace("\\", "/"),
        }
        status = "OK" if not problems else "FAIL"
        print(f"{status} {name}: шаги RTL={h.get('steps')} Ф0={g.get('steps')}, "
              f"ответ RTL={ans} Ф0={g.get('answer')}, такты={h.get('cycles')}, {wall:.1f} с",
              flush=True)

    fst = OUT / f"figure8_{N}" / "trace.fst"
    results["fst"] = {"path": str(fst.relative_to(OUT)).replace("\\", "/") if fst.exists() else None,
                      "bytes": fst.stat().st_size if fst.exists() else 0}

    # 2. Визуальный прогон: повтор программ, результат на экране платы, фото
    k, f = results["algos"]["kilburn"], results["algos"]["figure8"]
    all_ok = k["ok"] and f["ok"]
    rows = [("TRIADA RTL REV5", GREEN), (f"N={N}", WHITE),
            (f"ANS={k['ans_rtl'] if k['ans_rtl'] is not None else 'ERR'}", AMBER),
            (f"KILB {k['steps_rtl'] if k['steps_rtl'] is not None else 'ERR'}", WHITE),
            (f"FIG8 {f['steps_rtl'] if f['steps_rtl'] is not None else 'ERR'}", WHITE),
            ("F0 MATCH OK" if all_ok else "F0 MISMATCH", GREEN if all_ok else RED)]
    rerun = ["figure8"] + (["kilburn"] if k["wall_s"] <= RERUN_KILBURN_MAX_S else [])
    lines = ["power on", "wait 300", "reset"]
    for i, name in enumerate(rerun):
        if i:
            lines.append("reset")
        lines += program_lines(*images[name]) + ["run", f"waithalt {R.MAX_US:.0f}"]
    lines += screen_lines(rows)
    lines += [f"write 0x{R.CSR + 0x020:08X} 0x{(0xFF if all_ok else 0x81):X}",
              # первый кадр после включения VGA неполный (развёртка стартует с середины):
              # ждём больше одного кадра 60 Гц и только потом снимаем
              f"write 0x{R.CSR + 0x400:08X} 1", "wait 20000", "frame first_real_test",
              "print visual"]
    out, rc, wall = run_sim("visual", lines)
    halts = all_halts(out / "log.txt")
    expect = [results["algos"][n]["steps_rtl"] for n in rerun]
    photo = out / "frames" / "first_real_test.png"
    results["visual"] = {
        "rerun": rerun, "halt_steps": [x["steps"] for x in halts],
        "consistent": [x["steps"] for x in halts] == expect,
        "photo": str(photo.relative_to(OUT)).replace("\\", "/") if photo.exists() else None,
        "phys": last_phys(out / "log.txt"), "wall_s": round(wall, 2), "rc": rc,
        "errs": R.parse_log(out / "log.txt")["errs"], "screen": [t for t, _ in rows],
    }
    print(f"визуальный прогон: повтор {rerun}, шаги {results['visual']['halt_steps']}, "
          f"совпадает={results['visual']['consistent']}, фото={results['visual']['photo']}",
          flush=True)

    results["finished"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    (OUT / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    print(f"ИТОГО: {'OK' if all_ok and results['visual']['consistent'] else 'FAIL'}; "
          f"results.json записан", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
