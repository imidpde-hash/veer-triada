"""Fixed baselines, independent data splits, and a complete per-run audit trail."""

import csv
import json
from pathlib import Path
from statistics import median

import veer_mini as mini

from .engine import Learner
from .formula import evaluate, suggest, suggest_extended
from .lab import experiment

SEEDS = (1, 42, 2026)
METHODS = (
    "extended",
    "library11",
    "formula",
    "evolution",
    "short",
    "table",
    "majority",
)


def split(seed):
    rng = mini.SplitMix64(seed)
    indices = list(range(32))
    for k in range(31, 0, -1):
        j = rng.below(k + 1)
        indices[k], indices[j] = indices[j], indices[k]
    return indices[:24], indices[24:]


def cases(rep):
    def truth(f):
        return sum(f(*[(n >> i) & 1 for i in (4, 3, 2, 1, 0)]) << n for n in range(32))

    # A varied family requiring mixed operations, separate from the 1.0 examples.
    rng = mini.SplitMix64(0x5EEDAB + rep)
    order = list(range(5))
    for i in range(4, 0, -1):
        j = rng.below(i + 1)
        order[i], order[j] = order[j], order[i]
    flips = [rng.bits(1) for _ in range(5)]

    def mixed(*inputs):
        a, b, c, d, e = (inputs[i] ^ flips[i] for i in order)
        return (a | b) ^ (c & d) ^ e

    return [
        ("xor", truth(lambda a, b, c, d, e: a ^ e)),
        ("nested", truth(lambda a, b, c, d, e: a ^ (c | e))),
        ("mux", truth(lambda a, b, c, d, e: a if c else e)),
        ("majority3", truth(lambda a, b, c, d, e: int(a + c + e >= 2))),
        ("parity5", truth(lambda a, b, c, d, e: a ^ b ^ c ^ d ^ e)),
        ("random", mini.SplitMix64(0xB17A + rep).bits(32)),
        ("mixed", truth(mixed)),
    ]


def trial(rule, partition, seed):
    training, test = split(partition)
    batch = [(n, (rule >> n) & 1) for n in training]
    mask = sum(1 << n for n, _ in batch)
    values = sum(v << n for n, v in batch)
    laws = {
        "majority": mini.FULL if values.bit_count() > 12 else 0,
        "short": evaluate(suggest(mask, values, 1)[0]),
        "library11": evaluate(suggest_extended(mask, values, 1)[0]),
    }
    for name in ("formula", "evolution", "table", "extended"):
        s = Learner(
            "formula" if name == "evolution" else name,
            seed,
            induction=name != "evolution",
        )
        for _ in range(12):
            s.learn(batch)
        if s.mask != mask or s.lock & ~mask:
            raise RuntimeError("Training included an unseen case")
        laws[name] = s.raw()
    return {
        name: sum(((law ^ rule) >> n & 1) == 0 for n in test)
        for name, law in laws.items()
    }


def aggregate(rows):
    t = [r["tacts"] for r in rows]
    return {
        "runs": len(t),
        "meanTacts": f"{sum(t) / len(t):.2f}",
        "medianTacts": median(t),
        "minTacts": min(t),
        "maxTacts": max(t),
        "covered": sum(r["seen"] == 32 for r in rows),
        "full": sum(r["full"] for r in rows),
        "observed": sum(r["observed"] for r in rows),
        "perfect": sum(r["perfect"] for r in rows),
        "forecastHits": sum(r["future"] for r in rows),
        "forecastTotal": len(t) * 512,
    }


def compare(world, seed):
    legacy = mini.run(seed, world, verbose=False)
    blind = experiment({"seed": seed, "world": world, "tacts": 128})
    a = {
        "world": world,
        "seed": seed,
        "tacts": legacy["tacts"],
        "seen": legacy["seen"],
        "full": legacy["law"] == legacy["hidden"],
        "observed": legacy["exact"] == legacy["seen"],
        "perfect": legacy["forecast_ok"] == 512,
        "future": legacy["forecast_ok"],
        "law": f"{legacy['law']:032b}",
        "truth": f"{legacy['hidden']:032b}",
        "hash": legacy["fingerprint"],
    }
    b = {
        "world": world,
        "seed": seed,
        "tacts": blind["tacts"],
        "seen": blind["seen"],
        "full": blind["law"] == blind["truth"],
        "observed": blind["seenHits"] == blind["seen"],
        "perfect": blind["score"]["hits"] == 512,
        "future": blind["score"]["hits"],
        "law": blind["law"],
        "truth": blind["truth"],
        "hash": blind["chain"],
    }
    return a, b


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(directory):
    dest = Path(directory)
    dest.mkdir(parents=True, exist_ok=True)
    ref, lab = [], []
    for world in range(61):
        for seed in SEEDS:
            a, b = compare(world, seed)
            ref.append(a)
            lab.append(b)
    write_csv(dest / "mini.csv", ref)
    write_csv(dest / "blind.csv", lab)
    samples = []
    for rep in range(32):
        for name, rule in cases(rep):
            partition, seed = 0xD000 + rep, 10_000 + rep
            samples.append(
                {
                    "family": name,
                    "rule": f"{rule:032b}",
                    "seed": seed,
                    "partition": partition,
                    "hidden": " ".join(f"{n:05b}" for n in split(partition)[1]),
                    **trial(rule, partition, seed),
                }
            )
    write_csv(dest / "holdout.csv", samples)
    families = {}
    for name, _ in cases(0):
        group = [r for r in samples if r["family"] == name]
        families[name] = {
            "total": len(group) * 8,
            **{k: sum(r[k] for r in group) for k in METHODS},
        }
    result = {
        "mini": aggregate(ref),
        "blind": aggregate(lab),
        "differentLaws": sum(a["law"] != b["law"] for a, b in zip(ref, lab)),
        "families": families,
        "splits": len(samples),
    }
    (dest / "summary.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return result
