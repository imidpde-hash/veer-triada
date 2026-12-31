"""Bounded Boolean trees, serialized in prefix order. No user code execution."""

from functools import lru_cache
from itertools import combinations, product

from veer_mini import FULL

OPS = "&|^"
TERNARY = "?#"
LEAVES = "abcdeABCDE01"
MAX_NODES = 15
LITERALS = {"0": 0, "1": FULL}
for shift, name in enumerate("edcba"):
    LITERALS[name] = sum(((n >> shift) & 1) << n for n in range(32))
    LITERALS[name.upper()] = FULL ^ LITERALS[name]
# Counting leaves, proposals only: f..j = at least 1..5 of a..e are on, k..o = exactly 0..4 are on.
COUNTING = "fghijklmno"
for k, name in enumerate("fghij", 1):
    LITERALS[name] = sum((n.bit_count() >= k) << n for n in range(32))
for k, name in enumerate("klmno"):
    LITERALS[name] = sum((n.bit_count() == k) << n for n in range(32))


@lru_cache(maxsize=16384)
def evaluate(code: str) -> int:
    """Evaluate every input simultaneously, bit n is the value for n."""
    if not 1 <= len(code) <= MAX_NODES:
        raise ValueError("Invalid program length")
    stack = []
    for token in reversed(code):
        if token in LITERALS:
            stack.append(LITERALS[token])
        elif token in OPS and len(stack) >= 2:
            a, b = stack.pop(), stack.pop()
            stack.append(a & b if token == "&" else a | b if token == "|" else a ^ b)
        elif token in TERNARY and len(stack) >= 3:
            a, b, c = stack.pop(), stack.pop(), stack.pop()
            if token == "?":
                stack.append((a & b) | ((FULL ^ a) & c))
            else:
                stack.append((a & b) | (a & c) | (b & c))
        else:
            raise ValueError("Invalid program")
    if len(stack) != 1:
        raise ValueError("Invalid program")
    return stack[0]


def display(code: str) -> str:
    evaluate(code)
    labels = {"&": "AND", "|": "OR", "^": "XOR"}
    stack = []
    for token in reversed(code):
        if token in OPS:
            a, b = stack.pop(), stack.pop()
            stack.append(f"({a} {labels[token]} {b})")
        elif token in TERNARY:
            a, b, c = stack.pop(), stack.pop(), stack.pop()
            op = "IF" if token == "?" else "MAJ"
            stack.append(f"{op}({a}, {b}, {c})")
        elif token in COUNTING:
            k = "fghij".find(token) + 1 if token in "fghij" else "klmno".find(token)
            stack.append(f"{'AT_LEAST' if token in 'fghij' else 'EXACTLY'}({k} of a..e)")
        else:
            stack.append("¬" + token.lower() if token.isupper() else token)
    return stack[0]


def random_program(rng, depth=3, *, rich=False):
    if rich:
        depth = min(2, depth)
    if not depth or rng.below(5) < 2:
        return LEAVES[rng.below(len(LEAVES))]
    operators = OPS + TERNARY if rich else OPS
    op = operators[rng.below(len(operators))]
    children = 3 if op in TERNARY else 2
    return op + "".join(
        random_program(rng, depth - 1, rich=rich) for _ in range(children)
    )


def subtree_end(p, pos):
    pending = 1
    while pending:
        pending += 1 if p[pos] in OPS else 2 if p[pos] in TERNARY else -1
        pos += 1
    return pos


def splice(p, pos, branch):
    new = p[:pos] + branch + p[subtree_end(p, pos) :]
    return new if len(new) <= MAX_NODES else p


def breed(a, b, rng, *, rich=False):
    i, j = rng.below(len(a)), rng.below(len(b))
    child = splice(a, i, b[j : subtree_end(b, j)])
    for _ in range(rng.below(3)):
        child = splice(child, rng.below(len(child)), random_program(rng, 2, rich=rich))
    return child


@lru_cache(maxsize=1)
def nursery():
    """One shortest representative per truth table using <= 2 binary nodes."""
    by_rule = {evaluate(p): p for p in LEAVES}
    for size in (3, 5):
        suffixes = sorted(p for p in by_rule.values() if len(p) == size - 2)
        for op in OPS:
            for a in LEAVES:
                for b in suffixes:
                    p = op + a + b
                    by_rule.setdefault(evaluate(p), p)
    return tuple(sorted(by_rule.items(), key=lambda pair: (len(pair[1]), pair[1])))


@lru_cache(maxsize=1)
def extended_nursery():
    """Generate from grammar and variable names alone, independent of the test laws."""
    best = dict(nursery())

    def keep(code):
        rule = evaluate(code)
        old = best.get(rule)
        if old is None or len(code) < len(old):
            best[rule] = code

    for op in TERNARY:
        for leaves in product(LEAVES[:10], repeat=3):
            keep(op + "".join(leaves))
    for size in range(3, 6):
        for names in combinations(LEAVES[:5], size):
            for leaves in product(*[(c, c.upper()) for c in names]):
                for op in OPS:
                    keep(op * (size - 1) + "".join(leaves))
    return tuple(sorted(best.items(), key=lambda pair: (len(pair[1]), pair[1])))


@lru_cache(maxsize=1)
def counting_nursery():
    """The extended nursery plus the counting leaves, which replace longer codes for the same rule."""
    best = dict(extended_nursery())
    for code in COUNTING:
        rule = evaluate(code)
        if rule not in best or len(code) < len(best[rule]):
            best[rule] = code
    return tuple(sorted(best.items(), key=lambda pair: (len(pair[1]), pair[1])))


@lru_cache(maxsize=256)
def suggest_counting(mask, values, count=4):
    ranked = sorted(counting_nursery(), key=lambda pair: ((pair[0] ^ values) & mask).bit_count())
    return tuple(code for _, code in ranked[:count])


@lru_cache(maxsize=256)
def suggest_extended(mask, values, count=4):
    # No cached input rows or truth labels beyond the 32 public bit positions.
    ranked = sorted(
        extended_nursery(), key=lambda pair: ((pair[0] ^ values) & mask).bit_count()
    )
    return tuple(code for _, code in ranked[:count])


def suggest(mask, values, count=4):
    return [
        p
        for _, p in sorted(
            nursery(), key=lambda pair: ((pair[0] ^ values) & mask).bit_count()
        )[:count]
    ]
