"""Избыточны ли внутренние ячейки iCE40-нетлиста сита, которые не ловит ни один набор векторов (открытый вопрос Ф1).

В Ф1 (verify._internal_score) 16 случайных внутренних ячеек нетлиста fold_sieve32 (iCE40) инвертировались по одной;
2 из 16 не поймал ни набор векторов, ни 500 000 случайных N, а SAT-доказательство избыточности не уложилось в 1100 с.
Здесь выбор Ф1 восстанавливается тем же зерном, затем для каждой непойманной ячейки — полный перебор всех 2^32
входов n: схема с инвертированной ячейкой против исходной (не против модели). Если ни один выход ни на одном
входе не изменился — ячейка логически избыточна (доказано перебором); иначе — контрпример.

Считается только нужная часть схемы: конус выходов, до которых доходит ячейка, и всё, что в него входит.
Запуск из app: python -m triada_rtl.redundancy [путь к нетлисту]. Отчёт: artifacts/sieve-redundancy-report.md.
"""

import json
import os
import random
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

from .gatesim import _GATES, Netlist, _lut4
from .toolchain import BUILD, ROOT

SEED = 20261030  # зерно Ф1 (verify.SEED)
MUTANTS = 16     # verify.MUTANTS
LOG2 = 16
CHUNK = 1 << LOG2
MASK = (1 << CHUNK) - 1
DEFAULT = BUILD / "redundancy" / "f1_fold_sieve32.ice40.json"
REPORT = ROOT / "artifacts" / "sieve-redundancy-report.md"


def picks_f1(net):
    """Те же 16 ячеек, что выбрал Ф1: random.Random(f"{SEED}/fold_sieve32/ice40/mutants").sample(внутренние, 16)."""
    outputs = {b for bits in net.outputs.values() for b in bits if isinstance(b, int)}
    internal = [i for i, c in enumerate(net.cells) if c[3] not in outputs]
    return random.Random(f"{SEED}/fold_sieve32/ice40/mutants").sample(internal, min(MUTANTS, len(internal)))


def plan(net, index):
    """Конус: ячейки после index (fanout), затронутые выходы и все ячейки, нужные для их расчёта."""
    users = defaultdict(list)
    for i, (_, _, ins, _) in enumerate(net.cells):
        for n in ins:
            users[n].append(i)
    out_nets = {b: p for p, bits in net.outputs.items() for b in bits if isinstance(b, int)}
    fan, stack = set(), [index]
    while stack:
        i = stack.pop()
        if i in fan:
            continue
        fan.add(i)
        stack += users[net.cells[i][3]]
    touched = sorted({net.cells[i][3] for i in fan if net.cells[i][3] in out_nets})
    driver = {c[3]: i for i, c in enumerate(net.cells)}
    need, stack = set(), list(fan)
    while stack:
        i = stack.pop()
        if i in need:
            continue
        need.add(i)
        stack += [driver[n] for n in net.cells[i][2] if n in driver]
    order = [i for i in range(len(net.cells)) if i in need]  # net.cells уже в порядке вычисления
    return order, sorted(fan), touched


def _low_columns():
    cols = []
    for j in range(LOG2):
        block = ((1 << (1 << j)) - 1) << (1 << j)
        pattern = 0
        for start in range(0, CHUNK, 1 << (j + 1)):
            pattern |= block << start
        cols.append(pattern)
    return cols


def _eval(net, order, nets):
    for i in order:
        kind, init, ins, out = net.cells[i]
        args = [nets[n] for n in ins]
        nets[out] = _lut4(MASK, init, *args) if kind == "SB_LUT4" else _GATES[kind][1](MASK, *args)


