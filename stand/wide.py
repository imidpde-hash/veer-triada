"""Wider live cellular automata with paired single-residue perturbations."""

from bridge import PLAIN, Accumulator, Fault, checked_step
from study import ROOT, dump, ruleset
from veer.bench import write_csv
from veer.engine import Learner, digest
from veer_mini import SplitMix64, neighborhoods, step


def batches(i, rule):
    gen = SplitMix64(701000 + i)
    row = sum(gen.next() << (64 * j) for j in range(8))
    result = []
    for _ in range(12):
        hoods = neighborhoods(row, 512)
        row = step(rule, hoods)
        result.append([(n, (row >> j) & 1) for j, n in enumerate(hoods)])
    return result


def simulate(i, stream, mode=None, fault=None):
    arithmetic = Accumulator(mode, fault) if mode else None
    s = Learner("extended", 401000 + 4 * i, arithmetic=arithmetic)
    trace = []
    for batch in stream:
        checked_step(s, batch)
        trace.append(digest(s.state()))
    return {
        "trace": trace,
        "law": f"{s.raw():032b}",
        "effective": f"{s.law():032b}",
        "detected": arithmetic.detected if arithmetic else 0,
        "event": arithmetic.event if arithmetic else None,
    }


def future_hits(stream, rule, law):
    prediction = actual = sum(y << j for j, (_, y) in enumerate(stream[-1]))
    hits = 0
    for _ in range(8):
        prediction = step(int(law, 2), neighborhoods(prediction, 512))
        actual = step(rule, neighborhoods(actual, 512))
        hits += 512 - (prediction ^ actual).bit_count()
    return hits


def demo(mode):
    if mode not in ("triada", "range", "three"):
        raise ValueError("Invalid mode")
    i = 22
    rule = ruleset()[i]
    stream = batches(i, rule)
    ref = simulate(i, stream)
    trial = simulate(i, stream, mode, Fault(1, i, 1))
    for r in (ref, trial):
        hits = future_hits(stream, rule, r["effective"])
        r.update({"hits": 32 - (int(r["law"], 2) ^ rule).bit_count(), "future": hits})
    return {
        "baseline": ref,
        "trial": trial,
        "same": ref["trace"] == trial["trace"],
        "sameLaw": ref["law"] == trial["law"],
        "rule": f"{rule:032b}",
        "wide": True,
    }


def run(dest):
    rows = []
    for i, rule in enumerate(ruleset()[:32]):
        stream = batches(i, rule)
        ref = simulate(i, stream)
        forecasts = {ref["effective"]: future_hits(stream, rule, ref["effective"])}
        for channel, m in enumerate(PLAIN.moduli):
            for delta in range(1, m):
                fault = Fault(1, i, channel, delta=delta)
                row = {
                    "id": i,
                    "channel": channel,
                    "delta": delta,
                    "reference": ref["law"],
                }
                row["referenceEffective"] = ref["effective"]
                row["referenceFuture"] = forecasts[ref["effective"]]
                for mode in ("range", "triada"):
                    r = simulate(i, stream, mode, fault)
                    row["expected"] = r["event"]["expected"]
                    row[mode + "Used"] = r["event"]["used"]
                    row[mode + "Alarm"] = r["detected"]
                    row[mode + "Match"] = int(r["trace"] == ref["trace"])
                    row[mode + "Law"] = r["law"]
                    row[mode + "Effective"] = r["effective"]
                    if r["effective"] not in forecasts:
                        forecasts[r["effective"]] = future_hits(
                            stream, rule, r["effective"]
                        )
                    row[mode + "Future"] = forecasts[r["effective"]]
                rows.append(row)
    result = {
        k: {
            "total": len(rows),
            "alarms": sum(r[k + "Alarm"] for r in rows),
            "trajectories": sum(r[k + "Match"] for r in rows),
            "wrongScore": sum(r[k + "Used"] != r["expected"] for r in rows),
            "lawChanges": sum(r[k + "Law"] != r["reference"] for r in rows),
        }
        for k in ("range", "triada")
    }
    for k, value in result.items():
        value["effectiveChanges"] = sum(
            r[k + "Effective"] != r["referenceEffective"] for r in rows
        )
        value["futureWorse"] = sum(
            r[k + "Future"] < r["referenceFuture"] for r in rows
        )
        value["futureBetter"] = sum(
            r[k + "Future"] > r["referenceFuture"] for r in rows
        )
    write_csv(dest / "wide.csv", rows)
    dump(dest / "wide.json", result)
    return result


if __name__ == "__main__":
    print(run(ROOT / "results"))
