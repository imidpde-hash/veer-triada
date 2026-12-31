"""Differential fuzzing: invent inputs until the original and the rebuild disagree.

Starts from known cases, changes them (edge values, wrong types, missing fields), runs both
programs and shrinks the first input of each disagreement to a small one. It RUNS both programs.
Finding nothing is evidence, not proof.
"""
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor

from .oracle import _run

EDGES = [0, 1, -1, 2, 3, 7, 8] + [s * (2 ** k + d) for k in (4, 8, 16, 31, 32, 63, 64) for d in (-1, 0, 1) for s in (1, -1)]
ODD = [None, True, False, "", "1", 1.0, 0.5, [], {}, 10 ** 30]


# Line ends, spaces, quotes, letters that change length with their case, digits outside ASCII, an emoji.
CHARS = ["\n", "\r\n", "\t", "\0", "\x1f", " ", "\xa0", "\x85", "\u2028", "\u200b", '"', "'", "\\", "/", "|", ",", ".", ":",
         "-", "_", "#", "%", "$", "(", "[", "{", "<", "0", "9", "-1", "a", "Z", "\xdf", "\u0130", "\u0301", "\u0436",
         "\u0663", "\xb2", "\u4e2d", "\U0001f600"]


def vary_text(old, pool, rng):
    """One to three small changes. pool: known texts, a source of words the program reacts to."""
    text = old
    for _ in range(rng.choice((1, 1, 2, 3))):
        i, j = sorted((rng.randint(0, len(text)), rng.randint(0, len(text))))
        j, other = min(j, i + 12), rng.choice(pool)
        k = rng.randint(0, len(other))
        piece = rng.choice((rng.choice(CHARS), rng.choice(CHARS), other[k:k + rng.randint(1, 12)], text[i:j]))
        if not text:
            text = piece or rng.choice(CHARS)
            continue
        text = rng.choice((text[:i] + text[j:], text[:i] + piece + text[i:], text[:i] + piece + text[j:],
                           text[:i] + text[i:j].swapcase() + text[j:], text[:i] + other[k:], text[:i]))
    return text


def _paths(value, path=()):
    yield path
    if isinstance(value, dict):
        for key in value:
            yield from _paths(value[key], path + (key,))
    elif isinstance(value, list):
        for index in range(len(value)):
            yield from _paths(value[index], path + (index,))


def _get(value, path):
    for step in path:
        value = value[step]
    return value


def _put(case, path, new):
    case = json.loads(json.dumps(case))
    if not path:
        return new
    _get(case, path[:-1])[path[-1]] = new
    return case


def _drop(case, path):
    case = json.loads(json.dumps(case))
    del _get(case, path[:-1])[path[-1]]
    return case


def mutate(case, seeds, rng):
    """One to three changes; mostly keeps the shape valid so that real behaviour is reached."""
    for _ in range(rng.choice((1, 1, 2, 3))):
        path = rng.choice(list(_paths(case)))
        old, roll = _get(case, path), rng.random()
        if path and roll < 0.05:
            case = _drop(case, path)
        elif roll < 0.12:
            case = _put(case, path, rng.choice(ODD))
        elif isinstance(old, bool):
            case = _put(case, path, not old)
        elif isinstance(old, int):
            new = rng.choice([rng.choice(EDGES), old + rng.choice((-1, 1)), -old, old * 2, rng.randint(-300, 300),
                              rng.getrandbits(rng.choice((8, 16, 32, 64, 70)))])
            case = _put(case, path, new)
        elif isinstance(old, str) and rng.random() < 0.6:
            case = _put(case, path, vary_text(old, [old], rng))
        else:  # take the same place from another known case
            try:
                case = _put(case, path, _get(rng.choice(seeds), path))
            except (KeyError, IndexError, TypeError):
                pass
    return case


def _simpler(case):
    paths = sorted(_paths(case), key=len)
    for path in paths[1:]:
        yield _drop(case, path)
    for path in paths:
        old = _get(case, path)
        if isinstance(old, int) and not isinstance(old, bool):
            for new in (0, 1, 128, 255, 256, old >> 32, old >> 8, old // 2, old - 1 if old > 0 else old + 1):
                if abs(new) < abs(old):
                    yield _put(case, path, new)


def fuzz(original, rebuilt, seeds, seconds=30, seed=1, workers=8, timeout=10, max_findings=5):
    if not seeds:
        raise ValueError("at least one known case is needed to start from")
    rng, seen, findings, ran, both_failed = random.Random(seed), set(), [], 0, 0
    key = lambda value: json.dumps(value, sort_keys=True)  # noqa: E731

    def answer(case):
        return _run(original, case, timeout), _run(rebuilt, case, timeout)

    def kind(pair):
        """How the two disagree, so that shrinking does not slide into a different problem."""
        a, b = pair
        return None if key(a) == key(b) else ("error" in a, "error" in b)

    end = time.monotonic() + seconds
    with ThreadPoolExecutor(workers) as pool:
        while time.monotonic() < end and len(findings) < max_findings:
            batch = []
            for _ in range(workers * 20):
                case = mutate(rng.choice(seeds), seeds, rng)
                if key(case) not in seen:
                    seen.add(key(case))
                    batch.append(case)
                if len(batch) == workers * 4:
                    break
            if not batch:
                break
            for case, pair in zip(batch, pool.map(answer, batch)):
                ran += 1
                both_failed += "error" in pair[0] and "error" in pair[1]
                problem = kind(pair)
                if problem is None or len(findings) >= max_findings:
                    continue
                for _ in range(60):  # shrink: take the first simpler input that still shows this problem
                    options = list(_simpler(case))[:40]
                    better = next(((c, t) for c, t in zip(options, pool.map(answer, options))
                                   if kind(t) == problem), None)
                    if better is None:
                        break
                    case, pair = better
                if key(case) not in {key(f["input"]) for f in findings}:
                    findings.append({"input": case, "original": pair[0], "rebuilt": pair[1]})
    return {"inputs_tried": ran, "both_programs_failed": both_failed, "disagreements": len(findings),
            "findings": findings, "seed": seed}
