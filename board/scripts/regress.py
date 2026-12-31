"""Регрессия виртуальной платы TRIADA против эталона Ф0 (reference/triada_f0).

Что проверяется:
  1. Команды кольцевой машины: LDA STO ADD NEG ROT TST JMP CTZ FOLD NFOLD STP —
     число шагов, аккумулятор, ответ в ANS (декодирование как в эталоне).
  2. Алгоритмы: Килберн (KILBURN_RING) и восьмёрка (FIGURE8_DIVISION) на разных N.
  3. Ошибки исполнения: неинициализированная ячейка, выход за программу, предел шагов,
     неизвестная команда, FOLD с k=0 (статусы совпадают с исключениями эталона).
  4. ECC: одиночная ошибка исправляется, двойная останавливает ядро.
  5. Пиксельные ядра: кадр 64x36 бит в бит совпадает с эталоном (kernels_ref.py).
  6. SDRAM-подобная память: запись/чтение, потеря заряда без обновления.

Запуск:  python scripts/regress.py [--only имя] [--jobs 4]
Отчёт:   artifacts/regress-report.md и строки OK/FAIL в консоли.
"""
import argparse
import concurrent.futures as cf
import datetime
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "reference" / "triada_f0"))
sys.path.insert(0, str(ROOT / "scripts"))

from triada.isa import Machine  # noqa: E402
from triada.programs import (FIGURE8_DIVISION, KILBURN_RING,  # noqa: E402
                             figure8_data, kilburn_data)
from triada.ring import Ring  # noqa: E402
from triada_asm import assemble  # noqa: E402
from kernels_ref import frame  # noqa: E402

RING = Ring(32)
DMEM_BASE = 0x10000000
IMEM_BASE = 0x10100000
CORE_REG = 0x10200000
CSR = 0x40000000
RAM = 0x80000000
VRAM = 0x90000000
HALT_CODE = {"NONE": 0, "STP": 1, "ILLEGAL": 2, "PC_END": 3, "STEPS": 4, "BADADDR": 5,
             "UNINIT": 6, "PARITY": 7, "BUSERR": 8, "USER": 9}
MAX_US = 2_000_000.0   # предел ожидания останова в симуляторном времени, мкс


def sim_command(*args):
    """Command that starts the virtual board on this machine (Windows needs an MSYS2 UCRT64 wrapper)."""
    script = (ROOT / "scripts" / "run_sim.sh").as_posix()
    wrapper = os.environ.get("MSYS2_RUNNER")
    return (["cmd", "/c", wrapper] if wrapper else ["bash"]) + [script, *args]


def golden(source, data, max_steps):
    """Результат эталона Ф0 в терминах платы."""
    m = Machine(RING, max_steps=max_steps)
    try:
        r = m.run(source, dict(data))
    except RuntimeError as e:
        msg = str(e)
        if "нет ячейки" in msg:
            return {"kind": "UNINIT"}
        if "вышло за конец" in msg:
            return {"kind": "PC_END"}
        return {"kind": "ERR", "msg": msg}
    except ValueError as e:
        return {"kind": "ILLEGAL", "msg": str(e)}
    if r.status == "hang":
        return {"kind": "STEPS", "steps": r.steps}
    return {"kind": "STP", "steps": r.steps, "acc": r.acc & 0xFFFFFFFF, "answer": r.answer}


def scenario(words, data_addr_vals, max_steps, limit, ans_addr, extra=()):
    """Сценарий: загрузка данных и программы, запуск, ожидание останова, чтение."""
    lines = ["power on", "wait 300", "reset"]
    for addr, val in data_addr_vals:
        lines.append(f"write 0x{DMEM_BASE + 8 * addr:08X} 0x{val & 0xFFFFFFFF:08X}")
    for i, w in enumerate(words):
        lines.append(f"write 0x{IMEM_BASE + 8 * i:08X} 0x{w & 0xFFFFFFFF:08X}")
    lines.append(f"write 0x{CORE_REG + 0x18:08X} {limit}")
    lines.append(f"write 0x{CORE_REG + 0x20:08X} {max_steps}")
    lines.append(f"write 0x{CORE_REG + 0x68:08X} 0x{ans_addr:X}")
    lines += list(extra)
    lines += ["run", f"waithalt {MAX_US:.0f}", f"read 0x{CORE_REG + 0x60:08X}"]
    return lines


