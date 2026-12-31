"""Fill spec.json "examples" from REAL runs of original_cli.py.

Reads example_inputs.json (written by gen_cases.py), runs each input through
original_cli.py as a separate process, and writes [{input, output}, ...] into
spec.json. Also checks that every example input is one of the oracle cases and
that its output agrees with results.jsonl.

Run: PYTHONDONTWRITEBYTECODE=1 python build_examples.py
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(case):
    done = subprocess.run([sys.executable, str(HERE / "original_cli.py")], input=json.dumps(case),
                          capture_output=True, text=True, encoding="utf-8", timeout=10,
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def main():
    inputs = json.loads((HERE / "example_inputs.json").read_text("utf-8"))
    recorded = {}
    for line in (HERE / "results.jsonl").read_text("utf-8").splitlines():
        row = json.loads(line)
        recorded[json.dumps(row["input"])] = row.get("output")
    examples, missing, disagree = [], 0, 0
    for case in inputs:
        output = run(case)
        key = json.dumps(case)
        if key not in recorded:
            missing += 1
        elif recorded[key] != output:
            disagree += 1
        examples.append({"input": case, "output": output})
    spec_path = HERE / "spec.json"
    spec = json.loads(spec_path.read_text("utf-8"))
    spec["examples"] = examples
    spec_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False) + "\n", "utf-8")
    print(json.dumps({"examples": len(examples), "not_in_results": missing, "disagree_with_results": disagree,
                      "ok_true": sum(e["output"]["ok"] for e in examples)}))
    return 1 if missing or disagree else 0


if __name__ == "__main__":
    sys.exit(main())
