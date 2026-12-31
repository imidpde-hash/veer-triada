"""Importable offline adapter. No debugger, target process, network or dynamic code."""

import argparse
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

from triada_trace import RNS4, analyze, from_event
from veer.engine import Learner, digest
from veer_mini import SplitMix64, neighborhoods, step

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "examples"
BIN = ROOT / "bin" / "veer-triada-linux-x86_64"
MODES = ("plain", "range", "triada", "hybrid")


def rust(*args, data=""):
    """Pass only text inputs. On Windows bind only the executable into a locked-down container."""
    release = (
        ROOT
        / "target"
        / "release"
        / ("veer-triada.exe" if os.name == "nt" else "veer-triada")
    )
    if release.is_file():
        cmd = [str(release)]
    elif (
        sys.platform == "linux"
        and platform.machine() == "x86_64"
        and os.access(BIN, os.X_OK)
    ):
        cmd = [str(BIN)]
    else:
        cmd = [
            "docker",
            "run",
            "--rm",
            "--pull=never",
            "-i",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            "65534:65534",
            "--mount",
            f"type=bind,src={BIN},dst=/usr/local/bin/veer-triada,readonly",
            "python:3.12-slim",
            "/usr/local/bin/veer-triada",
        ]
    result = subprocess.run(
        [*cmd, *map(str, args)],
        input=data.encode("utf-8"),
        capture_output=True,
        timeout=120,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            result.stderr.decode("utf-8", "replace").strip() or "Rust execution failed"
        )
    return result.stdout.decode("utf-8")


def observations(text):
    if len(text.encode("utf-8")) > 8388608:
        raise ValueError("Trace over 8 MiB")
    # Lines end in "\n" or "\r\n" only, exactly like the Rust reader (str.lines()).
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    rows = iter(line[:-1] if line.endswith("\r") else line for line in lines)
    if next(rows, "") != "tick,hood,bit,count":
        raise ValueError("Expected tick,hood,bit,count")
    batches = []
    for line in rows:
        fields = line.split(",")
        if len(fields) != 4 or any(
            not v.isascii() or not v.isdecimal() for v in fields
        ):
            raise ValueError("Invalid observation fields")
        t, n, b, count = map(int, fields)
        if not (
            1 <= t <= 128
            and len(batches) <= t <= len(batches) + 1
            and 0 <= n < 32
            and b in (0, 1)
            and 1 <= count <= 4047
        ):
            raise ValueError("Invalid observation")
        if t > len(batches):
            batches.append([])
        if count + len(batches[-1]) > 4047:
            raise ValueError("Score exceeds capacity")
        batches[-1].extend([(n, b)] * count)
    if not batches:
        raise ValueError("No observations")
    return batches


def fixture(index):
    """Simulator only. No law or future row passed to the learner."""
    rule = int((SAMPLE / "laws.txt").read_text(encoding="ascii").splitlines()[index])
    rng = SplitMix64(701000 + index)
    row = sum(rng.next() << (64 * j) for j in range(8))
    batches = []
    for _ in range(12):
        hoods = neighborhoods(row, 512)
        row = step(rule, hoods)
        batches.append([(n, (row >> j) & 1) for j, n in enumerate(hoods)])
    return rule, 401000 + 4 * index, batches, row


def future(row, rule, law):
    actual = pred = row
    hits = 0
    for _ in range(8):
        actual = step(rule, neighborhoods(actual, 512))
        pred = step(law, neighborhoods(pred, 512))
        hits += 512 - (actual ^ pred).bit_count()
    return hits


class CheckScores:
    """Reference equivalent of Rust's pre-selection checks."""

    def __init__(self, mode, record, tick, slot):
        self.mode, self.record, self.tick, self.slot = mode, record, tick, slot
        self.event = None
        self.shadow = None
        self.known = {}

    def prepare(self, learner, batch):
        if self.mode == "hybrid":
            self.known.update(batch)
            self.shadow = [
                sum((w >> n) & 1 != v for n, v in batch)
                + sum((w >> n) & 1 != v for n, v in self.known.items())
                for w in learner.rules()
            ]

    def scores(self, current, memory, tick, limit):
        results = []
        for slot, (a, b) in enumerate(zip(current, memory)):
            observed = self.record is not None and (tick, slot) == (
                self.tick,
                self.slot,
            )
            base = RNS4.add(RNS4.to_rns(a), RNS4.to_rns(b))
            if observed and (
                self.record["operands"] != [a, b] or self.record["limit"] != limit
            ):
                raise ValueError(
                    "Recorded operands or bound do not match this tick and slot"
                )
            shadow = self.shadow[slot] if self.shadow is not None else None
            first = None
            for attempt in range(2):
                word = (
                    list(self.record["after"])
                    if observed and attempt == 0
                    else list(base)
                )
                if self.mode == "range":
                    word = word[:3]
                audit = analyze(a, b, word, limit=limit)
                ok = audit["range_ok"] and audit["consistent"] is not False
                if self.mode == "hybrid":
                    ok = ok and audit["matches_operands"] and audit["decoded"] == shadow
                if not attempt and (observed or not ok):
                    first = {
                        "operands": [a, b],
                        "limit": limit,
                        "after": word,
                        "accepted": ok,
                        "shadow": shadow,
                    }
                if ok:
                    result = audit["decoded"]
                    if first is not None:
                        self.event = dict(
                            first,
                            used=result,
                            audit=analyze(
                                a, b, first["after"], limit=limit, used=result
                            ),
                        )
                    results.append(result)
                    break
            else:
                raise ArithmeticError("Second check failed, training aborted")
        return results


