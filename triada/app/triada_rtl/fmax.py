"""Частота (Fmax) блоков «Триады» и двоичных баз на iCE40 HX8K через nextpnr-ice40 (задача 006).

Каждый комбинационный блок оборачивается в регистры на входе и выходе (общий такт, без сброса), чтобы
путь регистр — логика — регистр давал частоту. Обёртка синтезируется той же цепочкой Yosys, что в Ф1
(synth.synthesize), затем yowasp-nextpnr-ice40 размещает и трассирует схему для HX8K (ct256) при целевой
частоте 200 МГц с несколькими зёрнами; берётся частота после трассировки («Max frequency for clock»).
Запуск — в песочнице проекта, как Yosys (toolchain.py): видна только папка build, сети нет.

Это оценка по модели времени nextpnr, не замер на плате. Блоки, которые не помещаются в HX8K или на которых
nextpnr падает, отмечаются отдельно, без оценки.

Запуск: cd app && ..\\.venv\\Scripts\\python -m triada_rtl.fmax [--only ключ,ключ] [--seeds 1,2,3] [--jobs 3]
Результаты копятся в artifacts/fmax.json, отчёт artifacts/fmax.md пересобирается из него.
"""

import argparse
import json
import platform
import re
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from amaranth.hdl import ClockDomain, ClockSignal, Module, Signal
from amaranth.lib import wiring
from amaranth.lib.wiring import In

from .bench import ITEMS
from .blocks import CenterCheck, Fold, FoldSieve, NFold, RingAdder, ToRNS
from .synth import synthesize, yosys_version
from .toolchain import BUILD, ROOT, run_nextpnr_raw

FMAX_RTL = ROOT / "artifacts" / "bench" / "fmax-rtl"
REPORT = ROOT / "artifacts" / "fmax.md"
DATA = ROOT / "artifacts" / "fmax.json"
FINDINGS = ROOT / "work" / "task-006" / "findings.md"
DEVICE = ["--hx8k", "--package", "ct256"]
TARGET_MHZ = 200
SEEDS = (1, 2, 3)
SKIP = {"base_fold_sieve32_formula": "синтез не удался в задаче 003 (ABC падает), размера нет"}
TRIADA = {
    "ring_adder32": lambda: RingAdder(32),
    "fold32_k16": lambda: Fold(32, 16),
    "nfold32_k16": lambda: NFold(32, 16),
    "to_rns32": lambda: ToRNS(32, 16),
    "fold_sieve32": lambda: FoldSieve(31, 32),
    "center_check32": lambda: CenterCheck(32, 16),
}
FMAX = re.compile(r"Max frequency for clock\s+'([^']*)':\s+([\d.]+) MHz \((PASS|FAIL) at ([\d.]+) MHz\)")
UTIL = re.compile(r"ICESTORM_LC:\s+(\d+)\s*/\s*(\d+)\s+(\d+)%")


class Registered(wiring.Component):
    """Блок с регистром на каждом входе и на каждом выходе: измеряется путь регистр — логика — регистр.

    Такт — явный порт clk: без порта домен, созданный внутри модуля, остаётся без источника, и Yosys
    выбрасывает все регистры вместе с логикой.
    """

    def __init__(self, inner):
        self.inner = inner
        members = {"clk": In(1)}
        for name, member in inner.signature.members.items():
            members[name] = In(member.shape) if member.flow == In else wiring.Out(member.shape)
        super().__init__(members)

    def elaborate(self, platform):
        m = Module()
        m.domains.sync = ClockDomain(reset_less=True)
        m.d.comb += ClockSignal("sync").eq(self.clk)
        m.submodules.inner = self.inner
        for name, member in self.inner.signature.members.items():
            outer, inner = getattr(self, name), getattr(self.inner, name)
            if member.flow == In:
                reg = Signal(member.shape, name=f"{name}_q")
                m.d.sync += reg.eq(outer)
                m.d.comb += inner.eq(reg)
            else:
                m.d.sync += outer.eq(inner)
        return m


def parse_log(text):
    """Частота после трассировки и занятость: берутся последние совпадения в журнале nextpnr."""
    res = {}
    found = FMAX.findall(text)
    if found:
        clock, mhz, verdict, target = found[-1]
        res.update(fmax=float(mhz), clock=clock, target_met=verdict == "PASS")
    util = UTIL.findall(text)
    if util:
        used, total, _ = util[-1]
        res.update(lc_used=int(used), lc_total=int(total))
    return res