def scan(args):
    """Часть перебора: base от start до stop с шагом CHUNK. -> (проверено, первый вход с расхождением или None)."""
    path, index, start, stop = args
    net = Netlist(path)
    order, fan, touched = plan(net, index)
    fanset = set(fan)
    low = _low_columns()
    in_bits = net.inputs["n"]
    target = net.cells[index][3]
    checked = 0
    for base in range(start, stop, CHUNK):
        nets = {"0": 0, "1": MASK}
        for j, bit in enumerate(in_bits):
            nets[bit] = low[j] if j < LOG2 else (MASK if base >> j & 1 else 0)
        _eval(net, order, nets)
        before = {t: nets[t] for t in touched}
        nets[target] ^= MASK  # инверсия выхода ячейки
        _eval(net, [i for i in order if i in fanset and i != index], nets)
        for t in touched:
            diff = before[t] ^ nets[t]
            if diff:
                return checked + (diff & -diff).bit_length() - 1, base + (diff & -diff).bit_length() - 1
        checked += CHUNK
    return checked, None


def screen(net, path, index, count=4):
    """Быстрый отсев: первые count проходов (n < count·2^16) и столько же со случайными старшими битами."""
    rng = random.Random(index)
    bases = [i * CHUNK for i in range(count)] + [rng.getrandbits(16) << 16 for _ in range(count)]
    for b in bases:
        _, bad = scan((path, index, b, b + CHUNK))
        if bad is not None:
            return bad
    return None


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    path = sys.argv[1] if len(sys.argv) > 1 else str(DEFAULT)
    workers = int(os.environ.get("RED_WORKERS", "10"))
    t0 = time.perf_counter()
    net = Netlist(path)
    picks = picks_f1(net)
    rows = []
    hard = []
    for i in picks:
        kind, init, ins, out = net.cells[i]
        order, fan, touched = plan(net, i)
        bad = screen(net, path, i)
        rows.append({"cell": i, "kind": kind, "init": init, "cone": len(order), "fanout": len(fan), "outputs": len(touched),
                     "screen": bad})
        print(f"ячейка {i} {kind}: конус {len(order)}, после неё {len(fan)}, выходов {len(touched)}, отсев: "
              f"{'поймана на n = ' + str(bad) if bad is not None else 'не поймана'}", flush=True)
        if bad is None:
            hard.append(i)
    full = {}
    if hard:
        parts = max(1, workers // len(hard))
        step = (1 << 32) // parts
        jobs = [(path, i, k * step, (k + 1) * step) for i in hard for k in range(parts)]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for (p, i, a, b), (checked, bad) in zip(jobs, pool.map(scan, jobs)):
                acc = full.setdefault(i, {"checked": 0, "bad": None})
                acc["checked"] += checked
                if bad is not None and acc["bad"] is None:
                    acc["bad"] = bad
        for i in hard:
            print(f"ячейка {i}: перебор 2^32 — проверено {full[i]['checked']:,}, "
                  f"{'контрпример n = ' + str(full[i]['bad']) if full[i]['bad'] is not None else 'выходы не меняются ни на одном входе'}", flush=True)
    lines = ["# Избыточность непойманных ячеек iCE40-нетлиста сита", "",
             f"- Дата: {time.strftime('%Y-%m-%d %H:%M')}, время {time.perf_counter() - t0:.0f} с, нетлист `{os.path.basename(path)}` (Ф1, из `fold_sieve32.v` c SHA-256 440ff1da…)",
             "- Выбор ячеек — как в Ф1: `random.Random(\"20261030/fold_sieve32/ice40/mutants\").sample(внутренние, 16)`.",
             "- Сравнение: схема с инвертированной ячейкой против исходной схемы, по всем выходам, до которых доходит ячейка.", "",
             "| Ячейка | Тип | Конус | После неё | Выходов | Быстрый отсев | Полный перебор 2^32 |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        f = full.get(r["cell"])
        verdict = "—" if f is None else (f"контрпример n = {f['bad']}" if f["bad"] is not None else f"проверено {f['checked']:,}: **избыточна**".replace(",", " "))
        lines.append(f"| {r['cell']} | {r['kind']} | {r['cone']} | {r['fanout']} | {r['outputs']} | "
                     f"{'поймана, n = ' + str(r['screen']) if r['screen'] is not None else 'не поймана'} | {verdict} |")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Отчёт: {REPORT}")
    ok = all(full[i]["checked"] == 1 << 32 or full[i]["bad"] is not None for i in hard)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
