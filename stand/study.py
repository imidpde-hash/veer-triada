"""Frozen repeated splits, selective prediction and controlled drift."""

import json
from pathlib import Path
from statistics import median

from veer.bench import cases, split, write_csv
from veer.engine import Learner
from veer.formula import evaluate, extended_nursery, random_program, suggest_extended
from veer.research import control_cases
from veer_mini import FULL, SplitMix64

ROOT = Path(__file__).resolve().parent
LIMITS = (32, 48, 56, 64)
METHODS = ("leader", "vote", "lookup", "randomSearch", "table")


def dump(path, obj):
    path.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def ruleset():
    rng = SplitMix64(1986711)
    exclude = set(dict(extended_nursery())) | set(control_cases())
    exclude.update(v for j in range(32) for _, v in cases(j))
    out = []
    while len(out) < 128:
        if len(out) < 96:
            parts = [
                sum(((n >> i) & 1) << n for n in range(32))
                ^ (FULL if rng.bits(1) else 0)
                for i in range(5)
            ]
            while len(parts) > 1:
                a = parts.pop(rng.below(len(parts)))
                b = parts.pop(rng.below(len(parts)))
                parts.append((a & b, a | b, a ^ b)[rng.below(3)])
            rule = parts[0]
        else:
            rule = rng.bits(32)
        if rule not in exclude:
            exclude.add(rule)
            out.append(rule)
    return out


def batch_for(rule, partition):
    train, hidden = split(partition)
    return [(n, rule >> n & 1) for n in train], hidden


def fit(batch, seed):
    mask = sum(1 << n for n, _ in batch)
    known = sum(b << n for n, b in batch)
    s, t = Learner("extended", seed), Learner("table", seed)
    rng = SplitMix64(seed ^ 0x7C02)
    best = suggest_extended(mask, known, 1)[0]
    extra = [random_program(rng, rich=True) for _ in range(20 * 12)]
    wide = min(
        [best, *s.genes, *extra],
        key=lambda c: (((evaluate(c) ^ known) & mask).bit_count(), len(c), c),
    )
    for _ in range(12):
        s.learn(batch)
        t.learn(batch)
    if s.mask != mask or s.lock & ~mask or t.mask != mask or t.lock & ~mask:
        raise ValueError("Unexpected observations")
    leader = s.raw()
    vote = 0
    confidence = []
    population = s.raw_rules()
    for n in range(32):
        ones = sum((r >> n) & 1 for r in population)
        vote |= int(ones > 32 or (ones == 32 and (leader >> n) & 1)) << n
        confidence.append(max(ones, 64 - ones))
    return {
        "leader": leader,
        "vote": vote,
        "lookup": evaluate(best),
        "randomSearch": evaluate(wide),
        "table": t.raw(),
    }, confidence


def trial(i, j, rule):
    k = 4 * i + j
    batch, hidden = batch_for(rule, 301000 + k)
    guesses, confidence = fit(batch, 401000 + k)
    mask = sum(1 << n for n in hidden)
    row = {
        "group": "trees" if i < 96 else "random",
        "id": i,
        "split": j,
        "partition": 301000 + k,
        "seed": 401000 + k,
        "rule": f"{rule:032b}",
        "testMask": f"{mask:032b}",
        "supportByBit31to0": " ".join(map(str, reversed(confidence))),
    }
    for key, value in guesses.items():
        row[key + "Rule"] = f"{value:032b}"
        row[key] = 8 - ((rule ^ value) & mask).bit_count()
    for cutoff in LIMITS:
        accepted = sum(1 << n for n in hidden if confidence[n] >= cutoff)
        row[f"answered{cutoff}"] = accepted.bit_count()
        row[f"correct{cutoff}"] = (
            accepted.bit_count() - ((rule ^ guesses["vote"]) & accepted).bit_count()
        )
    return row


def aggregate(rows):
    ids = sorted({r["id"] for r in rows})
    result = {"laws": len(ids), "splits": len(rows), "total": len(rows) * 8}
    result.update({k: sum(r[k] for r in rows) for k in METHODS})
    result["byLaw"] = {}
    for baseline in ("lookup", "randomSearch", "table", "vote"):
        d = [sum(r["leader"] - r[baseline] for r in rows if r["id"] == i) for i in ids]
        result["byLaw"][baseline] = {
            "wins": sum(x > 0 for x in d),
            "ties": d.count(0),
            "losses": sum(x < 0 for x in d),
            "medianBits": median(d),
        }
    result["thresholds"] = [
        {
            "support": c,
            "answers": sum(r[f"answered{c}"] for r in rows),
            "correct": sum(r[f"correct{c}"] for r in rows),
        }
        for c in LIMITS
    ]
    return result


def drift(i, truth):
    models = {
        "crystal": Learner("extended", 501000 + i),
        "noCrystal": Learner("extended", 501000 + i, crystallize=False),
    }
    rows = []
    memory = 0
    for t in range(32):
        rule = truth if t < 16 else truth ^ FULL
        batch, _ = batch_for(rule, 601000 + 32 * i + t)
        before = {k: s.law() for k, s in models.items()}
        before["last"] = memory
        for n, b in batch:
            memory = (memory & ~(1 << n)) | b << n
        for k, previous in before.items():
            events = models[k].learn(batch) if k in models else {}
            law = models[k].law() if k in models else memory
            rows.append(
                {
                    "id": i,
                    "step": t + 1,
                    "model": k,
                    "truth": f"{rule:032b}",
                    "prior": f"{previous:032b}",
                    "after": f"{law:032b}",
                    "errorsBefore": (previous ^ rule).bit_count(),
                    "errorsAfter": (law ^ rule).bit_count(),
                    "thawed": len(events.get("thawed", [])),
                }
            )
    return rows


def drift_stats(data):
    groups = {}
    for k in ("crystal", "noCrystal", "last"):
        rows = [r for r in data if r["model"] == k and r["step"] > 16]
        delays = []
        for i in sorted({r["id"] for r in rows}):
            hits = [
                r["step"] - 16 for r in rows if r["id"] == i and r["errorsAfter"] == 0
            ]
            if hits:
                delays.append(min(hits))
        groups[k] = {
            "recovered": len(delays),
            "medianFirstExact": median(delays) if delays else None,
            "errorsBefore": sum(r["errorsBefore"] for r in rows),
            "total": 32 * len(rows),
            "finalExact": sum(r["step"] == 32 and r["errorsAfter"] == 0 for r in rows),
            "thawed": sum(r["thawed"] for r in rows),
        }
    return groups


def run(dest):
    dest.mkdir(exist_ok=True, parents=True)
    laws = ruleset()
    rows = [trial(i, j, r) for i, r in enumerate(laws) for j in range(4)]
    write_csv(dest / "transfer.csv", rows)
    changing = [row for i, r in enumerate(laws[:48]) for row in drift(i, r)]
    write_csv(dest / "drift.csv", changing)
    result = {
        k: aggregate([r for r in rows if r["group"] == k]) for k in ("trees", "random")
    }
    result["drift"] = drift_stats(changing)
    dump(dest / "study.json", result)
    return result


if __name__ == "__main__":
    print(run(ROOT / "results"))
