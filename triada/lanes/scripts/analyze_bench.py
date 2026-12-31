"""Parse TriadaBench CSV results from both PCs and draw throughput charts (DE and RU)."""
import csv
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path(sys.argv[1])
OUT = Path(sys.argv[2])
MACHINES = {
    "GAMING-PC": {"file": "results_GAMING-PC.csv", "theory": 48.0,
                         "de": "Spiele-PC: i9-12900KF, DDR4-3000, 2 Kanäle",
                         "ru": "Игровой ПК: i9-12900KF, DDR4-3000, 2 канала"},
    "NUCBOX_M8": {"file": "results_NUCBOX_M8.csv", "theory": 102.4,
                   "de": "NucBox M8: Ryzen 5 PRO 6650H, LPDDR5-6400, 128 bit",
                   "ru": "NucBox M8: Ryzen 5 PRO 6650H, LPDDR5-6400, 128 бит"},
}
BIG_N = 134217728


def load(path):
    tests, perf = None, []
    for row in csv.reader(open(path)):
        if not row or row[0].startswith("#"):
            continue
        if row[0] == "tests":
            tests = dict(zip(row[0::2], row[1::2]))
        elif row[0] == "perf" and row[1] != "variant":
            perf.append({"variant": row[1], "k": int(row[2]), "n": int(row[3]),
                         "median_ms": float(row[5]), "best_ms": float(row[6]),
                         "gbs": float(row[7]), "gbs_best": float(row[8]),
                         "result": row[9], "ok": row[10] == "1"})
    return tests, perf


summary = {}
for name, meta in MACHINES.items():
    tests, perf = load(BASE / meta["file"])
    big = [p for p in perf if p["n"] == BIG_N]
    small = [p for p in perf if p["n"] == 1000000]
    get = lambda v, k, rows=big: next(p for p in rows if p["variant"] == v and p["k"] == k)
    eights = [p for p in big if p["variant"].startswith("EIGHTS_") and p["variant"] != "EIGHTS_CHECKED"]
    best_e = max(eights, key=lambda p: p["gbs"])
    kmax = max(p["k"] for p in big)
    chk1, chkk = get("EIGHTS_CHECKED", 1), get("EIGHTS_CHECKED", kmax)
    same_k = max((p for p in eights if p["k"] == kmax), key=lambda p: p["gbs"])
    tree_k = get("TREE", kmax)
    e1 = get("EIGHTS_STATIC", 1)
    summary[name] = {
        "tests": tests, "all_ok": all(p["ok"] for p in perf),
        "results_identical_per_size": sorted({(p["n"], p["result"]) for p in perf}),
        "ring_eac": get("RING_EAC", 1)["gbs"], "ring_lazy": get("RING_LAZY", 1)["gbs"],
        "ring_4": get("RING_4", 1)["gbs"],
        "eights_best": best_e["gbs"], "eights_best_k": best_e["k"], "eights_best_variant": best_e["variant"],
        "eights_best_gbs_best": max(p["gbs_best"] for p in eights),
        "theory": meta["theory"], "share_of_theory": best_e["gbs"] / meta["theory"],
        "checked_1_time_ratio": chk1["median_ms"] / e1["median_ms"],
        "checked_k_time_ratio": chkk["median_ms"] / same_k["median_ms"],
        "checked_k": chkk["gbs"], "kmax": kmax,
        "tree_k": tree_k["gbs"], "tree_slowdown": same_k["gbs"] / tree_k["gbs"],
        "lazy_vs_eac": get("RING_LAZY", 1)["gbs"] / get("RING_EAC", 1)["gbs"],
        "ring4_vs_eac": get("RING_4", 1)["gbs"] / get("RING_EAC", 1)["gbs"],
        "scaling_1_to_best": best_e["gbs"] / e1["gbs"],
        "cache_1M_best": max(p["gbs"] for p in small if p["variant"].startswith("EIGHTS_") and p["variant"] != "EIGHTS_CHECKED"),
    }
    summary[name]["perf_big"] = big

json.dump({k: {kk: vv for kk, vv in v.items() if kk != "perf_big"} for k, v in summary.items()},
          open(OUT / "summary.json", "w"), indent=2, default=str)

