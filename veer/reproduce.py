"""Portable, answer-free replay using only the Python standard library."""

import argparse
import hashlib
import json
import platform
import sys
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import veer_mini
from veer import VERSION, bench, research
from veer.lab import experiment

ROOT = Path(__file__).resolve().parent
SOURCES = (
    "reproduce.py",
    "veer_mini.py",
    "veer/__init__.py",
    "veer/bench.py",
    "veer/engine.py",
    "veer/formula.py",
    "veer/lab.py",
    "veer/research.py",
)
OUTPUTS = (
    "mini.csv",
    "blind.csv",
    "holdout.csv",
    "summary.json",
    "control.csv",
    "control.json",
)


def hashes(folder, names):
    return {
        name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in names
    }


def package(path):
    with ZipFile(path, "x", ZIP_DEFLATED) as z:
        for name in SOURCES:
            z.writestr(name, (ROOT / name).read_bytes())
    print(path)


def replay(dest):
    if sys.version_info < (3, 11):  # noqa: UP036 - portable kit checks the target interpreter
        raise SystemExit("Python 3.11+ required")
    dest.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter()
    first = veer_mini.run(42, 7, verbose=False)["fingerprint"]
    if veer_mini.run(42, 7, verbose=False)["fingerprint"] != first:
        raise RuntimeError("Reference replay mismatch")
    parity = experiment(
        {"source": "parity", "mode": "extended", "world": 42, "tacts": 1}
    )
    bench.run(dest)
    metrics = research.run(dest)
    report = {
        "version": VERSION,
        "os": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "mini": first,
        "parity": parity["digest"],
        "control": metrics,
        "elapsedSeconds": round(time.perf_counter() - start, 3),
        "sources": hashes(ROOT, SOURCES),
        "outputs": hashes(dest, OUTPUTS),
    }
    (dest / "replay.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print("Computed", len(OUTPUTS), "outputs in", report["elapsedSeconds"], "seconds")


def compare(dest):
    report = json.loads((dest / "replay.json").read_text(encoding="utf-8"))
    if report["sources"] != hashes(ROOT, SOURCES) or report["version"] != VERSION:
        raise ValueError("Source differs")
    if report["outputs"] != hashes(dest, OUTPUTS):
        raise ValueError("Run differs from its manifest")
    for name in OUTPUTS:
        if (dest / name).read_bytes() != (ROOT / "reports" / name).read_bytes():
            raise ValueError(f"Different output: {name}")
    if report["mini"] != veer_mini.run(42, 7, verbose=False)["fingerprint"]:
        raise ValueError("Mini fingerprint differs")
    reference = experiment(
        {"source": "parity", "mode": "extended", "world": 42, "tacts": 1}
    )
    if report["parity"] != reference["digest"]:
        raise ValueError("Parity fingerprint differs")
    if report["control"] != json.loads(
        (dest / "control.json").read_text(encoding="utf-8")
    ):
        raise ValueError("Control summary differs")
    print("MATCH", dest, report["python"], len(OUTPUTS), "files, mini and parity")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("pack", "run", "compare"))
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    {"run": replay, "compare": compare, "pack": package}[args.action](args.target)