def run_case(name, lines, out_root):
    out = out_root / name
    out.mkdir(parents=True, exist_ok=True)
    scn = out / "case.scn"
    scn.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # функциональные тесты сравниваются с эталоном без случайных ошибок физики;
    # физика ошибок проверяется отдельным тестом (phys_*)
    cmd = sim_command(
           "--cfg", "config/board_default.ini", "--scn", str(scn.relative_to(ROOT)).replace("\\", "/"),
           "--out", str(out.relative_to(ROOT)).replace("\\", "/"),
           "--set", "fault_enable=0")
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT), timeout=3600)
    dt = time.time() - t0
    return parse_log(out / "log.txt"), p.returncode, dt


HALT_RE = re.compile(r"HALT code=(\d+) name=(\S+) steps=(\d+) pc=(\d+) acc=0x([0-9A-F]+) "
                     r"ans=(\w+) ans_valid=(\d) cycles=(\d+) t_us=([\d.]+) running=(\d)")


def parse_log(path):
    res = {"halt": None, "ans_raw": None, "rd": [], "errs": [], "vw": {}, "frames": []}
    if not Path(path).exists():
        res["errs"].append("нет журнала")
        return res
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = HALT_RE.match(line)
        if m:
            res["halt"] = {"code": int(m.group(1)), "name": m.group(2), "steps": int(m.group(3)),
                           "pc": int(m.group(4)), "acc": int(m.group(5), 16),
                           "ans_valid": int(m.group(7)), "cycles": int(m.group(8))}
        elif line.startswith("ANS 0x"):
            res["ans_raw"] = int(line.split()[1], 16)
        elif line.startswith("RD "):
            parts = line.split()
            res["rd"].append((int(parts[1], 16), int(parts[2], 16)))
        elif line.startswith("VW "):
            parts = line.split()
            res["vw"][int(parts[1])] = int(parts[2], 16)
        elif line.startswith("ERR") or line.startswith("RDERR") or line.startswith("VWERR"):
            res["errs"].append(line)
        elif line.startswith("FRAME "):
            res["frames"].append(line.split()[1])
        elif line.startswith("VGA "):
            res["vga"] = {kv.split("=")[0]: kv.split("=")[1] for kv in line.split()[1:] if "=" in kv}
    return res


def check_stp(g, r):
    problems = []
    h = r["halt"]
    if h is None:
        return ["нет строки HALT"]
    if h["code"] != HALT_CODE["STP"]:
        problems.append(f"останов {h['name']} вместо STP")
    if h["steps"] != g["steps"]:
        problems.append(f"шаги {h['steps']} != эталон {g['steps']}")
    if h["acc"] != g["acc"]:
        problems.append(f"acc 0x{h['acc']:08X} != эталон 0x{g['acc']:08X}")
    rtl_ans = RING.decode(r["ans_raw"]) if (h["ans_valid"] and r["ans_raw"] is not None) else None
    if rtl_ans != g["answer"]:
        problems.append(f"ответ {rtl_ans} != эталон {g['answer']}")
    return problems


def check_err(g, r, expect_code=None):
    h = r["halt"]
    if h is None:
        return ["нет строки HALT"]
    want = expect_code if expect_code is not None else HALT_CODE[g["kind"]]
    if h["code"] != want:
        return [f"останов {h['name']}({h['code']}) вместо {want}"]
    return []


