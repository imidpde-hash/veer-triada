"""Одиночные неисправности в нетлисте и оценка проверки: пропустит ли она неверный ответ (задача 004).

Вопрос: центр сверки «Триады» (двоичная сверка и 4 канала вычетов) и чисто двоичная сверка дают один и тот же
флаг ok в исправной схеме. Что меняется, когда в самой проверке сломана одна ячейка?

Модель неисправности — по одной ячейке нетлиста (iCE40 SB_LUT4 / SB_CARRY или простой вентиль), выход которой:
  stuck0  залип в 0;  stuck1  залип в 1;  flip  инвертирован.
Инверсия на каждом из векторов равна одиночному сбою (SEU) на каждом векторе отдельно: векторы считаются
независимо, побитово-параллельно, как в gatesim.

Векторы — те же, что в Ф1 (cases.center_check32): верные тройки (N, ответ, наименьший делитель), ответы и делители
с одним перевёрнутым битом, случайные тройки. Для каждой неисправности на неверных тройках считается ложное
«принято» (ok = 1 при эталоне 0, опасная сторона), на верных — ложное «отклонено» (ok = 0 при эталоне 1, безопасная).

Движок считает только конус влияния неисправной ячейки (события по топологическому порядку) и сверяется с полным
пересчётом всей схемы на выборке неисправностей прямо в прогоне.

Не входит: неисправности входных линий (общие для обоих вариантов), двойные неисправности, задержки.

Запуск: cd app && ..\\.venv\\Scripts\\python -m triada_rtl.faults [--kinds ice40,gates] [--seed N]
"""

import argparse
import hashlib
import heapq
import json
import platform
import random
import time
from collections import defaultdict
from datetime import datetime

from .cases import center_check32
from .gatesim import Netlist, _GATES, _lut4, _pack
from .synth import yosys_version
from .toolchain import BUILD, ROOT

__all__ = ["FaultSim", "MODES", "categories", "analyse"]

MODES = ("stuck0", "stuck1", "flip")
REPORT = ROOT / "artifacts" / "fault-injection.md"
DATA = ROOT / "artifacts" / "fault-injection.json"
FINDINGS = ROOT / "work" / "task-004" / "findings.md"
SEED = 20261113
DESIGNS = (("triada", "Триада: двоичная сверка и каналы вычетов", "center_check32"),
           ("binary", "Только двоичная сверка", "base_center_binary32"))
VECTORS = 40_006  # 6 краевых, 10 000 × (верная, ответ с флипом, делитель с флипом), 10 000 случайных


def _eval(m, kind, init, args):
    return _lut4(m, init, *args) if kind == "SB_LUT4" else _GATES[kind][1](m, *args)


class FaultSim:
    """Нетлист, посчитанный на векторах, и быстрый пересчёт при одной неисправной ячейке."""

    def __init__(self, netlist: Netlist, vectors: dict):
        self.nl = netlist
        count = len(next(iter(vectors.values())))
        self.count, self.m = count, (1 << count) - 1
        nets = {"0": 0, "1": self.m}
        for port, bits in netlist.inputs.items():
            for net, column in zip(bits, _pack(vectors[port], len(bits))):
                nets[net] = column
        self.base = []
        for kind, init, ins, out in netlist.cells:
            nets[out] = _eval(self.m, kind, init, [nets[n] for n in ins])
            self.base.append(nets[out])
        self.nets = nets
        self.users = defaultdict(list)
        for i, (_, _, ins, _) in enumerate(netlist.cells):
            for net in set(ins):
                self.users[net].append(i)
        self.out_nets = {net for bits in netlist.outputs.values() for net in bits}

    def faulty(self, i, mode):
        return {"stuck0": 0, "stuck1": self.m, "flip": self.base[i] ^ self.m}[mode]

    def run(self, i, mode):
        """Изменившиеся провода при неисправной ячейке i: {провод: столбец}; пусто, если неисправность ничего не меняет."""
        cells = self.nl.cells
        value = self.faulty(i, mode)
        if value == self.base[i]:
            return {}
        out_i = cells[i][3]
        delta = {out_i: value}
        heap = list(self.users[out_i])
        heapq.heapify(heap)
        queued = set(heap)
        while heap:
            j = heapq.heappop(heap)
            kind, init, ins, out = cells[j]
            v = _eval(self.m, kind, init, [delta.get(n, self.nets[n]) for n in ins])
            if v != self.base[j]:
                delta[out] = v
                for u in self.users[out]:
                    if u not in queued:
                        queued.add(u)
                        heapq.heappush(heap, u)
        return delta

    def run_full(self, i, mode):
        """Эталон для самопроверки: пересчёт всех ячеек. Возвращает значения всех выходных проводов."""
        nets = dict(self.nets)  # входы и константы берутся из базового расчёта
        for j, (kind, init, ins, out) in enumerate(self.nl.cells):
            nets[out] = self.faulty(i, mode) if j == i else _eval(self.m, kind, init, [nets[n] for n in ins])
        return {net: nets[net] for net in self.out_nets}

    def outputs(self, delta):
        return {net: delta.get(net, self.nets[net]) for net in self.out_nets}