def designs(only=None):
    """[(ключ, метка, текст, имя обёртки, фабрика блока)] — блок «Триады» и его базы из задачи 003."""
    out = []
    for key, title, bases in ITEMS:
        if only and key not in only:
            continue
        out.append((key, "Триада", f"{title} (блок Ф1)", f"fmax_{key}", TRIADA[key]))
        for tag, text, stem, make, _case, _sat in bases:
            if stem not in SKIP:
                out.append((key, tag, text, f"fmax_{stem}", make))
    return out


def run_pnr(stem, seed, timeout):
    args = [*DEVICE, "--json", f"/work/{stem}.ice40.json", "--freq", str(TARGET_MHZ), "--seed", str(seed),
            "--timing-allow-fail", "--log", f"/work/{stem}.s{seed}.pnr.log"]
    t0 = time.perf_counter()
    try:
        code, out, err = run_nextpnr_raw(args, timeout)
    except TimeoutError:
        return {"status": "timeout", "seconds": round(time.perf_counter() - t0, 1)}
    res = parse_log(out + "\n" + err)
    if code != 0 or "fmax" not in res:
        lines = [ln.strip() for ln in (out + "\n" + err).splitlines() if re.match(r"\s*(ERROR|Error|FATAL)\b", ln)]
        res.update(status="error", detail=(lines[-1] if lines else f"код выхода {code}, частота в журнале не найдена")[:300])
    else:
        res["status"] = "ok"
    res["seconds"] = round(time.perf_counter() - t0, 1)
    return res


def load():
    return json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else {"designs": {}, "meta": {}}


def save(data):
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def _f(x):
    return f"{x:.1f}".replace(".", ",")


