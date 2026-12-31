"""Black-box equivalence and first-divergence search.

compare() RUNS both commands. Use it only on programs you trust or inside a sandbox.
Each case is one JSON value on stdin; each program prints one JSON value on stdout.
"""
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor


def _run(argv, case, timeout):
    try:
        done = subprocess.run(argv, input=json.dumps(case), capture_output=True, text=True,
                              encoding="utf-8", timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as error:
        return {"error": type(error).__name__}
    if done.returncode:
        return {"error": f"exit {done.returncode}"}
    try:
        return {"value": json.loads(done.stdout)}
    except json.JSONDecodeError:
        return {"error": "output is not JSON"}


def compare(original, rebuilt, cases, timeout=10, workers=8):
    """A case passes only if both programs succeed with the same output.

    Cases run side by side; use workers=1 for programs that share files or ports.
    """
    with ThreadPoolExecutor(workers) as pool:
        left = pool.map(lambda case: _run(original, case, timeout), cases)
        right = pool.map(lambda case: _run(rebuilt, case, timeout), cases)
        answers = list(zip(left, right))
    failures = []
    for index, (case, (a, b)) in enumerate(zip(cases, answers)):
        if "error" in a or "error" in b or json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True):
            failures.append({"case": index, "input": case, "original": a, "rebuilt": b})
    return {"cases": len(cases), "failed": len(failures), "first": failures[0] if failures else None,
            "equivalent_on_cases": bool(cases) and not failures}


def first_divergence(left, right):
    """First step at which two recorded traces (lists of JSON values) differ, or None."""
    for step in range(max(len(left), len(right))):
        a = left[step] if step < len(left) else None
        b = right[step] if step < len(right) else None
        if json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True):
            keys = []
            if isinstance(a, dict) and isinstance(b, dict):
                keys = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k) or (k in a) != (k in b))
            return {"step": step, "keys": keys, "left": a, "right": b}
    return None