def python_run(seed, batches, mode, record=None, tick=None, slot=None, grammar="extended"):
    arithmetic = CheckScores(mode, record, tick, slot) if mode != "plain" else None
    learner = Learner(grammar, seed, arithmetic=arithmetic)
    states = []
    for batch in batches:
        if arithmetic:
            arithmetic.prepare(learner, batch)
        learner.learn(batch)
        states.append(json.loads(json.dumps(learner.state())))
    law = learner.law()
    vote = 0
    rules = learner.rules()
    for n in range(32):
        ones = sum((x >> n) & 1 for x in rules)
        vote |= int(ones > 32 or (ones == 32 and (law >> n) & 1)) << n
    model = {
        "ticks": learner.tact,
        "formula": learner.genes[learner.leader()],
        "raw": learner.raw(),
        "effective": law,
        "vote": vote,
        "known_mask": learner.mask,
        "locked": learner.lock,
        "forks": learner.forks(),
    }
    return {
        "model": model,
        "states": states,
        "event": arithmetic.event if arithmetic else None,
    }


def fit(
    text,
    seed,
    *,
    mode="hybrid",
    record=None,
    tick=None,
    slot=None,
    engine="rust",
    states=False,
    grammar="extended",
):
    """An observed word replaces only the first arithmetic attempt at the supplied position."""
    if (
        type(seed) is not int
        or not 0 <= seed < 1 << 64
        or mode not in MODES
        or engine not in ("rust", "python")
        or grammar not in ("extended", "counting")
    ):
        raise ValueError("Invalid seed, mode or engine")
    batches = observations(text)
    args = ["fit", seed, mode]
    if record is not None:
        if "trial" in record:
            record = record["trial"]["event"]
        recorded = from_event(record)
        if mode not in ("triada", "hybrid") or len(record["after"]) != 4:
            raise ValueError(
                "Replay requires four recorded channels and triada or hybrid mode"
            )
        if (
            type(tick) is not int
            or not 1 <= tick <= len(batches)
            or type(slot) is not int
            or not 0 <= slot < 64
        ):
            raise ValueError(
                "Provide the recorded tick (1..N) and pre-selection slot (0..63)"
            )
        args.extend(
            [tick, slot, *record["operands"], record["limit"], *record["after"]]
        )
    elif tick is not None or slot is not None:
        raise ValueError("Coordinates require a recorded event")
    if states:
        args.append("--states")
    if grammar == "counting":
        args.append("--counting")
    if engine == "rust":
        result = json.loads(rust(*args, data=text))
    else:
        result = python_run(seed, batches, mode, record, tick, slot, grammar)
        if not states:
            result.pop("states")
    if record is not None:
        result["recorded_audit"] = recorded
        result["position"] = {"tick": tick, "slot": slot}
    result["input"] = {"seed": seed, "observations_sha256": digest(batches)}
    result["mode"] = mode
    result["engine"] = engine
    result["grammar"] = grammar
    return result


def demo_python():
    rule, seed, batches, row = fixture(22)
    single = json.loads((SAMPLE / "triada.json").read_text())["trial"]["event"]
    coherent = dict(single, after=[9, 9, 9, 9])
    output = {}
    for name, mode, event in [
        ("reference", "plain", None),
        ("range", "range", single),
        ("triada", "triada", single),
        ("hybrid", "hybrid", single),
        ("coherent_triada", "triada", coherent),
        ("coherent_hybrid", "hybrid", coherent),
    ]:
        run = python_run(seed, batches, mode, event, 1, 22)
        trace = run.pop("states")
        if name == "reference":
            baseline = trace
        first = next(
            (i for i, (a, b) in enumerate(zip(trace, baseline), 1) if a != b), None
        )
        output[name] = {
            "future": future(row, rule, run["model"]["effective"]),
            "first_divergence": first,
            "run": run,
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source", nargs="?", help="Observation CSV, '-' for stdin. Omit for demo."
    )
    parser.add_argument("--engine", choices=("rust", "python"), default="rust")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--mode", choices=MODES, default="hybrid")
    parser.add_argument("--event", type=Path)
    parser.add_argument("--tick", type=int)
    parser.add_argument("--slot", type=int)
    parser.add_argument("--states", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.source is None:
        if (
            args.event
            or args.seed is not None
            or args.tick is not None
            or args.slot is not None
            or args.states
            or args.mode != "hybrid"
        ):
            parser.error("Provide an observation CSV for custom replay")
        report = json.loads(rust("demo")) if args.engine == "rust" else demo_python()
        if not args.json:
            print(
                f"VEER + TRIADA   /   {args.engine}   /   simulated faults, 12 ticks, 8 x 512 held-out bits"
            )
            print(
                f"{'case':20} {'decoded':>8} {'retry':>8} {'used':>8} {'first diff':>12} {'future':>12}"
            )
            for name, res in report.items():
                ev = res["run"]["event"]
                decoded = ev["audit"]["decoded"] if ev else "-"
                retry = ("no" if ev["accepted"] else "yes") if ev else "-"
                used = ev["used"] if ev else "-"
                print(
                    f"{name:20} {decoded:>8} {retry:>8} {used:>8} {res['first_divergence'] or '-':>12} {res['future']:>7}/4096"
                )
            return
    else:
        if args.seed is None:
            parser.error("Specify the learner --seed")
        text = (
            sys.stdin.read()
            if args.source == "-"
            else Path(args.source).read_text(encoding="utf-8-sig")
        )
        record = (
            json.loads(args.event.read_text(encoding="utf-8-sig"))
            if args.event
            else None
        )
        report = fit(
            text,
            args.seed,
            mode=args.mode,
            record=record,
            tick=args.tick,
            slot=args.slot,
            engine=args.engine,
            states=args.states,
        )
    print(json.dumps(report, ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        ArithmeticError,
        subprocess.TimeoutExpired,
    ) as exc:
        sys.exit(f"Replay error: {exc}")
