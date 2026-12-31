"""Regression gate for saved outputs of run.py --states. Read-only."""

import argparse
import json
import sys
from pathlib import Path

from veer.engine import digest


def compare(reference, candidate):
    for obj in [reference, candidate]:
        meta = obj["input"]
        if type(meta["seed"]) is not int or len(meta["observations_sha256"]) != 64:
            raise ValueError("Invalid input identity")
        states = obj["states"]
        if not states or len(states) != obj["model"]["ticks"]:
            raise ValueError("Missing or incomplete states")
        for tick, state in enumerate(states, 1):
            if (
                state["tact"] != tick
                or any(len(state[k]) != 64 for k in ("genes", "strength"))
                or any(len(state[k]) != 32 for k in ("counts", "streak"))
            ):
                raise ValueError("Invalid tick shape")
    if reference["input"] != candidate["input"] or len(reference["states"]) != len(
        candidate["states"]
    ):
        raise ValueError("Compare identical observations, seed and tick count")
    first = None
    for tick, (a, b) in enumerate(zip(reference["states"], candidate["states"]), 1):
        if a == b:
            continue
        changes = {}
        for field in sorted(set(a) | set(b)):
            x, y = a.get(field), b.get(field)
            if x == y:
                continue
            if isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
                indices = [i for i, (l, r) in enumerate(zip(x, y)) if l != r]
                changes[field] = {
                    "count": len(indices),
                    "first_index": indices[0],
                    "before": x[indices[0]],
                    "after": y[indices[0]],
                }
            else:
                changes[field] = {"before": x, "after": y}
        first = {
            "tick": tick,
            "fields": changes,
            "reference": digest(a),
            "candidate": digest(b),
        }
        break
    same_model = reference["model"] == candidate["model"]
    return {
        "ok": first is None and same_model,
        "ticks": len(reference["states"]),
        "first_difference": first,
        "same_final_model": same_model,
        "same_effective_rule": reference["model"]["effective"]
        == candidate["model"]["effective"],
        "same_event": reference.get("event") == candidate.get("event"),
        "same_recorded_audit": reference.get("recorded_audit")
        == candidate.get("recorded_audit"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    paths = parser.parse_args()
    result = compare(
        json.loads(paths.reference.read_bytes()),
        json.loads(paths.candidate.read_bytes()),
    )
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(f"Incomparable reports: {exc}", file=sys.stderr)
        sys.exit(2)
