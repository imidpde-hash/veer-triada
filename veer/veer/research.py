"""Frozen paired experiment outside the proposal library. No training on test labels."""

import json
from pathlib import Path

from veer_mini import FULL, SplitMix64

from .bench import split, write_csv
from .engine import Learner
from .formula import evaluate, extended_nursery, suggest_extended


def control_cases():
    # Build simulator tables independently, using truth-vector operations.
    rng = SplitMix64(812731)
    excluded = set(dict(extended_nursery()))
    emitted = set()
    while len(emitted) < 128:
        parts = [sum(((x >> i) & 1) << x for x in range(32)) for i in range(5)]
        parts = [item ^ (FULL if rng.bits(1) else 0) for item in parts]
        while len(parts) > 1:
            a = parts.pop(rng.below(len(parts)))
            b = parts.pop(rng.below(len(parts)))
            parts.append((a & b, a | b, a ^ b)[rng.below(3)])
        rule = parts[0]
        if rule not in excluded and rule not in emitted:
            emitted.add(rule)
            yield rule


def score(rep, rule):
    train, _ = split(74000 + rep)
    batch = [(n, (rule >> n) & 1) for n in train]
    mask = sum(1 << n for n in train)
    values = sum(value << n for n, value in batch)
    rules = {"lookup": evaluate(suggest_extended(mask, values, 1)[0])}
    for key, mode in (("swarm", "extended"), ("table", "table")):
        s = Learner(mode, 92000 + rep)
        for _ in range(12):
            s.learn(batch)
        if s.mask != mask or s.lock & ~mask:
            raise RuntimeError("Observed mask mismatch")
        rules[key] = s.raw()
    # Only the evaluator sees the remaining answers.
    row = {
        "rep": rep,
        "partition": 74000 + rep,
        "seed": 92000 + rep,
        "rule": f"{rule:032b}",
        "testMask": f"{FULL ^ mask:032b}",
    }
    for name, candidate in rules.items():
        row[name + "Rule"] = f"{candidate:032b}"
        row[name] = 8 - ((candidate ^ rule) & (FULL ^ mask)).bit_count()
    return row


def run(directory):
    dest = Path(directory)
    dest.mkdir(exist_ok=True, parents=True)
    data = [score(i, rule) for i, rule in enumerate(control_cases())]
    metrics = {
        key: sum(row[key] for row in data) for key in ("swarm", "lookup", "table")
    }
    metrics.update(
        {
            "functions": len(data),
            "total": 8 * len(data),
            "wins": sum(r["swarm"] > r["lookup"] for r in data),
            "ties": sum(r["swarm"] == r["lookup"] for r in data),
            "losses": sum(r["swarm"] < r["lookup"] for r in data),
        }
    )
    write_csv(dest / "control.csv", data)
    (dest / "control.json").write_text(
        json.dumps(metrics, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return metrics


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="results")
    print(run(parser.parse_args().output))
