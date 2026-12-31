"""How often does VEER guess cases it has not seen? Measured against simple alternatives.

Families: every possible rule of three inputs; rules of five inputs that programs really use;
and random rules, where nothing can beat a coin. Truth is used only for scoring.
"""
import random
from concurrent.futures import ProcessPoolExecutor

RULES = {
    "all on": lambda *x: all(x), "any on": lambda *x: any(x), "majority": lambda *x: sum(x) > 2,
    "at least two": lambda *x: sum(x) >= 2, "exactly one": lambda *x: sum(x) == 1, "parity": lambda *x: sum(x) % 2,
    "all or none": lambda *x: sum(x) in (0, 5), "choose b or c by a": lambda a, b, c, d, e: b if a else c,
    "a and (b or c)": lambda a, b, c, d, e: a and (b or c), "carry of adder": lambda a, b, c, d, e: a + b + c > 1,
    "enable and not fault": lambda a, b, c, d, e: a and not (b or c or d),
    "alarm with override": lambda a, b, c, d, e: (a or b or c) and not d,
    "a and b, or c and d": lambda a, b, c, d, e: (a and b) or (c and d),
    "two-bit equal": lambda a, b, c, d, e: a == c and b == d,
    "two-bit greater": lambda a, b, c, d, e: 2 * a + b > 2 * c + d,
    "number over 20": lambda a, b, c, d, e: 16 * a + 8 * b + 4 * c + 2 * d + e > 20,
    "divisible by 3": lambda a, b, c, d, e: (16 * a + 8 * b + 4 * c + 2 * d + e) % 3 == 0,
    "prime": lambda a, b, c, d, e: 16 * a + 8 * b + 4 * c + 2 * d + e in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31),
    "a, unless b and c": lambda a, b, c, d, e: a and not (b and c),
    "guard, then d or e": lambda a, b, c, d, e: d if (a and b) else e,
}
METHODS = ("swarm_vote", "leader", "direct_search")


def _jobs(seed, grammars=("extended", "counting")):
    rng = random.Random(seed)
    jobs = []
    for number in range(256):
        for _ in range(2):
            jobs.append(("every 3-input rule", 3, number, rng.sample(range(8), 2), rng.getrandbits(32)))
    for name, rule in RULES.items():
        table = sum(int(bool(rule(*[n >> s & 1 for s in (4, 3, 2, 1, 0)]))) << n for n in range(32))
        for _ in range(8):
            jobs.append(("rules from programs: " + name, 5, table, rng.sample(range(32), 8), rng.getrandbits(32)))
    for _ in range(96):
        jobs.append(("random 5-input rules", 5, rng.getrandbits(32), rng.sample(range(32), 8), rng.getrandbits(32)))
    for grammar in grammars:  # the same hidden cases and seeds for every grammar
        for job in jobs:
            yield (*job, grammar)


def _one(job):
    from . import hybrid
    family, width, table, hidden, seed, grammar = job
    rows = [{"in": [n >> s & 1 for s in reversed(range(width))], "out": table >> n & 1}
            for n in range(1 << width) if n not in hidden]
    found, _ = hybrid.learn(rows, seed=seed, engine="python", grammar=grammar)
    usual = int(2 * sum(r["out"] for r in rows) > len(rows))
    score = {"hidden": 0, "most_common_answer": 0, "agreed": 0, "agreed_right": 0, "fits": found["fits_observations"],
             **dict.fromkeys(METHODS, 0)}
    for case in found["unknown_cases"]:
        truth = table >> int("".join(map(str, case["in"])), 2) & 1
        score["hidden"] += 1
        score["most_common_answer"] += usual == truth
        for method in METHODS:
            score[method] += case[method] == truth
        if case["all_agree"]:
            score["agreed"] += 1
            score["agreed_right"] += case["swarm_vote"] == truth
    return f"{grammar}|{family}", score


def measure(seed=1, workers=8):
    families = {}
    with ProcessPoolExecutor(workers) as pool:
        for name, score in pool.map(_one, _jobs(seed), chunksize=8):
            for family in {name, name.split(":")[0]}:
                total = families.setdefault(family, {"runs": 0})
                total["runs"] += 1
                for key, value in score.items():
                    total[key] = total.get(key, 0) + value

    def share(total):
        percent = lambda n, of: round(100 * n / of, 1) if of else None  # noqa: E731
        return {"runs": total["runs"], "hidden_cases": total["hidden"], "fits_everything_seen": total["fits"],
                "percent_right": {m: percent(total[m], total["hidden"]) for m in (*METHODS, "most_common_answer")},
                "when_all_three_agree": {"percent_of_cases": percent(total["agreed"], total["hidden"]),
                                         "percent_right": percent(total["agreed_right"], total["agreed"])}}
    result = {"seed": seed}
    for grammar in ("extended", "counting"):
        mine = {k.split("|", 1)[1]: v for k, v in families.items() if k.startswith(grammar + "|")}
        result[grammar] = {"families": {k: share(v) for k, v in mine.items() if ":" not in k},
                           "per_program_rule": {k.split(": ")[1]: share(v)["percent_right"]
                                                for k, v in mine.items() if ":" in k}}
    return result
