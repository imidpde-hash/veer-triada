"""Per-task dispatcher for the offline VEER worker. No network access required."""

import argparse
import json
import os
import subprocess
from statistics import median
from time import perf_counter_ns

from run import BIN, ROOT, SAMPLE, fit, observations, rust
from triada_trace import RNS4, audit_row
from veer.engine import Learner, digest
from veer.formula import evaluate

CPP = ROOT / "bin" / "triada-cpp-linux-x86_64"


def audit_batch(engine, rows):
    if engine == "python":
        return [audit_row(line) for line in rows]
    data = "\n".join(rows) + "\n"
    if engine == "rust":
        text = rust("audit", data=data)
    elif engine == "cpp":
        text = subprocess.run(
            [str(CPP)], input=data.encode(), capture_output=True, timeout=30, check=True
        ).stdout.decode()
    else:
        raise ValueError("Invalid checker")
    result = [json.loads(line) for line in text.splitlines()]
    if len(result) != len(rows):
        raise ValueError("Missing or excess audit results")
    return result


def choose(requested, providers, job, expected, distinct=None):
    """Use only available providers with exact results. Prefer an independent second implementation."""
    eligible = [
        name
        for name in providers
        if name == "python"
        or (os.name == "posix" and os.access(CPP if name == "cpp" else BIN, os.X_OK))
    ]
    if requested != "auto" and requested not in eligible:
        raise ValueError(f"{requested} is not available in this runtime")
    times = {}
    for name in eligible:
        samples = []
        for _ in range(3):
            start = perf_counter_ns()
            actual = job(name)
            samples.append(perf_counter_ns() - start)
            if actual != expected:
                raise ArithmeticError(
                    f"{name} disagreed with calibration, output withheld"
                )
        times[name] = round(median(samples) / 1e6, 4)
    independent = [name for name in eligible if name != distinct]
    best = (
        min(independent or eligible, key=times.get)
        if requested == "auto"
        else requested
    )
    return best, times


def select(learner="auto", checker="auto"):
    text = (SAMPLE / "observations.csv").read_text()
    record = json.loads((SAMPLE / "triada.json").read_text())

    def replay(name):
        r = fit(text, 401088, engine=name, states=True, record=record, tick=1, slot=22)
        return [digest(s) for s in r["states"]]

    selected, t1 = choose(learner, ["rust", "python"], replay, record["trial"]["trace"])
    rows = (SAMPLE / "scores.csv").read_text().splitlines() * 154
    expected = audit_batch("python", rows)
    guard, t2 = choose(
        checker,
        ["cpp", "rust", "python"],
        lambda name: audit_batch(name, rows),
        expected,
        selected,
    )
    return {
        "veer": selected,
        "triada": guard,
        "separate": guard != selected,
        "median_ms": {"fit_12_ticks": t1, "audit_770_rows": t2},
    }


def score_rows(batches, seed, states, record, tick, slot, event):
    """Reconstruct expected operands from the pre-selection states, not from final predictions."""
    previous = Learner("extended", seed).state()
    rows = []
    for t, (batch, state) in enumerate(zip(batches, states), 1):
        values = previous["values"]
        mask = previous["mask"]
        for n, b in batch:
            mask |= 1 << n
            values = (values & ~(1 << n)) | (b << n)
        if values != state["values"] or mask != state["mask"]:
            raise ArithmeticError("Observation memory diverged")
        lock = previous["lock"]
        for i, program in enumerate(previous["genes"]):
            w = (evaluate(program) & ~lock) | (previous["values"] & lock)
            a = sum((w >> n) & 1 != bit for n, bit in batch)
            b = sum(
                (w >> n) & 1 != (values >> n) & 1 for n in range(32) if mask >> n & 1
            )
            word = RNS4.add(RNS4.to_rns(a), RNS4.to_rns(b))
            used = a + b
            if record and (t, i) == (tick, slot):
                if (
                    event is None
                    or [a, b] != event["operands"]
                    or event["after"] != record["after"]
                ):
                    raise ArithmeticError("Trace position mismatch")
                word = event["after"]
                used = event["used"]
            rows.append(",".join(map(str, [a, b, len(batch) + 32, *word, used])))
        previous = state
    return rows


def execute(text, seed, record, tick, slot, route):
    if record is not None and "trial" in record:
        record = record["trial"]["event"]
    r = fit(
        text,
        seed,
        engine=route["veer"],
        states=True,
        record=record,
        tick=tick,
        slot=slot,
    )
    states = r.pop("states")
    batches = observations(text)
    rows = score_rows(batches, seed, states, record, tick, slot, r["event"])
    audits = audit_batch(route["triada"], rows)
    if len(audits) != 64 * len(batches):
        raise ArithmeticError("Incomplete audit")
    for j, item in enumerate(audits):
        if not item["used_ok"] or item != audit_row(rows[j]):
            raise ArithmeticError("Second implementation disagreed, result withheld")
        if (
            record
            and j == (tick - 1) * 64 + slot
            and (
                item != r["event"]["audit"] or item["expected"] != r["event"]["shadow"]
            )
        ):
            raise ArithmeticError("Recorded event disagreed, result withheld")
    return {
        "route": route,
        "state_hashes": [digest(s) for s in states],
        "reconstructed_scores": len(rows) - int(record is not None),
        "recorded_words": int(record is not None),
        "checks": len(audits),
        "trace_mismatches": sum(not x["matches_operands"] for x in audits),
        "verified": True,
        **r,
    }


def run_sample(route):
    return execute(
        (SAMPLE / "observations.csv").read_text(),
        401088,
        json.loads((SAMPLE / "triada.json").read_text()),
        1,
        22,
        route,
    )


def test_all():
    routes = []
    for learner in ("python", "rust"):
        for guard in ("cpp", "rust", "python"):
            r = run_sample({"veer": learner, "triada": guard})
            if (
                r["checks"] != 768
                or r["event"]["used"] != 264
                or r["state_hashes"]
                != json.loads((SAMPLE / "triada.json").read_text())["trial"]["trace"]
            ):
                raise AssertionError("Invalid hybrid route")
            routes.append([learner, guard])
    return {"passed": routes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--veer", choices=["auto", "python", "rust"], default="auto")
    parser.add_argument(
        "--triada", choices=["auto", "cpp", "rust", "python"], default="auto"
    )
    parser.add_argument("--all-pairs", action="store_true")
    parser.add_argument(
        "--stdin", action="store_true", help="Receive a JSON job on stdin"
    )
    p = parser.parse_args()
    if p.all_pairs:
        result = test_all()
    else:
        route = select(p.veer, p.triada)
        if p.stdin:
            import sys

            job = json.load(sys.stdin)
            result = execute(
                job["observations"],
                job["seed"],
                job.get("event"),
                job.get("tick"),
                job.get("slot"),
                route,
            )
        else:
            result = run_sample(route)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