LABELS = {
    "de": {"title": "Summe von 134 Mio. 32-bit-Zahlen (512 MiB) mod 2^32-1, 1000/1000 Tests bestanden",
           "x": "Anzahl unabhängiger Akkumulatoren (Threads)", "y": "Durchsatz, GB/s",
           "theory": "theoretische Bandbreite", "static": "statisch (kennen sich nicht)",
           "dynamic": "dynamisch (ein gemeinsamer Zähler)",
           "bars": ["Ring, Faltung\njeder Schritt", "Ring, Faltung\nam Ende", "4 Akkus\nin 1 Kern",
                    "viele Akkus\n+ Sammler", "mit Selbst-\nprüfung", "Baum durch\nden Speicher"],
           "bar_title": "Varianten im Vergleich (512 MiB, Median)"},
    "ru": {"title": "Сумма 134 млн 32-битных чисел (512 МБ) по модулю 2^32-1, тестов пройдено 1000/1000",
           "x": "Число независимых «восьмёрок» (потоков)", "y": "Скорость, ГБ/с",
           "theory": "теоретический предел памяти", "static": "статично (не знают друг о друге)",
           "dynamic": "динамично (один общий счётчик)",
           "bars": ["Кольцо, свёртка\nкаждый шаг", "Кольцо, свёртка\nв конце", "4 накопителя\nв 1 ядре",
                    "Много восьмёрок\n+ сборщик", "С само-\nпроверкой", "Дерево через\nпамять"],
           "bar_title": "Варианты рядом (512 МБ, медиана)"},
}
COLORS = {"GAMING-PC": "#2F6FB0", "NUCBOX_M8": "#D9822B"}

for lang, L in LABELS.items():
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2), gridspec_kw={"width_ratios": [1.15, 1]})
    ax = axes[0]
    for name, meta in MACHINES.items():
        big = summary[name]["perf_big"]
        for var, style, lab in (("EIGHTS_STATIC", "--", L["static"]), ("EIGHTS_DYNAMIC", "-", L["dynamic"])):
            pts = sorted((p["k"], p["gbs"]) for p in big if p["variant"] == var)
            ax.plot([p[0] for p in pts], [p[1] for p in pts], style, marker="o", ms=4,
                    color=COLORS[name], label=f"{meta[lang].split(':')[0]}: {lab}")
        ax.axhline(meta["theory"], color=COLORS[name], lw=0.8, ls=":")
        ax.text(1.05, meta["theory"] + 1.5, f"{meta[lang].split(':')[0]}: {L['theory']} {meta['theory']:.1f}",
                color=COLORS[name], fontsize=8)
    ax.set_xscale("log", base=2)
    ax.set_xticks([1, 2, 4, 6, 8, 12, 16, 24])
    ax.get_xaxis().set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax.set_xlabel(L["x"]); ax.set_ylabel(L["y"]); ax.set_ylim(0, 110)
    ax.grid(alpha=0.3); ax.legend(fontsize=7.5, loc="lower right")
    ax.set_title(L["title"], fontsize=9.5)

    ax = axes[1]
    import numpy as np
    xs = np.arange(6); w = 0.38
    for i, (name, meta) in enumerate(MACHINES.items()):
        s = summary[name]
        vals = [s["ring_eac"], s["ring_lazy"], s["ring_4"], s["eights_best"], s["checked_k"], s["tree_k"]]
        bars = ax.bar(xs + (i - 0.5) * w, vals, w, color=COLORS[name], label=meta[lang])
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.8, f"{v:.1f}", ha="center", fontsize=7.5)
    ax.set_xticks(xs); ax.set_xticklabels(L["bars"], fontsize=7.8)
    ax.set_ylabel(L["y"]); ax.set_title(L["bar_title"], fontsize=9.5)
    ax.legend(fontsize=7.5); ax.grid(axis="y", alpha=0.3); ax.set_ylim(0, 48)
    fig.tight_layout()
    fig.savefig(OUT / f"bench_chart_{lang}.png", dpi=170)
    plt.close(fig)

for name, s in summary.items():
    print(name, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()
                 if k not in ("perf_big", "results_identical_per_size")})
    print("  distinct results per size:", s["results_identical_per_size"])
