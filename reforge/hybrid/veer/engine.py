"""Learner with no access to the simulator, world seed or future rows."""

import hashlib
import json

from veer_mini import FULL, SplitMix64

from . import formula

SIZE = 64
ELITE = 16
REPLACE = 24


def row_bits(row):
    return f"{row:064b}"[::-1]


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def indices(mask):
    return [k for k in range(32) if mask >> k & 1]


class Learner:
    """The only training input is a batch of (neighborhood, observed bit)."""

    def __init__(self, mode, seed, *, induction=True, arithmetic=None, crystallize=True):
        self.arithmetic = arithmetic
        self.crystallize = crystallize
        if mode not in ("table", "formula", "extended", "counting"):
            raise ValueError("Unknown learner")
        self.rng = SplitMix64(seed)
        self.mode = mode
        self.symbolic = mode in ("formula", "extended", "counting")
        self.rich = mode in ("extended", "counting")
        self.induction = induction and self.symbolic
        self.genes = [
            (
                formula.random_program(self.rng, rich=self.rich)
                if self.symbolic
                else self.rng.bits(32)
            )
            for _ in range(SIZE)
        ]
        self.strength = [0] * SIZE
        self.mask = self.values = self.lock = self.tact = self.clean = 0
        self.counts = [0] * 32
        self.streak = [0] * 32

    def state(self):
        return {
            "mode": self.mode,
            "induction": self.induction,
            "rng": self.rng.s,
            "genes": self.genes,
            "strength": self.strength,
            "mask": self.mask,
            "values": self.values,
            "lock": self.lock,
            "tact": self.tact,
            "clean": self.clean,
            "counts": self.counts,
            "streak": self.streak,
        }

    def raw_rules(self):
        return (
            [formula.evaluate(p) for p in self.genes]
            if self.symbolic
            else self.genes[:]
        )

    def rules(self):
        # Crystal is an explicit exception layer, not a rewrite of the tree.
        return [(r & ~self.lock) | (self.values & self.lock) for r in self.raw_rules()]

    def leader(self):
        raw = self.raw_rules()
        rules = self.rules()
        return min(
            range(SIZE),
            key=lambda i: (
                ((rules[i] ^ self.values) & self.mask).bit_count(),
                ((raw[i] ^ self.values) & self.mask).bit_count(),
                len(self.genes[i]) if self.symbolic else 0,
                -self.strength[i],
                self.genes[i],
                i,
            ),
        )

    def law(self):
        return self.rules()[self.leader()]

    def raw(self):
        return self.raw_rules()[self.leader()]

    def forks(self):
        rules = self.rules()
        out = []
        for n in indices(FULL ^ self.mask):
            ones = sum((w >> n) & 1 for w in rules)
            out.append([n, ones, SIZE - ones])
        return out

    def learn(self, batch):
        """Train on one complete transition, rejecting inconsistent batches."""
        touched, bits = 0, 0
        freq = [0] * 32
        for n, value in batch:
            if (
                type(n) is not int
                or type(value) is not int
                or not 0 <= n < 32
                or value not in (0, 1)
            ):
                raise ValueError("Invalid observation")
            flag = 1 << n
            if touched & flag and ((bits >> n) & 1) != value:
                raise ValueError(f"Окрестность {n:05b} за один такт дала и 0, и 1")
            touched |= flag
            bits |= value << n
            freq[n] += 1
        if not touched:
            raise ValueError("Empty observations")

        # Capture the population's predictions before exposing the answers.
        previous = self.rules()
        old_lock = self.lock
        changed = (bits ^ self.values) & touched & self.mask
        thawed = changed & old_lock
        self.lock &= ~changed
        self.mask |= touched
        self.values = (self.values & ~touched) | bits
        for n in indices(touched):
            if changed >> n & 1:
                self.streak[n] = self.counts[n] = 0
            self.counts[n] += freq[n]

        now = [sum(freq[n] for n in indices((w ^ bits) & touched)) for w in previous]
        memory = [((w ^ self.values) & self.mask).bit_count() for w in previous]
        if self.arithmetic is None:
            surprise = [a + b for a, b in zip(now, memory)]
        else:
            surprise = self.arithmetic.scores(now, memory, self.tact + 1, len(batch) + 32)
        strength = self.strength
        base = sum(freq) + 32
        for i, surprise_i in enumerate(surprise):
            strength[i] += base - surprise_i - (strength[i] >> 2)
        raw = self.raw_rules()
        if self.symbolic:
            # Even a perfectly guarded program must compete on its unguarded behavior.
            order = sorted(
                range(SIZE),
                key=lambda i: (
                    ((raw[i] ^ self.values) & self.mask).bit_count(),
                    surprise[i],
                    len(self.genes[i]),
                    -strength[i],
                    self.genes[i],
                    i,
                ),
            )
        else:
            order = sorted(
                range(SIZE), key=lambda i: (-strength[i], surprise[i], previous[i], i)
            )
        top = order[:ELITE]
        for n in indices(self.mask & ~self.lock):
            votes = sum(((previous[i] ^ self.values) >> n & 1) == 0 for i in top)
            self.streak[n] = self.streak[n] + 1 if votes >= 12 else 0
            if self.crystallize and self.streak[n] >= 3:
                self.lock |= 1 << n

        proposer = (formula.suggest_counting if self.mode == "counting"
                    else formula.suggest_extended if self.rich else formula.suggest)
        proposals = proposer(self.mask, self.values) if self.induction else []
        for j, slot in enumerate(order[-REPLACE:]):
            a = top[self.rng.below(ELITE)]
            b = top[self.rng.below(ELITE)]
            if j < len(proposals):
                child = proposals[j]
            elif self.symbolic:
                child = formula.breed(
                    self.genes[a], self.genes[b], self.rng, rich=self.rich
                )
            else:
                cross = self.rng.bits(32)
                child = (self.genes[a] & cross) | (self.genes[b] & ~cross)
                for _ in range(self.rng.below(3)):
                    child ^= 1 << self.rng.below(32)
            self.genes[slot] = child
            strength[slot] = (strength[a] + strength[b]) >> 1
        if not self.symbolic:
            self.genes = self.rules()
        self.tact += 1
        self.clean = self.clean + 1 if not surprise[order[0]] else 0
        return {
            "thawed": indices(thawed),
            "locked": indices(self.lock & ~old_lock),
            "changed": indices(changed),
            "topErrors": now[order[0]],
        }

    def mature(self):
        return self.clean >= 5 and self.mask == self.lock
