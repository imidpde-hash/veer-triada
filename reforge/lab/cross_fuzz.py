"""Rust against Python on invented observation files. Runs inside a container, kit read-only at /kit."""
import json
import random
import sys
import time
from multiprocessing import Pool

sys.dont_write_bytecode = True
sys.path.insert(0, "/kit")
import run as kit  # noqa: E402
from compare import compare  # noqa: E402

MODES = ("plain", "range", "triada", "hybrid")


def stream(rng):
    law, rows = rng.getrandbits(32), ["tick,hood,bit,count"]
    for tick in range(1, rng.randint(1, 10) + 1):
        if rng.random() < 0.15:
            law = rng.getrandbits(32)
        for n in rng.sample(range(32), rng.randint(1, 32)):
            rows.append(f"{tick},{n},{law >> n & 1},{rng.choice((1, 1, 2, 9, 120))}")
    return "\n".join(rows) + "\n"


def broken(rng):
    text = list(stream(rng)[:rng.choice((60, 120, 400))])
    for _ in range(rng.randint(1, 4)):
        i = rng.randrange(len(text))
        char = rng.choice("0123456789,-+ \n\r\t.x\x0b\u0661")
        text[i:i + rng.choice((0, 1, 1))] = [char]
    return "".join(text)


def verdict(text, seed, mode, grammar="extended"):
    """What each language does with the raw text: its final model, or None if it refuses."""
    try:
        python = kit.python_run(seed, kit.observations(text), mode, grammar=grammar)["model"]
    except (ValueError, ArithmeticError):
        python = None
    try:
        rust = json.loads(kit.rust("fit", seed, mode, *(["--counting"] if grammar == "counting" else []),
                                   data=text))["model"]
    except ValueError:
        rust = None
    return python, rust


def worker(job):
    seed, seconds = job
    rng, end = random.Random(seed), time.monotonic() + seconds
    done = {"identical_histories": 0, "states_compared": 0, "broken_files": 0, "both_accepted": 0}
    findings, kinds = [], {}
    while time.monotonic() < end:
        mode, model_seed, grammar = rng.choice(MODES), rng.getrandbits(64), rng.choice(("extended", "counting"))
        text = stream(rng)
        a, b = (kit.fit(text, model_seed, mode=mode, engine=e, states=True, grammar=grammar) for e in ("python", "rust"))
        if not compare(a, b)["ok"]:
            findings.append({"kind": "different learning", "seed": model_seed, "mode": mode, "text": text})
        done["identical_histories"] += 1
        done["states_compared"] += len(a["states"])
        for _ in range(4):
            text = broken(rng)
            python, rust = verdict(text, model_seed, mode, grammar)
            done["broken_files"] += 1
            done["both_accepted"] += python is not None and rust is not None
            if python != rust:
                shape = (python is None, rust is None)
                odd = "".join(sorted(set(text) - set("tick,hood,bit,count\n0123456789")))
                kinds[shape, odd] = kinds.get((shape, odd), 0) + 1
                if kinds[shape, odd] > 1:
                    continue
                lines, i = text.split("\n"), 1
                while i < len(lines):  # shrink: drop lines while the same disagreement stays
                    shorter = lines[:i] + lines[i + 1:]
                    p, r = verdict("\n".join(shorter), model_seed, mode)
                    if p != r and (p is None, r is None) == shape:
                        lines = shorter
                    else:
                        i += 1
                text = "\n".join(lines)
                findings.append({"kind": "both accept, different result" if shape == (False, False)
                                 else "only one accepts", "python": "refuses" if python is None else "accepts",
                                 "rust": "refuses" if rust is None else "accepts", "text": text})
    done["files_judged_differently"] = sum(kinds.values())
    return done, findings


if __name__ == "__main__":
    seconds, seed, jobs = int(sys.argv[1]), int(sys.argv[2]), 6
    with Pool(jobs) as pool:
        results = pool.map(worker, [(seed * 1000 + i, seconds) for i in range(jobs)])
    total = {k: sum(r[0][k] for r in results) for k in results[0][0]}
    unique = {}
    for f in sorted((f for r in results for f in r[1]), key=lambda f: len(f["text"])):
        odd = "".join(sorted(set(f["text"]) - set("tick,hood,bit,count\n0123456789")))
        unique.setdefault((f["kind"], f.get("python"), odd), f)
    print(json.dumps({**total, "disagreements": list(unique.values())[:10]}))
