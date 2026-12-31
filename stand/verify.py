"""Run offline repetitions without overwriting the published results."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import integration
import sensors
import stress
import study
import wide
from study import ROOT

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


def sums():
    manifest = ROOT / "SHA256SUMS.json"
    if manifest.exists():
        for name, value in json.loads(manifest.read_bytes()).items():
            f = (ROOT / name).resolve()
            if (
                not f.is_relative_to(ROOT)
                or hashlib.sha256(f.read_bytes()).hexdigest() != value
            ):
                raise ValueError(f"Different file: {name}")


def verify(full=False):
    sums()
    if shutil.which("node"):
        subprocess.run(["node", "--check", "ui/app.js"], cwd=ROOT, check=True)
    subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover"], cwd=ROOT, check=True
    )
    if full:
        with tempfile.TemporaryDirectory(prefix="veer-recheck-") as tmp:
            out = Path(tmp)
            for m in (study, integration, sensors, stress, wide):
                print("Replaying", m.__name__, flush=True)
                m.run(out)
            for name in OUTPUTS:
                if (out / name).read_bytes() != (ROOT / "results" / name).read_bytes():
                    raise RuntimeError(f"Different result: {name}")
            print("MATCH: 10/10 deterministic files")
    print("VEER 1.5 verification passed", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--full", action="store_true")
    verify(p.parse_args().full)
