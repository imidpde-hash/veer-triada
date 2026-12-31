"""Offline replay of the stand on another CPU without precomputed results."""

import argparse
import hashlib
import json
import platform
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import integration
import sensors
import stress
import study
import wide
from study import ROOT, dump

FILES = (
    "portable.py",
    "integration.py",
    "sensors.py",
    "stress.py",
    "study.py",
    "wide.py",
    "bridge.py",
    "veer_mini.py",
    "veer/bench.py",
    "veer/engine.py",
    "veer/formula.py",
    "veer/lab.py",
    "veer/research.py",
    "veer/__init__.py",
    "triada/rns.py",
    "triada/__init__.py",
    "data/occupancy.zip",
    "data/README.md",
)
OUTPUTS = (
    "transfer.csv",
    "drift.csv",
    "study.json",
    "injections.csv",
    "integration.json",
    "sensors.json",
    "stress.csv",
    "stress.json",
    "wide.csv",
    "wide.json",
)


def hashes(folder, names):
    return {f: hashlib.sha256((folder / f).read_bytes()).hexdigest() for f in names}


def pack(dest):
    with ZipFile(dest, "x", ZIP_DEFLATED) as z:
        for name in FILES:
            z.writestr(name, (ROOT / name).read_bytes())


def run(dest):
    dest.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter()
    for module in (study, integration, sensors, stress, wide):
        print(module.__name__, flush=True)
        module.run(dest)
    report = {
        "os": platform.system(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "elapsed": round(time.perf_counter() - start, 3),
        "inputs": hashes(ROOT, FILES),
        "outputs": hashes(dest, OUTPUTS),
    }
    dump(dest / "run.json", report)
    print("Completed", len(OUTPUTS), "files in", report["elapsed"], "seconds")


def compare(dest):
    r = json.loads((dest / "run.json").read_bytes())
    if r["inputs"] != hashes(ROOT, FILES) or r["outputs"] != hashes(dest, OUTPUTS):
        raise ValueError("Manifest mismatch")
    for f in OUTPUTS:
        if (dest / f).read_bytes() != (ROOT / "results" / f).read_bytes():
            raise ValueError("Different output: " + f)
    print("MATCH 10/10", r["os"], r["python"], r["machine"], r["elapsed"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("pack", "run", "compare"))
    p.add_argument("target", type=Path)
    args = p.parse_args()
    {"run": run, "pack": pack, "compare": compare}[args.action](args.target)
