"""Разбор (реверс) синтезированных нетлистов «Триады»: ресурсы и глубина логики по каждому блоку.

Источник — JSON-нетлисты Yosys, которые проверял Ф1 (iCE40: SB_LUT4, SB_CARRY, SB_DFF*; простые вентили), и
нетлисты последовательного ядра. Для каждого блока считается:
  - ресурсы: LUT4, переносы, триггеры (iCE40), число простых вентилей;
  - самый длинный путь в уровнях LUT4 (L) и в звеньях цепочки переноса (C), а также пути, где сумма
    L + r·C наибольшая при r = 0,1; 0,25; 0,5 (r — отношение задержки переноса к задержке LUT, неизвестно
    без документации: поэтому путь даётся для нескольких r, а не одно число);
  - глубина в простых вентилях (все вентили — одна ступень).
Пути идут от входов и выходов триггеров до выходов и входов триггеров. Наносекунды здесь не считаются:
для них нужны задержки LUT4 и переноса из документации iCE40.

Запуск из app: python netlist_re.py. Результат: emulator/src/data/netlistParams.json, artifacts/netlist-re-report.md.
"""

import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
F1_BUILD = Path(__file__).resolve().parent / "build"  # нетлисты, которые проверял Ф1 (только чтение)
CORE_BUILD = ROOT / "build"
OUT = ROOT / "emulator" / "src" / "data" / "netlistParams.json"
REPORT = ROOT / "artifacts" / "netlist-re-report.md"
BLOCKS = [
    ("ring_adder32", "Кольцевой сумматор 32 бита, гашение «−0»", F1_BUILD),
    ("negator32", "Минус (инверсия всех битов)", F1_BUILD),
    ("rotator32", "Поворот = умножение на 2^k", F1_BUILD),
    ("ctz32", "Число нулей в конце слова", F1_BUILD),
    ("fold32_k16", "FOLD: x mod 65535", F1_BUILD),
    ("nfold32_k16", "NFOLD: x mod 65537", F1_BUILD),
    ("to_rns32", "Перевод в 4 канала RNS", F1_BUILD),
    ("fold_sieve32", "FOLD-сито, 47 простых", F1_BUILD),
    ("center_check32", "Центр сверки (умножитель 32×32 и 4 канала)", F1_BUILD),
    ("triada_core_kilburn", "Последовательное ядро, программа Килберна", CORE_BUILD),
    ("triada_core_figure8", "Последовательное ядро, программа «восьмёрка»", CORE_BUILD),
    ("triada_core_allops", "Последовательное ядро, все 11 команд", CORE_BUILD),
]
RATIOS = (0.1, 0.25, 0.5)
FF_DATA_PINS = ("D", "E", "R", "S")