# ---------------------------------------------------------------------------
# наборы тестов
# ---------------------------------------------------------------------------
def enc(v):
    return RING.encode(v)


def directed_cases():
    cases = []

    def stp(name, src, data, max_steps=10_000, expect_error=None):
        cases.append((name, src, data, max_steps, expect_error))

    stp("lda_sto", "LDA A\nSTO ANS\nSTP", {"A": enc(123), "ANS": 0})
    stp("add_wrap", "LDA A\nADD B\nSTO ANS\nSTP", {"A": 0xFFFFFFF0, "B": 0x20, "ANS": 0})
    stp("add_zero_minus", "LDA A\nADD B\nSTO ANS\nSTP", {"A": enc(5), "B": enc(-5), "ANS": 0})
    stp("neg_pos", "LDA A\nNEG\nSTO ANS\nSTP", {"A": enc(7), "ANS": 0})
    stp("neg_allones", "LDA A\nNEG\nSTO ANS\nSTP", {"A": 0xFFFFFFFF, "ANS": 0})
    stp("rot_pos5", "LDA A\nROT 5\nSTO ANS\nSTP", {"A": 0x80000001, "ANS": 0})
    stp("rot_neg3", "LDA A\nROT -3\nSTO ANS\nSTP", {"A": 0x12345678, "ANS": 0})
    stp("rot_32", "LDA A\nROT 32\nSTO ANS\nSTP", {"A": 0x0F0F0F0F, "ANS": 0})
    stp("ctz_word", "LDA A\nCTZ\nSTO ANS\nSTP", {"A": 0x00A00000, "ANS": 0})
    stp("ctz_zero", "LDA Z\nCTZ\nSTO ANS\nSTP", {"Z": 0, "ANS": 0})
    stp("tst_z_skip",
        "LDA Z\nTST Z\nJMP NOTZ\nLDA ONE\nSTO ANS\nSTP\nNOTZ:\nLDA TWO\nSTO ANS\nSTP",
        {"Z": 0, "ONE": 1, "TWO": 2, "ANS": 0})
    stp("tst_z_nskip",
        "LDA A\nTST Z\nJMP NOTZ\nLDA ONE\nSTO ANS\nSTP\nNOTZ:\nLDA TWO\nSTO ANS\nSTP",
        {"A": 9, "ONE": 1, "TWO": 2, "ANS": 0})
    stp("tst_n_neg",
        "LDA A\nTST N\nJMP POS\nLDA ONE\nSTO ANS\nSTP\nPOS:\nLDA TWO\nSTO ANS\nSTP",
        {"A": enc(-4), "ONE": 1, "TWO": 2, "ANS": 0})
    stp("tst_l_odd",
        "LDA A\nTST L\nJMP EVEN\nLDA ONE\nSTO ANS\nSTP\nEVEN:\nLDA TWO\nSTO ANS\nSTP",
        {"A": 7, "ONE": 1, "TWO": 2, "ANS": 0})
    stp("fold3", "LDA A\nFOLD 3\nSTO ANS\nSTP", {"A": 0xDEADBEEF, "ANS": 0})
    stp("nfold4", "LDA A\nNFOLD 4\nSTO ANS\nSTP", {"A": 0xDEADBEEF, "ANS": 0})
    stp("fold1_all", "LDA A\nFOLD 1\nSTO ANS\nSTP", {"A": 0x7FFFFFFF, "ANS": 0})
    stp("nfold1", "LDA A\nNFOLD 1\nSTO ANS\nSTP", {"A": 0x0000FFFF, "ANS": 0})
    stp("fold31", "LDA A\nFOLD 31\nSTO ANS\nSTP", {"A": 0xFFFFFFFF, "ANS": 0})
    stp("fold32_max", "LDA A\nFOLD 32\nSTO ANS\nSTP", {"A": 0xFFFFFFFF, "ANS": 0})
    stp("nfold40", "LDA A\nNFOLD 40\nSTO ANS\nSTP", {"A": 0x12345678, "ANS": 0})
    stp("ans_absent", "LDA A\nSTP", {"A": 42})
    loop = ("LDA CNT\nLOOP:\nTST Z\nJMP BODY\nJMP DONE\nBODY:\nSTO T\nLDA ACC\nADD T\n"
            "STO ACC\nLDA T\nADD MONE\nJMP LOOP\nDONE:\nLDA ACC\nSTO ANS\nSTP")
    stp("loop_sum", loop, {"CNT": 5, "ACC": 0, "MONE": enc(-1), "Z": 0, "ANS": 0})
    stp("loop_sum_big", loop, {"CNT": 300, "ACC": 0, "MONE": enc(-1), "Z": 0, "ANS": 0})
    # ошибки исполнения
    stp("err_uninit", "LDA X\nSTP", {}, expect_error=None)
    stp("err_pc_end", "LDA A\nNEG\nSTO ANS", {"A": 3, "ANS": 0})
    stp("err_hang", "L:\nJMP L", {}, max_steps=1000)
    # алгоритмы из исследования
    for n in (2, 3, 4, 5, 6, 7, 8, 9, 15, 16, 21, 97, 101, 1001):
        stp(f"kilburn_{n}", KILBURN_RING, kilburn_data(n, RING), max_steps=5_000_000)
    for n in (2, 3, 4, 5, 6, 8, 9, 15, 21, 64, 97, 256, 1000, 4097, 65537, 99991, 262143):
        stp(f"figure8_{n}", FIGURE8_DIVISION, figure8_data(n, RING), max_steps=5_000_000)
    return cases


