"""Checked score accumulation for the isolated integration stand."""

from copy import deepcopy
from dataclasses import dataclass

from triada.rns import RNS

CHECKED = RNS(4)
PLAIN = RNS(4, False)
MODES = ("integer", "duplicate", "three", "range", "triada")


class ArithmeticFault(ArithmeticError):
    """Both attempts failed. The caller must not publish the mutated state."""


@dataclass(frozen=True)
class Fault:
    tick: int
    position: int
    channel: int
    kind: str = "single"
    delta: int = 1

    def __post_init__(self):
        if any(type(n) is not int for n in (self.tick, self.position, self.channel)):
            raise ValueError("Invalid coordinates")
        if not (
            1 <= self.tick <= 128 and 0 <= self.position < 64 and 0 <= self.channel < 4
        ):
            raise ValueError("Fault outside experiment")
        if self.kind not in ("single", "persistent", "common", "coherent"):
            raise ValueError("Unknown fault")
        if (
            type(self.delta) is not int
            or not 1 <= self.delta < CHECKED.moduli[self.channel]
        ):
            raise ValueError("Invalid change")


def valid(word):
    return (
        len(word) == 4
        and all(type(v) is int and 0 <= v < m for v, m in zip(word, CHECKED.moduli))
        and CHECKED.consistent(word)
    )


class Accumulator:
    def __init__(self, mode, fault=None):
        if mode not in MODES:
            raise ValueError("Unknown arithmetic")
        if fault and (
            (mode in ("integer", "duplicate") and fault.channel != 0)
            or (mode in ("three", "range") and fault.channel == 3)
        ):
            raise ValueError("Channel does not exist")
        self.mode, self.fault = mode, fault
        self.detected = self.retried = self.injected = 0
        self.event = None

    def scores(self, current, memory, tick, limit):
        if len(current) != len(memory) or not 0 <= limit < CHECKED.M:
            raise ValueError("Invalid score vector or bound")
        return [
            self.score(
                x,
                y,
                limit,
                self.fault
                if self.fault and self.fault.tick == tick and self.fault.position == j
                else None,
            )
            for j, (x, y) in enumerate(zip(current, memory))
        ]

    def score(self, a, b, limit, fault=None):
        if (
            type(a) is not int
            or type(b) is not int
            or a < 0
            or b < 0
            or max(a, b) > limit
        ):
            raise ValueError("Operands outside input bounds")
        if not 0 <= limit < CHECKED.M or a > limit - b:
            raise ValueError("Score outside supported range")
        for attempt in range(2):
            active = fault is not None and (not attempt or fault.kind == "persistent")
            x = a
            if active:
                self.injected += 1
                if fault.kind == "common":
                    x = a + 1 if a + b < limit else max(0, a - 1)
            if self.mode in ("duplicate", "integer"):
                result = x + b
                prior = [result]
                if active and fault.kind != "common":
                    result += fault.delta
                word = [result]
                ok = self.mode == "integer" or result == b + x
            else:
                rns = CHECKED if self.mode == "triada" else PLAIN
                prior = list(rns.add(rns.to_rns(x), rns.to_rns(b)))
                word = prior[:]
                if active and fault.kind == "coherent":
                    word = list(rns.to_rns(x + b + 1 if x + b < limit else x + b - 1))
                elif active and fault.kind != "common":
                    c = fault.channel
                    word[c] = (word[c] + fault.delta) % rns.moduli[c]
                ok = self.mode != "triada" or valid(word)
                result = rns.from_rns(word) if ok else None
                if self.mode != "three":
                    ok = ok and result <= limit
            if active and not attempt:
                self.event = {
                    "operands": [a, b],
                    "expected": a + b,
                    "before": prior,
                    "after": word,
                    "accepted": ok,
                    "firstValue": result,
                    "limit": limit,
                }
            if ok:
                if fault and self.event is not None:
                    self.event["used"] = result
                return result
            self.detected += 1
            if not attempt:
                self.retried += 1
        raise ArithmeticFault("Repeated arithmetic mismatch")


def checked_step(model, batch):
    # Only a failed second attempt requires rollback. No external state is published.
    snapshot = (
        deepcopy(model.__dict__)
        if model.arithmetic
        and model.arithmetic.fault
        and (model.arithmetic.fault.tick == model.tact + 1)
        else None
    )
    try:
        return model.learn(batch)
    except ArithmeticFault:
        if snapshot is None:
            raise
        monitor = model.arithmetic
        model.__dict__.update(snapshot)
        model.arithmetic = monitor
        raise