def _module(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    mods = data["modules"]
    top = [n for n, m in mods.items() if int(m.get("attributes", {}).get("top", "0"), 2)]
    return mods[top[0]] if top else next(iter(mods.values()))


def _graph(module):
    """-> (ячейки: список (тип, входы, выход)), множество выходов модуля, входы триггеров (стоки)."""
    cells, sinks, ffs = [], set(), 0
    for cell in module["cells"].values():
        kind, conns = cell["type"], cell["connections"]
        if kind.startswith("SB_DFF") or "DFF" in kind:
            ffs += 1
            for pin in FF_DATA_PINS:
                for net in conns.get(pin, []):
                    if isinstance(net, int):
                        sinks.add(net)
            continue  # выход Q — источник (время прихода 0)
        if kind == "SB_LUT4":
            ins, outs = [conns[p][0] for p in ("I0", "I1", "I2", "I3") if p in conns], conns["O"]
        elif kind == "SB_CARRY":
            ins, outs = [conns[p][0] for p in ("I0", "I1", "CI")], conns["CO"]
        elif kind == "$scopeinfo":
            continue
        else:
            ins = [v[0] for p, v in conns.items() if p not in ("Y", "Q") and v]
            outs = conns.get("Y", [])
        cells.append((kind, [n for n in ins if isinstance(n, int)], outs[0]))
    outs = {b for p in module["ports"].values() if p["direction"] == "output" for b in p["bits"] if isinstance(b, int)}
    return cells, outs | sinks, ffs


def _order(cells):
    driver = {out: i for i, (_, _, out) in enumerate(cells)}
    seen, order = set(), []
    for start in range(len(cells)):
        stack = [(start, False)]
        while stack:
            i, done = stack.pop()
            if done:
                order.append(i)
                continue
            if i in seen:
                continue
            seen.add(i)
            stack.append((i, True))
            stack += [(driver[n], False) for n in cells[i][1] if n in driver and driver[n] not in seen]
    return order, driver


def _longest(cells, order, driver, sinks, wl, wc):
    """Наибольшая сумма wl·L + wc·C по пути; -> (значение, L, C) на этом пути."""
    best = {}
    for i in order:
        kind, ins, out = cells[i]
        prev = max(((best[driver[n]] if n in driver else (0.0, 0, 0)) for n in ins), default=(0.0, 0, 0), key=lambda t: t[0])
        dl, dc = (1, 0) if kind == "SB_LUT4" else (0, 1) if kind == "SB_CARRY" else (1, 0)
        best[i] = (prev[0] + wl * dl + wc * dc, prev[1] + dl, prev[2] + dc)
    ends = [best[driver[n]] for n in sinks if n in driver]
    return max(ends, default=(0.0, 0, 0), key=lambda t: t[0])


def analyse(name, build):
    ice = build / f"{name}.ice40.json"
    gates = build / f"{name}.gates.json"
    mod = _module(ice)
    cells, sinks, ffs = _graph(mod)
    order, driver = _order(cells)
    kinds = {}
    for k, _, _ in cells:
        kinds[k] = kinds.get(k, 0) + 1
    res = {"lut4": kinds.get("SB_LUT4", 0), "carry": kinds.get("SB_CARRY", 0), "ff": ffs}
    _, lmax, _ = _longest(cells, order, driver, sinks, 1.0, 0.0)
    _, _, cmax = _longest(cells, order, driver, sinks, 0.0, 1.0)
    paths = {}
    for r in RATIOS:
        v, l, c = _longest(cells, order, driver, sinks, 1.0, r)
        paths[str(r)] = {"lut_levels": l, "carry_hops": c}
    gmod = _module(gates)
    gcells, gsinks, gffs = _graph(gmod)
    gorder, gdriver = _order(gcells)
    _, glevels, _ = _longest(gcells, gorder, gdriver, gsinks, 1.0, 0.0)
    return {
        "lut4": res["lut4"], "carry": res["carry"], "ff": res["ff"], "gates": len(gcells), "gate_levels": glevels,
        "lut_levels_max": lmax, "carry_chain_max": cmax, "critical_paths": paths,
        "netlist_sha256": hashlib.sha256(ice.read_bytes()).hexdigest()[:16],
        "verilog_sha256": hashlib.sha256((build / f"{name}.v").read_bytes()).hexdigest()[:16] if (build / f"{name}.v").exists() else None,
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.perf_counter()
    blocks = []
    for name, title, build in BLOCKS:
        r = analyse(name, build)
        r.update(name=name, title=title, source="Ф1 (проверен)" if build == F1_BUILD else "ядро (core_verify)")
        blocks.append(r)
        print(f"{name}: LUT4 {r['lut4']}, перенос {r['carry']}, триггеры {r['ff']}, вентили {r['gates']}; "
              f"путь: LUT {r['lut_levels_max']} уровней, перенос {r['carry_chain_max']} звеньев; при r=0,25: {r['critical_paths']['0.25']}", flush=True)
    data = {"generated": time.strftime("%Y-%m-%d %H:%M"), "method": __doc__.split("\n\n")[1].strip(),
            "ratios": list(RATIOS), "blocks": blocks,
            "delays": {"t_lut_ns": None, "t_carry_ns": None, "note": "не заданы: нужны значения из документации iCE40"}}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    lines = ["# Разбор нетлистов «Триады»: ресурсы и глубина логики", "",
             f"- Дата: {data['generated']}, время {time.perf_counter() - t0:.1f} с. Нетлисты Ф1 — те, что проверены в Ф1 "
             "(исходный Verilog совпадает с `artifacts/rtl/SHA256SUMS`); ядро — из `core_verify`.",
             "- L — уровни LUT4, C — звенья цепочки переноса на одном пути. Путь «при r» — где L + r·C наибольшее; "
             "r = t_перенос / t_LUT неизвестно без документации, поэтому дано три значения.",
             "- Наносекунды не считаются: задержки LUT4 и переноса — из документации iCE40, её здесь нет.", "",
             "| Блок | LUT4 | Перенос | Триггеры | Вентили | Уровней вентилей | L max | C max | Путь r=0,1 (L, C) | r=0,25 | r=0,5 |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for b in blocks:
        p = b["critical_paths"]
        lines.append(f"| `{b['name']}` — {b['title']} | {b['lut4']} | {b['carry']} | {b['ff']} | {b['gates']} | {b['gate_levels']} | "
                     f"{b['lut_levels_max']} | {b['carry_chain_max']} | {p['0.1']['lut_levels']}, {p['0.1']['carry_hops']} | "
                     f"{p['0.25']['lut_levels']}, {p['0.25']['carry_hops']} | {p['0.5']['lut_levels']}, {p['0.5']['carry_hops']} |")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Данные: {OUT}\nОтчёт: {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