def report(data):
    meta = data["meta"]
    lines = [
        "# Частота блоков «Триады» и двоичных баз на iCE40 HX8K (задача 006)",
        "",
        f"- Дата: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Python {platform.python_version()}, {meta.get('yosys', '')}, nextpnr: {meta.get('nextpnr', '')}",
        f"- Устройство: iCE40 HX8K, корпус ct256; целевая частота {TARGET_MHZ} МГц; зёрна {meta.get('seeds')}; запусков одновременно {meta.get('jobs')}.",
        "- Команда: `cd app && ..\\.venv\\Scripts\\python -m triada_rtl.fmax`",
        "- Каждый блок обёрнут регистрами на входах и выходах (общий такт, без сброса); измеряется путь регистр — логика — регистр. "
        "Синтез — та же цепочка, что в Ф1; базы — из задачи 003.",
        "- **Это оценка по модели времени nextpnr, не замер на плате.** У реальной микросхемы частота зависит от экземпляра, температуры и напряжения.",
        "- Число LUT4 в обёртке может быть меньше, чем у автономного блока в замерах задачи 003: триггер iCE40 умеет синхронный сброс, и Yosys прячет в него завершающее "
        "«если все единицы — ноль» (кольцевой сумматор 76 LUT4 вместо 108, FOLD 39 вместо 54). Это слегка помогает блокам «Триады» с таким завершением.",
        "- Сито не помещается в самую большую iCE40 (HX8K, 7 680 ячеек): nextpnr не размещает ни блок «Триады», ни базу B2. Частота сита не измерена.",
        "",
    ]
    controls = meta.get("controls", {})
    if controls:
        d = controls.get("determinism")
        if d:
            lines.append(f"- Контроль детерминизма: `{d['stem']}`, зерно 1, два запуска: {_f(d['first'])} и {_f(d['again'])} МГц — "
                         + ("совпали." if d["same"] else "**не совпали**."))
        lines.append("")
    for key, title, _bases in ITEMS:
        rows = [(stem, e) for stem, e in data["designs"].items() if e["key"] == key]
        if not rows:
            continue
        lines += [f"## {title}", "",
                  "| Схема | LUT4 | Триггеров | Занято LC | Fmax по зёрнам, МГц | Медиана, МГц | Fmax к «Триаде» (больше 1 — быстрее «Триады») | Цель 200 МГц достигнута |",
                  "|---|---:|---:|---:|---|---:|---:|---|"]
        order = {"Триада": 0}
        rows.sort(key=lambda r: (order.get(r[1]["tag"], 1), r[0]))
        triada_median = None
        rendered = []
        for stem, e in rows:
            runs = e.get("runs", {})
            ok = {s: r for s, r in runs.items() if r.get("status") == "ok"}
            vals = [ok[s]["fmax"] for s in sorted(ok)]
            median = statistics.median(vals) if vals else None
            if e["tag"] == "Триада":
                triada_median = median
            rendered.append((stem, e, runs, ok, vals, median))
        for stem, e, runs, ok, vals, median in rendered:
            label = e["text"] if e["tag"] == "Триада" else f"{e['tag']}: {e['text']}"
            if e.get("synth") != "ok":
                lines.append(f"| {label} | синтез не удался: {e.get('detail', '')[:80]} | | | | | | |")
                continue
            per_seed = ", ".join(f"{s}: " + (_f(runs[s]["fmax"]) if runs[s].get("status") == "ok" else
                                             {"timeout": "время", "error": "не поместилась/ошибка"}.get(runs[s].get("status"), "?"))
                                 for s in sorted(runs))
            used = [r["lc_used"] for r in ok.values() if "lc_used" in r]
            total = next((r["lc_total"] for r in ok.values() if "lc_total" in r), None)
            util = f"{used[0]} из {total}" if used and total else "—"
            ratio = f"×{median / triada_median:.2f}".replace(".", ",") if median and triada_median else "—"
            met = ", ".join(sorted({"да" if r.get("target_met") else "нет" for r in ok.values()})) if ok else "—"
            lines.append(f"| {label} | {e.get('lut4', '')} | {e.get('ff', '')} | {util} | {per_seed} | {_f(median) if median else '—'} | {ratio} | {met} |")
        lines.append("")
    lines += ["## Не измерено", "",
              "- Реальная микросхема и плата: частота на плате и задержка «импульс → ответ» — Ф2.",
              "- Другие семейства ПЛИС (ECP5, Artix, Cyclone): числа и соотношение будут иными.",
              "- Потребление энергии.",
              "- Входные и выходные регистры добавляют задержку входа и выхода; здесь учтён только путь регистр — логика — регистр.", ""]
    if FINDINGS.exists():
        lines += ["## Выводы", "", FINDINGS.read_text(encoding="utf-8").strip(), ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--seeds", default=",".join(map(str, SEEDS)))
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--no-synth", action="store_true", help="не пересинтезировать, если нетлисты уже есть")
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args(argv)
    data = load()
    if args.report_only:
        report(data)
        print(f"отчёт: {REPORT}")
        return
    seeds = [int(s) for s in args.seeds.split(",") if s]
    only = {k for k in args.only.split(",") if k}
    chosen = designs(only or None)
    lock = threading.Lock()
    print("nextpnr:", end=" ", flush=True)
    code, out, err = run_nextpnr_raw(["--version"], args.timeout)
    version = (out + err).strip().splitlines()[0] if (out + err).strip() else f"код {code}"
    print(version, flush=True)
    data["meta"].update(yosys=yosys_version(), nextpnr=version, seeds=seeds, jobs=args.jobs, target_mhz=TARGET_MHZ)

    for key, tag, text, stem, make in chosen:
        entry = data["designs"].setdefault(stem, {})
        entry.update(key=key, tag=tag, text=text)
        if args.no_synth and (BUILD / f"{stem}.ice40.json").exists() and entry.get("synth") == "ok":
            continue
        try:
            res = synthesize(stem, Registered(make()), FMAX_RTL, args.timeout)
        except (TimeoutError, RuntimeError) as exc:
            entry.update(synth="error", detail=str(exc)[-200:].replace("\n", " "))
            print(f"[{stem}] синтез не удался: {entry['detail'][:120]}", flush=True)
            continue
        ff = sum(v for k, v in res["ice40_other"].items() if k.startswith("SB_DFF"))
        entry.update(synth="ok", lut4=res["ice40_lut4"], carry=res["ice40_carry"], ff=ff, runs={})
        print(f"[{stem}] синтез: LUT4 {res['ice40_lut4']}, перенос {res['ice40_carry']}, триггеров {ff}", flush=True)
        save(data)

    def job(stem, seed):
        r = run_pnr(stem, seed, args.timeout)
        with lock:
            data["designs"][stem].setdefault("runs", {})[str(seed)] = r
            save(data)
        print(f"[{stem}] зерно {seed}: {r}", flush=True)
        return r

    todo = [(stem, s) for _k, _t, _x, stem, _m in chosen if data["designs"][stem].get("synth") == "ok" for s in seeds]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(lambda a: job(*a), todo))

    first = next((stem for _k, _t, _x, stem, _m in chosen if data["designs"][stem].get("synth") == "ok"), None)
    if first and data["designs"][first]["runs"].get("1", {}).get("status") == "ok":
        again = run_pnr(first, 1, args.timeout)
        if again.get("status") == "ok":
            data["meta"].setdefault("controls", {})["determinism"] = {
                "stem": first, "first": data["designs"][first]["runs"]["1"]["fmax"], "again": again["fmax"],
                "same": again["fmax"] == data["designs"][first]["runs"]["1"]["fmax"]}
    save(data)
    report(data)
    print(f"отчёт: {REPORT}")


if __name__ == "__main__":
    main()