RAW_CASES = [
    # имя, машинные слова IMEM, ожидаемый код останова платы (эталон не выражает)
    ("raw_illegal_opcode", [0xC0000000], 2),
    ("raw_fold_k0", [0x90000000], 2),
    ("raw_badaddr_dmem", [0x10001388, 0xB0000000], 5),   # LDA 5000: вне DMEM
]


def ecc_cases():
    out = []
    # одиночная ошибка в DMEM: ответ верный, счётчик исправлений > 0
    src = "LDA A\nSTO ANS\nSTP"
    img = assemble(src, ["A", "ANS"])
    a = img.names["A"]
    out.append(("ecc_dmem_sec", img, [(a, 0x1234), (img.names["ANS"], 0)],
                [f"flip dmem {a} 5"], {"ans": 0x1234, "sec_min": 1, "code": 1}))
    # одиночная ошибка в IMEM (бит операнда LDA): программа исполняется верно
    out.append(("ecc_imem_sec", img, [(a, 0x1234), (img.names["ANS"], 0)],
                ["flip imem 0 3"], {"ans": 0x1234, "sec_min": 1, "code": 1}))
    # двойная ошибка в DMEM: неисправимо, останов PARITY
    out.append(("ecc_dmem_ded", img, [(a, 0x1234), (img.names["ANS"], 0)],
                [f"flip dmem {a} 5", f"flip dmem {a} 17"], {"code": 7}))
    return out


PIXEL_CASES = [
    ("pix_hash", 0, 0x0102030405060708, 0x5851F42D4C957F2D),
    ("pix_hash_b", 0, 0xDEADBEEF12345678, 0x9E3779B97F4A7C15),
    ("pix_wave", 1, 0x0102030405060708, 0x5851F42D4C957F2D),
    ("pix_sbox", 2, 0x0102030405060708, 0x5851F42D4C957F2D),
    ("pix_sbox_b", 2, 0xCAFEBABE00000001, 0x0000000000000001),
]


