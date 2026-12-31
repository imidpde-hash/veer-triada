"""Observe -> hypothesize -> ask the most useful next question -> keep the shortest exact law."""

from bridge import Accumulator, checked_step
from veer.engine import Learner
from veer.formula import evaluate, suggest_extended


def slot(row: int) -> int:
    """Pins I0..I3 become VEER inputs a, b, c, d; input e is always 0."""
    return sum((row >> i & 1) << (4 - i) for i in range(4))


def exact_programs(learner, mask, values):
    """Programs of the swarm that explain every observation without the crystal layer."""
    return sorted(
        {p for p in learner.genes if not (evaluate(p) ^ values) & mask},
        key=lambda p: (len(p), p),
    )


def recover_cell(box, seed=42, *, ticks=300, polish=30, restarts=16, fault=None, mode="triada"):
    """Observe every reachable row, then let swarms search for a short exact law.

    A swarm that converged on a wrong family is replaced by a new one with the next
    seed. "program" is None when no swarm found an exact formula: the caller then has
    to fall back to the observed table.
    """
    rows = box.rows()
    batch = [(slot(r), box.query(r)) for r in rows]
    mask = sum(1 << n for n, _ in batch)
    values = sum(v << n for n, v in batch)
    library = suggest_extended(mask, values, 1)[0]
    found = tick_found = None
    alarms = 0
    for attempt in range(restarts):
        learner = Learner("extended", seed + attempt, arithmetic=Accumulator(mode, fault))
        for tick in range(1, ticks + 1):
            checked_step(learner, batch)
            programs = exact_programs(learner, mask, values)
            if programs and (found is None or len(programs[0]) < len(found)):
                found, tick_found = programs[0], tick
            if found and tick >= tick_found + polish:
                break
        alarms += learner.arithmetic.detected
        if found:
            break
    return {
        "program": found,
        "tick": tick_found,
        "swarms": attempt + 1,
        "table": {r: v for r, (_, v) in zip(rows, batch)},
        "library_exact": not (evaluate(library) ^ values) & mask,
        "alarms": alarms,
        "state": learner.state(),
    }


def probe_order(box, truth_rows, strategy, seed, ticks=2):
    """How many questions until the current best law is right on every row and stays right.

    truth_rows is used only to score the finished run, never to choose a question.
    """
    from veer_mini import SplitMix64

    rng = SplitMix64(seed)
    left = box.rows()
    learner = Learner("extended", seed) if strategy.startswith("veer") else None
    seen, history = [], []
    votes = {r: 0 for r in left}
    while left:
        if strategy == "veer-active" and seen:
            row = min(left, key=lambda r: (abs(votes[r] - 32), r))
        else:
            row = left[rng.below(len(left))]
        left.remove(row)
        seen.append((slot(row), box.query(row)))
        mask = sum(1 << n for n, _ in seen)
        values = sum(v << n for n, v in seen)
        if learner:
            for _ in range(ticks):
                learner.learn(seen)
            law = learner.law()
            rules = learner.rules()
            votes = {r: sum(w >> slot(r) & 1 for w in rules) for r in left}
        else:
            law = evaluate(suggest_extended(mask, values, 1)[0])
        law = law & ~mask | values  # every method may remember what it has already seen
        history.append(all((law >> slot(r) & 1) == v for r, v in truth_rows.items()))
    wrong = [i for i, ok in enumerate(history) if not ok]
    return wrong[-1] + 2 if wrong else 1
