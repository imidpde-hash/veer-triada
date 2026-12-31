"""Three questions, three experiments.

  python -m netlogic.experiment            (from labs/netlist, RTL environment needed)

1. rebuild: netlist -> black-box cells -> formulas -> Verilog -> SAT proof against the original.
2. guard:   the same recovery with an injected arithmetic fault, with and without Triada.
3. probes:  how many questions a cell needs when VEER chooses them (honest baselines included).
"""

import argparse
import json
import re
import time
from statistics import mean

from bridge import Fault
from triada_rtl.formal import prove_text
from triada_rtl.toolchain import BUILD, run_yosys

from . import REPO
from .device import BlackBox
from .netlist import load, lut_cells, rebuild
from .recover import probe_order, recover_cell

BLOCKS = ("ring_adder32", "negator32", "rotator32", "ctz32", "fold32_k16", "nfold32_k16", "to_rns32")
RTL = REPO / "triada" / "artifacts" / "rtl"
OUT = REPO / "labs" / "netlist"


def synthesize(name):
    source = (RTL / f"{name}.v").read_text(encoding="utf-8")
    (BUILD / f"rf_{name}.v").write_text(source, encoding="utf-8", newline="\n")
    run_yosys(f"read_verilog /work/rf_{name}.v; synth_ice40 -top {name}; "
              f"write_json /work/rf_{name}.json")
    return source, load(BUILD / f"rf_{name}.json", name)


def prove(name, original, recovered, stem):
    (BUILD / f"{stem}.v").write_text(recovered, encoding="utf-8", newline="\n")
    spec = re.sub(rf"\bmodule {name}\b", "module spec", original, count=1)
    return prove_text(name, spec, 1200, stem=stem)


def run_rebuild(blocks, cache):
    rows, modules = {}, {}
    (OUT / "recovered").mkdir(exist_ok=True)
    for name in blocks:
        start = time.perf_counter()
        original, module = synthesize(name)
        modules[name] = module
        text, stats = rebuild(module, name, cache=cache)
        proof = prove(name, original, text, f"rfx_{name}")
        broken, _ = rebuild(module, name, sabotage=0, cache=cache)
        control = prove(name, original, broken, f"rfc_{name}")
        (OUT / "recovered" / f"{name}.v").write_text(text, encoding="utf-8", newline="\n")
        rows[name] = dict(stats, proof=proof["status"], proofs=proof["proofs"], control=control["status"])
        print(name, rows[name], f"{time.perf_counter() - start:.1f} s", flush=True)
    return rows, modules


def distinct_cells(modules):
    found = {}
    for name, module in modules.items():
        for _, truth, inputs, _ in lut_cells(module):
            constants = tuple(None if type(n) is int else int(n == "1") for n in inputs)
            found.setdefault((truth, constants), name)
    return sorted(found, key=lambda key: (key[0], str(key[1])))


def run_guard(cells):
    short = dict(ticks=12, polish=12, restarts=1)  # one swarm, fixed length: states are comparable
    total = {m: {"runs": 0, "alarms": 0, "sameTrajectory": 0, "sameLaw": 0} for m in ("three", "triada")}
    for i, (truth, constants) in enumerate(cells):
        for mode in total:
            clean = recover_cell(BlackBox(truth, constants), 1000 + i, mode=mode, **short)
            for channel in range(3 if mode == "three" else 4):
                fault = Fault(1, i % 64, channel)
                hurt = recover_cell(BlackBox(truth, constants), 1000 + i, mode=mode, fault=fault, **short)
                total[mode]["runs"] += 1
                total[mode]["alarms"] += hurt["alarms"] > 0
                total[mode]["sameTrajectory"] += hurt["state"] == clean["state"]
                total[mode]["sameLaw"] += hurt["program"] == clean["program"]
    return total


def run_probes(cells):
    full = [(t, c) for t, c in cells if c == (None,) * 4]
    result = {"cells": len(full), "rowsPerCell": 16}
    for strategy in ("veer-active", "veer-random", "library-random"):
        counts = []
        for i, (truth, constants) in enumerate(full):
            rows = {r: truth >> r & 1 for r in range(16)}
            for seed in (1, 42, 2026):
                counts.append(probe_order(BlackBox(truth, constants), rows, strategy, seed * 1000 + i))
        result[strategy] = {"runs": len(counts), "meanQuestions": f"{mean(counts):.2f}",
                            "max": max(counts), "saved": f"{1 - mean(counts) / 16:.1%}"}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blocks", nargs="*", default=list(BLOCKS))
    parser.add_argument("--out", default=str(OUT / "results.json"))
    args = parser.parse_args()
    cache = {}
    rebuilt, modules = run_rebuild(args.blocks, cache)
    cells = distinct_cells(modules)
    recovered = [cache[key] for key in cells]
    result = {"rebuild": rebuilt, "distinctCells": len(cells),
              "exactFormula": sum(bool(r["program"]) for r in recovered),
              "exactInLibrary": sum(r["library_exact"] for r in recovered),
              "maxSwarms": max(r["swarms"] for r in recovered),
              "guard": run_guard(cells), "probes": run_probes(cells)}
    print(json.dumps({k: v for k, v in result.items() if k != "rebuild"}, indent=2))
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(result, indent=2) + "\n")
    good = all(r["proof"] == "proved" and r["control"] == "fail" for r in rebuilt.values())
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
