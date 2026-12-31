"""Run release checks locally using just Python 3.11+ (Node adds a JS syntax check)."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REFERENCE = "5c055227da7964565fff77b3a88d90ba9387b72978c9e80cd67a5ceb415f2625"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_files(root):
    if sha(root / "veer_mini.py") != REFERENCE:
        raise ValueError("The reference script changed")
    manifest = root / "SHA256SUMS.json"
    if manifest.exists():
        paths = json.loads(manifest.read_text(encoding="utf-8"))
        for name, checksum in paths.items():
            f = (root / name).resolve()
            if not f.is_relative_to(root) or not f.is_file() or sha(f) != checksum:
                raise ValueError(f"Unexpected release content: {name}")
    return True


def test_task(root=ROOT, full=False):
    env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
        "PYTHONHASHSEED": "171",
    }

    def execute(args):
        subprocess.run(args, cwd=root, env=env, check=True)

    verify_files(root)
    if shutil.which("node"):
        execute(["node", "--check", "web/app.js"])
    execute([sys.executable, "-B", "-m", "unittest", "discover"])
    for report in sorted((root / "examples").glob("*.json")):
        execute([sys.executable, "-B", "-m", "veer", "verify", str(report)])
    if full:
        with tempfile.TemporaryDirectory(prefix="veer-bench-") as tmp:
            execute([sys.executable, "-B", "-m", "veer", "bench", "--output", tmp])
            execute([sys.executable, "-B", "-m", "veer.research", "--output", tmp])
            for name in (
                "mini.csv",
                "blind.csv",
                "holdout.csv",
                "summary.json",
                "control.csv",
                "control.json",
            ):
                if (Path(tmp) / name).read_bytes() != (
                    root / "reports" / name
                ).read_bytes():
                    raise RuntimeError(f"Benchmark differs: {name}")
    print(f"test_task PASSED | {root}", flush=True)


if __name__ == "__main__":
    test_task(full="--full" in sys.argv)
