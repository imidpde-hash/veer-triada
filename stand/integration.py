"""Full trajectory comparison, specified fault injection and paired timing."""

from statistics import median
from time import perf_counter_ns

from bridge import (
    CHECKED,
    MODES,
    Accumulator,
    ArithmeticFault,
    Fault,
    checked_step,
    valid,
)
from study import ROOT, batch_for, dump, ruleset
from veer.bench import write_csv
from veer.engine import Learner, digest


def channel_sweep():
    counts = [0] * 4
    missed = [0] * 4
    rejected = 0
    for value in range(CHECKED.M):
        w = list(CHECKED.to_rns(value))
        rejected += int(not valid(w) or CHECKED.from_rns(w) != value)
        for j, m in enumerate(CHECKED.moduli):
            original = w[j]
            for x in range(m):
                if x != original:
                    w[j] = x
                    counts[j] += 1
                    missed[j] += int(valid(w))
            w[j] = original
    # 0 and 240 agree in channels modulo 15 and 16.
    a, b = CHECKED.to_rns(0), CHECKED.to_rns(240)
    return {
        "moduli": CHECKED.moduli,
        "values": CHECKED.M,
        "changes": counts,
        "missed": missed,
        "cleanRejected": rejected,
        "double": {
            "from": a,
            "to": b,
            "acceptedByRNS": valid(b),
            "value": CHECKED.from_rns(b),
        },
    }


def simulate(rule, i, mode, fault=None, trace=True):
    batch, hidden = batch_for(rule, 301000 + 4 * i)
    arithmetic = Accumulator(mode, fault) if mode != "reference" else None
    s = Learner("extended", 401000 + 4 * i, arithmetic=arithmetic)
    chain = ""
    frames = []
    blocked = False
    for t in range(1, 13):
        try:
            checked_step(s, batch)
        except ArithmeticFault:
            blocked = True
            break
        if trace:
            chain = digest([chain, s.state()])
            frames.append(chain)
    prediction = None if blocked else s.raw()
    return {
        "ticks": s.tact,
        "trace": frames,
        "chain": chain,
        "blocked": blocked,
        "law": None if blocked else f"{prediction:032b}",
        "hits": None
        if blocked
        else sum((prediction >> n & 1) == (rule >> n & 1) for n in hidden),
        "detected": arithmetic.detected if arithmetic else 0,
        "retried": arithmetic.retried if arithmetic else 0,
        "injected": arithmetic.injected if arithmetic else 0,
        "event": arithmetic.event if arithmetic else None,
    }


def compare_case(i, mode, channel, kind="single", tick=5, position=None):
    if type(i) is not int or not 0 <= i < 32 or mode not in MODES:
        raise ValueError("Invalid simulation")
    if type(tick) is not int or not 1 <= tick <= 12:
        raise ValueError("Invalid step")
    fault = Fault(tick, i if position is None else position, channel, kind)
    rule = ruleset()[i]
    ref = simulate(rule, i, "reference")
    trial = simulate(rule, i, mode, fault)
    return {
        "baseline": ref,
        "trial": trial,
        "rule": f"{rule:032b}",
        "same": ref["trace"] == trial["trace"],
        "sameLaw": ref["law"] == trial["law"],
    }


def measure(laws):
    samples = {k: [] for k in ("reference", *MODES)}
    for repeat in range(6):
        keys = list(samples)
        for name in keys[repeat:] + keys[:repeat]:
            start = perf_counter_ns()
            for i, rule in enumerate(laws[:8]):
                simulate(rule, i, name, trace=False)
            elapsed = perf_counter_ns() - start
            if repeat:
                samples[name].append(elapsed)
    return {
        key: {"samplesNs": v, "medianMsPerRun": round(median(v) / 8e6, 3)}
        for key, v in samples.items()
    }


def run(dest, timings=False):
    dest.mkdir(exist_ok=True, parents=True)
    laws = ruleset()[:32]
    out = {"channels": channel_sweep(), "methods": {}}
    rows = []
    for i, rule in enumerate(laws):
        ref = simulate(rule, i, "reference")
        for mode, n in zip(MODES, (1, 1, 3, 3, 4)):
            for channel in range(-1, n):
                fault = None if channel < 0 else Fault(5, i, channel)
                r = simulate(rule, i, mode, fault)
                rows.append(
                    {
                        "id": i,
                        "mode": mode,
                        "channel": channel,
                        "chain": r["chain"],
                        "cleanChain": ref["chain"],
                        "same": r["trace"] == ref["trace"],
                        "sameLaw": r["law"] == ref["law"],
                        "hits": r["hits"],
                        "cleanHits": ref["hits"],
                        "detected": r["detected"],
                        "retried": r["retried"],
                        "blocked": r["blocked"],
                    }
                )
    write_csv(dest / "injections.csv", rows)
    for mode in MODES:
        group = [r for r in rows if r["mode"] == mode]
        clean = [r for r in group if r["channel"] < 0]
        damaged = [r for r in group if r["channel"] >= 0]
        out["methods"][mode] = {
            "clean": len(clean),
            "cleanMatch": sum(r["same"] for r in clean),
            "faults": len(damaged),
            "chainMatch": sum(r["same"] for r in damaged),
            "lawMatch": sum(r["sameLaw"] for r in damaged),
            "alarms": sum(r["detected"] > 0 for r in damaged),
            "retries": sum(r["retried"] for r in damaged),
            "blocked": sum(r["blocked"] for r in damaged),
        }
    out["limits"] = {}
    for kind in ("common", "coherent", "persistent"):
        scenarios = [
            simulate(rule, i, "triada", Fault(5, i, 0, kind))
            for i, rule in enumerate(laws)
        ]
        out["limits"][kind] = {
            "alarms": sum(bool(r["detected"]) for r in scenarios),
            "blocked": sum(r["blocked"] for r in scenarios),
            "different": sum(
                r["trace"] != simulate(laws[i], i, "reference")["trace"]
                for i, r in enumerate(scenarios)
            ),
        }
    dump(dest / "integration.json", out)
    if timings:
        dump(dest / "timing.json", measure(laws))
    return out


if __name__ == "__main__":
    print(run(ROOT / "results", timings=True))