def _mask(count, predicate):
    return int("".join("1" if predicate(i) else "0" for i in range(count - 1, -1, -1)), 2)


def categories(expected_ok):
    """Маски строк: верные, неверные, неверные с одним перевёрнутым битом, неверные случайные."""
    count = len(expected_ok)
    if count != VECTORS:
        raise ValueError(f"набор векторов center_check32 изменился: {count} вместо {VECTORS}")
    right = _mask(count, lambda i: expected_ok[i] == 1)
    wrong = _mask(count, lambda i: expected_ok[i] == 0)
    flip = _mask(count, lambda i: expected_ok[i] == 0 and 6 <= i < 30_006 and (i - 6) % 3 in (1, 2))
    rand = _mask(count, lambda i: expected_ok[i] == 0 and i >= 30_006)
    return {"right": right, "wrong": wrong, "flip": flip, "random": rand}


SERIOUS = 0.01  # «тяжёлая» неисправность: принимает не меньше 1 % ответов с одним перевёрнутым битом


def analyse(sim: FaultSim, masks: dict, mode: str, driver=None):
    """Опасные ячейки без учёта той, что выдаёт итоговый флаг ok (driver): она общая для всех путей."""
    nl, m = sim.nl, sim.m
    (ok_net,) = nl.outputs["ok"]
    n_wrong, n_flip, n_right = (masks[k].bit_count() for k in ("wrong", "flip", "right"))
    sites = len(nl.cells)
    res = {"sites": sites, "dangerous": 0, "dangerous_excl_ok": 0, "serious": 0, "serious_excl_ok": 0, "dangerous_flip": 0,
           "blind": 0, "nuisance": 0, "silent": 0, "fa_flip_sum": 0, "fa_all_sum": 0}
    for i in range(sites):
        delta = sim.run(i, mode)
        if not any(net in delta for net in sim.out_nets):
            res["silent"] += 1  # неисправность не доходит до выходов ни на одном векторе
            continue
        ok = delta.get(ok_net, sim.nets[ok_net])
        fa_all, fa_flip = (ok & masks["wrong"]).bit_count(), (ok & masks["flip"]).bit_count()
        fr = ((ok ^ m) & masks["right"]).bit_count()
        res["fa_all_sum"] += fa_all
        res["fa_flip_sum"] += fa_flip
        res["dangerous"] += fa_all > 0
        res["dangerous_excl_ok"] += fa_all > 0 and i != driver
        res["serious"] += fa_flip >= SERIOUS * n_flip
        res["serious_excl_ok"] += fa_flip >= SERIOUS * n_flip and i != driver
        res["dangerous_flip"] += fa_flip > 0
        res["blind"] += fa_flip == n_flip
        res["nuisance"] += fr > 0
    res["mean_fa_flip"] = res["fa_flip_sum"] / (sites * n_flip)
    res["mean_fa_all"] = res["fa_all_sum"] / (sites * n_wrong)
    res["n_wrong"], res["n_flip"], res["n_right"] = n_wrong, n_flip, n_right
    return res


