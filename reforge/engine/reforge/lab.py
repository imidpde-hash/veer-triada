"""Runs ../lab: complete proof, fuzzing and timing of the unchanged core. Offline containers only."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "out" / "lab"
RUST = "veer-trace-hybrid:dev"
PYTHON = "python:3.12-slim"


def _container(image, mounts, command, timeout):
    args = ["docker", "run", "--rm", "--pull=never", "--network", "none"]
    for source, target, writable in mounts:
        args += ["--mount", f"type=bind,src={source},dst={target}" + ("" if writable else ",readonly")]
    done = subprocess.run([*args, image, *command], capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    lines = done.stdout.strip().splitlines()
    if done.returncode and not (lines and lines[-1].startswith("{")):
        raise ValueError("container failed:\n" + (done.stdout + done.stderr)[-2000:])
    return lines[-1] if lines else ""


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    _container(RUST, [(ROOT / "lab", "/src/lab", False), (ROOT / "hybrid", "/src/hybrid", False), (OUT, "/out", True)],
               ["sh", "-c", "cp -r /src/lab /src/hybrid /tmp/ && cd /tmp/lab && "
                "cargo clippy --release --offline --locked -- -D warnings && "
                "cargo build --release --offline --locked && cp target/release/reforge-lab /out/"], 300)


def _program(*args, timeout=180):
    built = OUT / "reforge-lab"
    sources = [*(ROOT / "lab").rglob("*.rs"), *(ROOT / "hybrid" / "src").rglob("*.rs")]
    if not built.is_file() or built.stat().st_mtime < max(p.stat().st_mtime for p in sources):
        build()
    return json.loads(_container(RUST, [(OUT, "/lab", False)], ["/lab/reforge-lab", *map(str, args)], timeout))


def prove():
    return _program("prove")


def fuzz(seconds=20, seed=1):
    return _program("fuzz", seconds, seed, timeout=seconds + 60)


def speed():
    return _program("speed")


def cross(seconds=30, seed=1):
    mounts = [(ROOT / "hybrid", "/kit", False), (ROOT / "lab", "/lab", False)]
    return json.loads(_container(PYTHON, mounts, ["python", "-B", "/lab/cross_fuzz.py", str(seconds), str(seed)],
                                 seconds + 120))
