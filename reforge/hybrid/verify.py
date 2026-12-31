"""Repeat all deterministic checks. Does not overwrite the supplied evidence."""

import csv
import json
from pathlib import Path

from bridge import Accumulator, Fault, checked_step
from compare import compare
from run import SAMPLE, demo_python, fit, fixture, python_run, rust
from triada_trace import analyze, audit_row
from veer.engine import Learner, digest


def require(test, label):
    if not test:
        raise AssertionError(label)


def rejected(func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except (ValueError, TypeError, KeyError):
        return
    raise AssertionError("Invalid input was accepted")


def stats(rows, start, expected, future):
    return {
        "trials": len(rows),
        "alarms": sum(int(x[start + 1]) for x in rows),
        "wrong_score": sum(x[start] != x[expected] for x in rows),
        "same_trajectory": sum(int(x[start + 2]) for x in rows),
        "future_worse": sum(int(x[start + 5]) < int(x[future]) for x in rows),
        "future_better": sum(int(x[start + 5]) > int(x[future]) for x in rows),
    }


def matrix_checks():
    summary = {}
    for name in ("matrix", "coupled", "operand"):
        actual = rust(name)
        stored = (Path(__file__).parent / "results" / f"{name}.csv").read_text(
            encoding="ascii"
        )
        require(actual == stored, name + " stored results changed")
        rows = list(csv.reader(actual.splitlines()))
        if name == "matrix":
            ref = list(csv.reader((SAMPLE / "reference.csv").read_text().splitlines()))[
                1:
            ]
            require(
                len(rows) == 1440 and [r[:19] for r in rows] == ref,
                "Python reference matrix",
            )
            require(all(r[13:19] == r[19:] for r in rows), "hybrid and Triada differ")
            summary[name] = {
                m: stats(rows, j, 6, 5)
                for j, m in [(7, "range"), (13, "triada"), (19, "hybrid")]
            }
        else:
            require(
                len(rows) == 384 and len({tuple(r[:2]) for r in rows}) == 384,
                "paired design",
            )
            require(
                all(
                    r[3] != r[4]
                    and r[6] == r[4]
                    and r[7] == "0"
                    and r[12] == r[3]
                    and r[13:15] == ["1", "1"]
                    and r[17] == r[5]
                    for r in rows
                ),
                "coupled outcome",
            )
            summary[name] = {
                m: stats(rows, j, 3, 5) for j, m in [(6, "triada"), (12, "hybrid")]
            }
        require(
            summary[name]["hybrid"]["wrong_score"] == 0
            and summary[name]["hybrid"]["same_trajectory"] == len(rows),
            "guard failed",
        )
    return summary


def verify():
    sample = (SAMPLE / "scores.csv").read_text()
    require(
        [json.loads(line) for line in rust("audit", data=sample).splitlines()]
        == [audit_row(x) for x in sample.splitlines()],
        "score audit mismatch",
    )
    for args in [
        (248, 16, [9, 16, 9, 16]),
        (True, 16, [9, 9, 9]),
        (0, 0, [0, 0]),
        (1, 1, [2, 2, 2, 31]),
    ]:
        rejected(analyze, *args, limit=544)
    original = json.loads((SAMPLE / "triada.json").read_text())
    text = (SAMPLE / "observations.csv").read_text()
    demo = json.loads(rust("demo"))
    require(
        demo == demo_python() == json.loads((SAMPLE / "demo.json").read_text()),
        "demo disagreement",
    )
    _, seed, batches, _ = fixture(22)
    for mode in ("range", "triada"):
        acc = Accumulator(mode, Fault(1, 22, 1))
        model = Learner("extended", seed, arithmetic=acc)
        trace = []
        for batch in batches:
            checked_step(model, batch)
            trace.append(digest(model.state()))
        expected = json.loads((SAMPLE / (mode + ".json")).read_text())["trial"]
        require(
            trace == expected["trace"] and acc.event == expected["event"],
            "original reference bridge",
        )
    for idx in range(32):
        _, rng, stream, _ = fixture(idx)
        ref = python_run(rng, stream, "plain")
        native = json.loads(rust("fixture", idx))
        require(native == ref, f"full state mismatch at scenario {idx}")
    opts = {"record": original, "tick": 1, "slot": 22, "states": True}
    base = fit(text, seed, **opts)
    py = fit(text, seed, **opts, engine="python")
    require(
        compare(py, base)["ok"] and py["event"] == base["event"],
        "hybrid replay mismatch",
    )
    require(
        [digest(s) for s in base["states"]] == original["trial"]["trace"],
        "original trace fingerprints",
    )
    wrong = json.loads((SAMPLE / "coherent.json").read_text())
    other = fit(text, seed, mode="triada", **(opts | {"record": wrong}))
    recovered = fit(text, seed, **(opts | {"record": wrong}))
    require(
        other["event"]["used"] == 9 and recovered["event"]["used"] == 264,
        "coherent replay",
    )
    require(
        compare(base, other)["first_difference"]["tick"] == 1
        and compare(base, recovered)["ok"],
        "regression gate",
    )
    rejected(compare, base, other | {"input": base["input"] | {"seed": 0}})
    rejected(fit, text, seed, **(opts | {"slot": 21}))
    rejected(fit, text, seed, **(opts | {"tick": 13}))
    rejected(fit, "tick,hood,bit,count\n1,0,1,1\n1,0,0,1\n", seed)
    rejected(fit, "tick,hood,bit,count\n1,0,0,4048\n", seed)
    partial = "tick,hood,bit,count\n1,4,0,3\n1,6,0,4\n2,6,1,1\n"
    rust_short = fit(partial, 42, states=True)
    require(
        len(rust_short["model"]["forks"]) == 30
        and compare(rust_short, fit(partial, 42, states=True, engine="python"))["ok"],
        "missing data or drift",
    )
    return {
        "demo_bits": {k: x["future"] for k, x in demo.items()},
        "matched_states": 32 * 12,
        "matched_fixture_hashes": 12,
        "regression_first_difference": compare(base, other)["first_difference"],
        "campaigns": matrix_checks(),
    }


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2, sort_keys=True))