def run_all(only, jobs):
    out_root = ROOT / "out" / "regress"
    out_root.mkdir(parents=True, exist_ok=True)
    jobs_list = []   # (имя, функция проверки, аргументы)

    for name, src, data, max_steps, expect_error in directed_cases():
        if only and only not in name:
            continue
        img = assemble(src, sorted(data))
        g = golden(src, data, max_steps)
        dv = [(img.names[k], v) for k, v in data.items()]
        lines = scenario(img.words, dv, max_steps, len(img.words), img.ans_addr())
        jobs_list.append((name, lines, ("gold", g, expect_error)))

    for name, words, want in RAW_CASES:
        if only and only not in name:
            continue
        lines = scenario(words, [], 10_000, len(words), 0xFFFF)
        jobs_list.append((name, lines, ("raw", want)))

    for name, img, dv, extra, exp in ecc_cases():
        if only and only not in name:
            continue
        lines = scenario(img.words, dv, 10_000, len(img.words), img.ans_addr(), extra=extra)
        jobs_list.append((name, lines, ("ecc", exp)))

    for name, sel, pay, mul in PIXEL_CASES:
        if only and only not in name:
            continue
        lines = ["power on", "wait 300", "reset",
                 f"kernel {sel} 0x{pay:016X} 0x{mul:016X} 0",
                 "renderwait 200000", "dumpvram 1152"]
        jobs_list.append((name, lines, ("pix", sel, pay, mul)))

    if not only or "vga" in only:
        lines = ["power on", "wait 300", "reset", "write 0x40000400 1", "vgacheck"]
        jobs_list.append(("vga_timing", lines, ("vga",)))

    if not only or "sdram" in only or "ram" in only:
        # удержание: обновление выключено, tRET = 2000 тактов; строка 0 закрывается
        # обращением к строке 1 (тот же банк, индекс 8), затем читается — распад
        lines = ["power on", "wait 300", "reset",
                 f"write 0x{RAM:08X} 0x1122334455667788",
                 f"write 0x{RAM + 8:08X} 0x99AABBCCDDEEFF00",
                 f"read 0x{RAM:08X}", f"read 0x{RAM + 8:08X}",
                 "write 0x40000600 0", "write 0x40000618 2000",
                 f"write 0x{RAM + 16:08X} 0x0F0F0F0F0F0F0F0F",
                 "wait 100",
                 f"read 0x{RAM + 0x40:08X}",
                 f"read 0x{RAM + 16:08X}",
                 "read 0x40000628"]
        jobs_list.append(("sdram_retention", lines, ("ram",)))

    results = {}
    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = {ex.submit(run_case, name, lines, out_root): (name, spec)
                for name, lines, spec in jobs_list}
        for fut in cf.as_completed(futs):
            name, spec = futs[fut]
            try:
                r, rc, dt = fut.result()
            except Exception as e:  # noqa: BLE001
                results[name] = {"exc": f"исключение при запуске: {e}", "dt": 0.0}
                continue
            pre = list(r["errs"])
            if rc != 0:
                pre.append(f"код возврата {rc}")
            results[name] = {"pre": pre, "spec": spec, "r": r, "dt": dt}
    return results, jobs_list