def self_check(sim: FaultSim, rng: random.Random, sample: int):
    """Движок по конусу влияния против полного пересчёта на выборке неисправностей."""
    cells = list(range(len(sim.nl.cells)))
    bad = checked = 0
    for i in rng.sample(cells, min(sample, len(cells))):
        for mode in MODES:
            checked += 1
            bad += sim.outputs(sim.run(i, mode)) != sim.run_full(i, mode)
    return {"checked": checked, "mismatches": bad}


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_design(key, stem, kind, vectors, masks, expected_ok, rng, sample):
    path = BUILD / f"{stem}.{kind}.json"
    nl = Netlist(path, top=stem)
    t0 = time.perf_counter()
    sim = FaultSim(nl, vectors)
    (ok_net,) = nl.outputs["ok"]
    base_ok = sim.nets[ok_net]
    want_ok = _mask(sim.count, lambda i: expected_ok[i] == 1)
    driver = next((i for i, c in enumerate(nl.cells) if c[3] == ok_net), None)
    controls = {"fault_free_mismatches": (base_ok ^ want_ok).bit_count()}
    if driver is not None:
        controls["ok_stuck1_false_accepts"] = (sim.run(driver, "stuck1").get(ok_net, base_ok) & masks["wrong"]).bit_count()
        controls["ok_stuck1_expected"] = masks["wrong"].bit_count()
    controls["self_check"] = self_check(sim, rng, sample)
    out = {"design": key, "kind": kind, "netlist": f"build/{stem}.{kind}.json", "sha256": _sha(path), "sites": len(nl.cells),
           "controls": controls, "modes": {}}
    for mode in MODES:
        t1 = time.perf_counter()
        out["modes"][mode] = analyse(sim, masks, mode, driver)
        out["modes"][mode]["seconds"] = round(time.perf_counter() - t1, 1)
        print(f"[{key} {kind}] {mode}: {out['modes'][mode]}", flush=True)
    out["seconds"] = round(time.perf_counter() - t0, 1)
    return out


def _pct(a, b):
    return f"{100 * a / b:.1f} %".replace(".", ",") if b else "—"


def _prob(x):
    return f"{100 * x:.2f} %".replace(".", ",")


