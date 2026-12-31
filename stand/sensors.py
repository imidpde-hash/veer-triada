"""Offline sensor classification. Test files are opened only after training."""

import csv
import hashlib
import io
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import pairwise
from zipfile import ZipFile

from bridge import Accumulator, Fault, checked_step
from study import ROOT, dump
from veer.engine import Learner, digest
from veer.formula import evaluate, suggest_extended

KEYS = ["Temperature", "Humidity", "Light", "CO2", "HumidityRatio"]
HASH = "4ae3f46aa98eedff564a9f6924d1635173e2fd2c816004342a9be93076d3a81a"


def read_rows(raw):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
    if next(reader, None) != ["date", *KEYS, "Occupancy"]:
        raise ValueError("Unexpected columns")
    data = []
    for row in reader:
        if len(row) == 8 and row[0].isdigit():
            row = row[1:]
        if len(row) != 7 or row[-1] not in ("0", "1"):
            raise ValueError("Invalid row or target")
        values = tuple(map(Decimal, row[1:6]))
        if not all(x.is_finite() and abs(x) < 10**9 for x in values):
            raise ValueError("Invalid measurement")
        data.append((values, int(row[-1])))
    if not data:
        raise ValueError("Empty file")
    return data


def threshold(rows, col):
    counts = defaultdict(Counter)
    for x, y in rows:
        counts[x[col]][y] += 1
    xs = sorted(counts)
    if len(xs) == 1:
        return xs[0]
    errors = sum(not y for _, y in rows)
    candidates = []
    for x, z in pairwise(xs):
        errors += counts[x][1] - counts[x][0]
        candidates.append((errors, (x + z) / 2))
    return min(candidates)[1]


def encode(x, limits):
    return sum(
        int(v > threshold) << (4 - j) for j, (v, threshold) in enumerate(zip(x, limits))
    )


def train(rows):
    thresholds = [threshold(rows, i) for i in range(5)]
    counts = defaultdict(Counter)
    for x, y in rows:
        counts[encode(x, thresholds)][y] += 1
    batch = sorted((n, int(c[1] > c[0])) for n, c in counts.items())
    mask = sum(1 << n for n, _ in batch)
    known = sum(y << n for n, y in batch)
    default = int(sum(y for _, y in rows) * 2 > len(rows))
    learners = [
        Learner("extended", 42, arithmetic=m)
        for m in (None, Accumulator("triada"), Accumulator("triada", Fault(5, 0, 1)))
    ]
    for _ in range(12):
        for s in learners:
            checked_step(s, batch)
        if len({digest(s.state()) for s in learners}) != 1:
            raise RuntimeError("Protected sensor run differs")
    s = learners[0]
    votes = s.rules()
    leader = s.law()

    def choose(n):
        ones = sum((r >> n) & 1 for r in votes)
        return int(ones > 32 or (ones == 32 and (leader >> n) & 1))

    laws = {
        "leader": leader,
        "vote": sum(choose(n) << n for n in range(32)),
        "lookup": evaluate(suggest_extended(mask, known, 1)[0]),
        "memory": known | ((0xFFFFFFFF ^ mask) if default else 0),
        "light": sum(((n >> 2) & 1) << n for n in range(32)),
        "empty": 0,
    }
    meta = {
        "training": len(rows),
        "observed": len(batch),
        "conflicting": sum(len(c) > 1 for c in counts.values()),
        "limits": dict(zip(KEYS, map(str, thresholds))),
        "laws": {k: f"{v:032b}" for k, v in laws.items()},
        "mask": f"{mask:032b}",
        "protectedMatches": True,
        "retries": learners[2].arithmetic.retried,
    }
    return thresholds, mask, laws, meta


def grade(fitted, rows):
    thresholds, mask, laws, _ = fitted
    pairs = [(encode(x, thresholds), y) for x, y in rows]
    metrics = {
        "total": len(pairs),
        "occupied": sum(y for _, y in pairs),
        "unseen": sum(not (mask >> n & 1) for n, _ in pairs),
        "models": {},
    }
    for model, rule in laws.items():
        fp = sum(1 for n, y in pairs if not y and (rule >> n & 1))
        fn = sum(1 for n, y in pairs if y and not (rule >> n & 1))
        metrics["models"][model] = {"fp": fp, "fn": fn, "correct": len(rows) - fp - fn}
    return metrics


def run(dest, folder=None):
    if folder is None:
        source = ROOT / "data" / "occupancy.zip"
        if hashlib.sha256(source.read_bytes()).hexdigest() != HASH:
            raise ValueError("Unexpected dataset")
        with ZipFile(source) as z:
            trained = train(read_rows(z.read("datatraining.txt")))
            out = trained[-1]
            for i, name in enumerate(("datatest.txt", "datatest2.txt"), 1):
                out["test" + str(i)] = grade(trained, read_rows(z.read(name)))
    else:
        if dest.exists():
            raise ValueError("Use a new output directory")
        trained = train(read_rows((folder / "train.csv").read_bytes()))
        out = trained[-1]
        for name in ("test1", "test2"):
            out[name] = grade(
                trained, read_rows((folder / (name + ".csv")).read_bytes())
            )
    dest.mkdir(exist_ok=True, parents=True)
    dump(dest / "sensors.json", out)
    return out


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    p = argparse.ArgumentParser()
    p.add_argument("--folder", type=Path)
    p.add_argument("--out", type=Path, default=ROOT / "results")
    a = p.parse_args()
    print(run(a.out, a.folder))