def judge(name, spec, r, dt):
    """Возвращает (ok, список замечаний)."""
    problems = []
    kind = spec[0]
    if kind == "gold":
        _, g, expect_error = spec
        if g["kind"] == "STP":
            problems += check_stp(g, r)
        else:
            problems += check_err(g, r)
    elif kind == "raw":
        problems += check_err({"kind": "ILLEGAL"}, r, expect_code=spec[1])
    elif kind == "ecc":
        exp = spec[1]
        h = r["halt"]
        if h is None:
            return False, ["нет строки HALT"]
        if "code" in exp and h["code"] != exp["code"]:
            problems.append(f"останов {h['name']}({h['code']}) вместо {exp['code']}")
        if "ans" in exp:
            if r["ans_raw"] != exp["ans"]:
                problems.append(f"ANS 0x{(r['ans_raw'] or 0):08X} != 0x{exp['ans']:08X}")
        if "sec_min" in exp:
            ecc = [v for a, v in r["rd"] if a == CORE_REG + 0x60]
            sec = (ecc[-1] & 0xFFFF) if ecc else -1
            if sec < exp["sec_min"]:
                problems.append(f"счётчик ECC sec={sec} < {exp['sec_min']}")
    elif kind == "pix":
        _, sel, pay, mul = spec
        want = frame(sel, pay, mul, 0)
        got = []
        for i in range(1152):
            if i not in r["vw"]:
                problems.append(f"нет слова VRAM {i}")
                break
            w = r["vw"][i]
            got.append(w & 0xFFFFFFFF)
            got.append((w >> 32) & 0xFFFFFFFF)
        if len(got) == 2304:
            bad = [i for i in range(2304) if got[i] != want[i]]
            if bad:
                i = bad[0]
                problems.append(f"пикселей различается: {len(bad)}; первый idx={i} "
                                f"rtl=0x{got[i]:08X} эталон=0x{want[i]:08X}")
    elif kind == "vga":
        v = r.get("vga")
        if not v:
            return False, ["нет строки VGA"]
        want = {"line_px": "800", "frame_lines": "525", "hs_w": "96", "vs_w": "2",
                "act_px": "640", "act_lines": "480"}
        for k, w in want.items():
            if v.get(k) != w:
                problems.append(f"{k}={v.get(k)} вместо {w}")
        if not (59.9 < float(v.get("hz", 0)) < 60.0):
            problems.append(f"частота кадра {v.get('hz')} Гц вместо 59.94")
    elif kind == "ram":
        rd = {a: v for a, v in r["rd"]}
        if rd.get(RAM) != 0x1122334455667788:
            problems.append(f"RAM[0] = 0x{rd.get(RAM, 0):016X}")
        if rd.get(RAM + 8) != 0x99AABBCCDDEEFF00:
            problems.append(f"RAM[1] = 0x{rd.get(RAM + 8, 0):016X}")
        # без обновления за 100 мкс (20000 тактов) при tRET=2000: слово потеряло ровно 1 бит
        v = rd.get(RAM + 16)
        if v is None:
            problems.append("нет чтения RAM[2]")
        else:
            diff = bin(v ^ 0x0F0F0F0F0F0F0F0F).count("1")
            if diff != 1:
                problems.append(f"ожидалась потеря 1 бита, получено {diff} отличающихся бит")
        decay = [v for a, v in r["rd"] if a == CSR + 0x628]
        if not decay or decay[-1] < 1:
            problems.append("счётчик потерь заряда не вырос")
    return (len(problems) == 0), problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()

    t0 = time.time()
    results, _ = run_all(args.only, args.jobs)
    lines = []
    n_ok = n_bad = 0
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines.append(f"# Регрессия виртуальной платы TRIADA — {stamp}\n")
    lines.append("| тест | результат | замечания | сек |")
    lines.append("|---|---|---|---|")
    for name in sorted(results):
        val = results[name]
        if "exc" in val:
            ok, probs, dt = False, [val["exc"]], val["dt"]
        else:
            dt = val["dt"]
            ok_j, probs_j = judge(name, val["spec"], val["r"], dt)
            probs = list(val["pre"]) + probs_j
            ok = ok_j and not val["pre"]
        n_ok += ok
        n_bad += (not ok)
        status = "OK" if ok else "FAIL"
        print(f"{status:4s} {name:24s} {dt:6.1f}s {'; '.join(probs)}")
        lines.append(f"| {name} | {status} | {'; '.join(probs) or '—'} | {dt:.1f} |")
    total = time.time() - t0
    summary = f"\nИТОГО: OK={n_ok} FAIL={n_bad} всего={n_ok + n_bad}, время {total:.0f} с"
    print(summary)
    lines.append(summary)
    rep = ROOT / "artifacts" / "regress-report.md"
    rep.parent.mkdir(parents=True, exist_ok=True)
    rep.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if n_bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