def report(data):
    names = {"stuck0": "залип в 0", "stuck1": "залип в 1", "flip": "инвертирован (сбой на каждом векторе)"}
    lines = [
        "# Неисправности самой проверки: центр сверки против двоичной сверки (задача 004)",
        "",
        f"- Дата: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Python {platform.python_version()}, {yosys_version()}",
        f"- Зерно: {data['meta']['seed']}; векторов {data['meta']['vectors']} (набор Ф1 `cases.center_check32`): "
        f"верных {data['meta']['right']}, неверных {data['meta']['wrong']}, из них с одним перевёрнутым битом {data['meta']['flip']}.",
        "- Команда: `cd app && ..\\.venv\\Scripts\\python -m triada_rtl.faults`",
        "- Модель: по одной неисправной ячейке нетлиста за раз (каждая ячейка, три вида неисправности). Нетлисты — те же, что в замерах задачи 003.",
        "",
        "**Ложное «принято»** — ok = 1 на неверной тройке: опасная сторона, неверный ответ прошёл. "
        "**Ложное «отклонено»** — ok = 0 на верной: безопасная сторона. "
        "**Опасная ячейка** — её неисправность даёт хотя бы одно ложное «принято» на неверных тройках. "
        "**Тяжёлая** — принимает не меньше 1 % ответов с одним перевёрнутым битом. "
        "Ячейка, выдающая итоговый флаг ok, общая для всех путей: её неисправность опасна в любом варианте, поэтому она показана отдельно.",
        "",
    ]
    for kind in ("ice40", "gates"):
        rows = [r for r in data["results"] if r["kind"] == kind]
        if not rows:
            continue
        lines += [f"## Нетлист {'iCE40 (SB_LUT4, SB_CARRY)' if kind == 'ice40' else 'из простых вентилей Yosys'}", "",
                  "| Проверка | Ячеек | Неисправность | Опасных ячеек (все) | Опасных, кроме выдающей ok | Тяжёлых (≥ 1 % ответов с флипом), кроме выдающей ok | Ср. ложное «принято» на ответах с флипом | Ячеек с ложным «отклонено» | Не доходят до выхода |",
                  "|---|---:|---|---:|---:|---:|---:|---:|---:|"]
        titles = {k: t for k, t, _ in DESIGNS}
        for r in sorted(rows, key=lambda r: [d[0] for d in DESIGNS].index(r["design"])):
            for mode in MODES:
                s = r["modes"][mode]
                lines.append(f"| {titles[r['design']]} | {s['sites']} | {names[mode]} | {s['dangerous']} ({_pct(s['dangerous'], s['sites'])}) | "
                             f"{s['dangerous_excl_ok']} ({_pct(s['dangerous_excl_ok'], s['sites'])}) | "
                             f"{s['serious_excl_ok']} ({_pct(s['serious_excl_ok'], s['sites'])}) | {_prob(s['mean_fa_flip'])} | "
                             f"{s['nuisance']} ({_pct(s['nuisance'], s['sites'])}) | {s['silent']} ({_pct(s['silent'], s['sites'])}) |")
        lines.append("")
    lines += ["## Контроли", "",
              "| Проверка | Нетлист | Исправная схема против эталона (расхождений) | ok залип в 1: ложных «принято» / неверных строк | Движок против полного пересчёта (неисправностей, расхождений) |",
              "|---|---|---:|---:|---:|"]
    titles = {k: t for k, t, _ in DESIGNS}
    for r in data["results"]:
        c = r["controls"]
        stuck = f"{c['ok_stuck1_false_accepts']} / {c['ok_stuck1_expected']}" if "ok_stuck1_false_accepts" in c else "—"
        lines.append(f"| {titles[r['design']]} | {r['kind']} | {c['fault_free_mismatches']} | {stuck} | {c['self_check']['checked']}, {c['self_check']['mismatches']} |")
    lines += ["", "## Не измерено", "",
              "- Неисправности входных линий (n, answer, spf): они общие для обоих путей, ни один вариант их не отличает.",
              "- Двойные неисправности, неисправности по задержке, метастабильность.",
              "- Неисправности вычислителя, который выдаёт ответ: проверяется только сама проверка.",
              "- Одна цепочка синтеза и одна ПЛИС (iCE40); векторы — один набор Ф1, зерно указано выше.", ""]
    if FINDINGS.exists():
        lines += ["## Выводы", "", FINDINGS.read_text(encoding="utf-8").strip(), ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--kinds", default="ice40,gates")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--sample", type=int, default=40, help="ячеек для самопроверки движка полным пересчётом")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--no-write", action="store_true", help="только печать (например, проверка устойчивости к другому зерну)")
    args = ap.parse_args(argv)
    if args.report_only:
        report(json.loads(DATA.read_text(encoding="utf-8")))
        print(f"отчёт: {REPORT}")
        return
    inputs, expected, note = center_check32(random.Random(f"{args.seed}/center_check32"))
    masks = categories(expected["ok"])
    data = {"meta": {"seed": args.seed, "vectors": len(expected["ok"]), "note": note, "right": masks["right"].bit_count(),
                     "wrong": masks["wrong"].bit_count(), "flip": masks["flip"].bit_count()}, "results": []}
    rng = random.Random(f"{args.seed}/self-check")
    for kind in [k for k in args.kinds.split(",") if k]:
        for key, _, stem in DESIGNS:
            data["results"].append(run_design(key, stem, kind, inputs, masks, expected["ok"], rng, args.sample))
            if not args.no_write:
                DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    if not args.no_write:
        report(data)
        print(f"отчёт: {REPORT}")


if __name__ == "__main__":
    main()
