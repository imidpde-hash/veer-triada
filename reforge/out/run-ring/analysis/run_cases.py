"""Run every line of cases.jsonl through original_cli.py as a separate process.

Checks: exit code 0, exactly one JSON object on stdout, no timeout (10 s).
Writes results.jsonl ({"input", "output", "ms"} per case) and prints a summary.

Run: PYTHONDONTWRITEBYTECODE=1 python run_cases.py
"""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE / "original_cli.py"
TIMEOUT = 10


def run(case):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    start = time.perf_counter()
    try:
        done = subprocess.run([sys.executable, str(CLI)], input=json.dumps(case), capture_output=True,
                              text=True, encoding="utf-8", timeout=TIMEOUT, env=env)
    except subprocess.TimeoutExpired:
        return {"input": case, "problem": "timeout"}
    ms = round((time.perf_counter() - start) * 1000)
    if done.returncode != 0:
        return {"input": case, "problem": f"exit {done.returncode}", "stderr": done.stderr[-500:]}
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    if len(lines) != 1:
        return {"input": case, "problem": "not exactly one output line", "stdout": done.stdout[-500:]}
    try:
        output = json.loads(lines[0])
    except json.JSONDecodeError:
        return {"input": case, "problem": "output is not JSON"}
    if not isinstance(output, dict) or output.get("ok") not in (True, False):
        return {"input": case, "problem": "bad reply shape", "output": output}
    if output["ok"] is False and output != {"ok": False}:
        return {"input": case, "problem": "failure reply has extra keys", "output": output}
    if output["ok"] is True and set(output) != {"ok", "result"}:
        return {"input": case, "problem": "success reply keys", "output": output}
    if done.stderr.strip():
        return {"input": case, "problem": "stderr not empty", "stderr": done.stderr[-500:]}
    return {"input": case, "output": output, "ms": ms}


def main():
    cases = [json.loads(line) for line in (HERE / "cases.jsonl").read_text("utf-8").splitlines() if line.strip()]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run, cases))
    (HERE / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in results), "utf-8")
    problems = [r for r in results if "problem" in r]
    ok_true = sum(1 for r in results if r.get("output", {}).get("ok") is True)
    ok_false = sum(1 for r in results if r.get("output") == {"ok": False})
    ops = sorted({c.get("op") for c in cases if isinstance(c, dict) and isinstance(c.get("op"), str)})
    print(json.dumps({
        "cases": len(cases), "ok_true": ok_true, "ok_false": ok_false, "problems": len(problems),
        "max_ms": max((r.get("ms", 0) for r in results), default=0),
        "ops_seen": ops, "first_problem": problems[0] if problems else None,
    }, indent=1))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
