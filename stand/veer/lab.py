"""Observation streaming, independent rollout, scoring and reproducible reports."""

from veer_mini import FULL, SplitMix64, make_reality, neighborhoods, step

from . import VERSION
from .engine import Learner, canonical, digest, row_bits
from .formula import display

DEFAULTS = {
    "mode": "table",
    "source": "demo",
    "world": 7,
    "seed": 42,
    "tacts": 64,
    "horizon": 8,
    "early": True,
}
EXTRAS = {
    "demo": {},
    "logic": {},
    "parity": {},
    "switch": {"change": 16},
    "custom": {"rule": None},
    "rows": {"rows": None, "holdout": 0},
}


class InvalidDocument(ValueError):
    """A JSON document does not conform to the public experiment format."""


def check_bits(val, length):
    return isinstance(val, str) and len(val) == length and not set(val) - {"0", "1"}


def parse_config(data):
    if not isinstance(data, dict):
        raise InvalidDocument("Ожидается объект JSON")
    cfg = {**DEFAULTS, **data}
    src = cfg["source"]
    if (
        not isinstance(src, str)
        or src not in EXTRAS
        or cfg["mode"] not in ("table", "formula", "extended")
    ):
        raise ValueError("Неизвестный режим или источник")
    if set(cfg) - DEFAULTS.keys() - EXTRAS[src].keys():
        raise ValueError("Лишние параметры эксперимента")
    cfg = {**EXTRAS[src], **cfg}
    for key, lo, hi in (
        ("seed", 0, FULL),
        ("world", 0, FULL),
        ("horizon", 1, 16),
        ("tacts", 1, 128),
        ("change", 1, cfg["tacts"] - 1 if type(cfg["tacts"]) is int else 0),
        ("holdout", 0, 16),
    ):
        if key in cfg and (type(cfg[key]) is not int or not lo <= cfg[key] <= hi):
            raise ValueError(f"{key} — целое число от {lo} до {hi}")
    if type(cfg["early"]) is not bool:
        raise ValueError("early — только true или false")
    if src == "custom" and not check_bits(cfg["rule"], 32):
        raise ValueError("Закон должен содержать ровно 32 бита")
    if src == "rows":
        rows = cfg["rows"]
        if (
            not isinstance(rows, list)
            or not 2 <= len(rows) <= 129
            or not all(check_bits(r, 64) for r in rows)
        ):
            raise ValueError("Введите от 2 до 129 строк по 64 бита")
        if cfg["holdout"] > len(rows) - 2:
            raise ValueError("Оставьте минимум две строки для обучения")
        cfg["tacts"] = len(rows) - 1 - cfg["holdout"]
        if cfg["holdout"]:
            cfg["horizon"] = cfg["holdout"]
        cfg["early"] = False
        cfg["world"] = 0
    if src == "switch":
        cfg["early"] = False
    return cfg


def environment(cfg):
    src = cfg["source"]
    if src == "rows":
        return None, int(cfg["rows"][0][::-1], 2)
    if src in ("demo", "switch"):
        return make_reality(cfg["world"], 64)
    row = SplitMix64(cfg["world"]).bits(64)
    if src == "custom":
        return int(cfg["rule"], 2), row
    if src == "parity":
        return sum((n.bit_count() & 1) << n for n in range(32)), row
    # Simulator defined independently from the program library.
    rule = sum((((n >> 4) ^ (((n >> 2) | n) & 1)) & 1) << n for n in range(32))
    return rule, row


def snapshot(s, row, prediction, events, chain):
    rules = s.rules()
    leader = s.leader()
    votes = [sum(w >> i & 1 for w in rules) for i in range(32)]
    raw = s.raw_rules()[leader]
    effective = rules[leader]
    return {
        "tact": s.tact,
        "row": row_bits(row),
        "prediction": row_bits(prediction),
        "errors": (prediction ^ row).bit_count(),
        "seen": s.mask.bit_count(),
        "crystals": s.lock.bit_count(),
        "mask": s.mask,
        "lock": s.lock,
        "values": s.values,
        "votes": votes,
        "counts": s.counts[:],
        "streak": s.streak[:],
        "clean": s.clean,
        "law": f"{effective:032b}",
        "raw": f"{raw:032b}",
        "program": display(s.genes[leader]) if s.symbolic else None,
        "unique": len(set(rules)),
        "leader": leader,
        "support": rules.count(effective),
        "hash": chain,
        **events,
    }


def forecast(s, row, horizon):
    """Free-running rollout. Neither labels nor the simulator are passed here."""
    law = s.law()
    forecasts = {}
    for rule in s.rules():
        forecasts[rule] = forecasts.get(rule, 0) + 1
    worlds = dict.fromkeys(forecasts, row)
    future = []
    uncertain = 0
    for _ in range(horizon):
        hoods = neighborhoods(row, 64)
        row = step(law, hoods)
        # Mark reliance on unseen transitions, even if all hypotheses agree.
        unknown = sum(
            1 << i
            for i, n in enumerate(hoods)
            if not (s.mask >> n & 1)
            or any((uncertain >> ((i + j) % 64)) & 1 for j in range(-2, 3))
        )
        uncertain = unknown
        for w, r in worlds.items():
            worlds[w] = step(w, neighborhoods(r, 64))
        votes = [
            sum(((r >> i) & 1) * forecasts[w] for w, r in worlds.items())
            for i in range(64)
        ]
        future.append(
            {"prediction": row_bits(row), "votes": votes, "unknown": row_bits(unknown)}
        )
    return future


def grade(future, rule, row, holdout):
    """Score only after all predictions have been committed."""
    hits = total = fan = unsupported = 0
    for i, f in enumerate(future):
        fan += sum(0 < v < 64 for v in f["votes"])
        unsupported += f["unknown"].count("1")
        if rule is not None:
            row = step(rule, neighborhoods(row, 64))
            actual = row_bits(row)
        else:
            actual = holdout[i] if holdout else None
        f["actual"] = actual
        if actual is not None:
            hits += sum(a == b for a, b in zip(actual, f["prediction"]))
            total += 64
    return {
        "hits": hits if total else None,
        "total": total,
        "fan": fan,
        "unsupported": unsupported,
    }


def experiment(data):
    cfg = parse_config(data)
    rule, row = environment(cfg)
    initial = row_bits(row)
    s = Learner(cfg["mode"], cfg["seed"])
    # Maintain byte-identical reports for the two original engines.
    version = (
        VERSION if cfg["mode"] == "extended" or cfg["source"] == "parity" else "1.0.0"
    )
    chain = digest([version, initial, s.state()])
    frames = []
    for t in range(1, cfg["tacts"] + 1):
        hoods = neighborhoods(row, 64)
        prediction = step(s.law(), hoods)
        if cfg["source"] == "switch" and t == cfg["change"] + 1:
            rule ^= FULL
        row = step(rule, hoods) if rule is not None else int(cfg["rows"][t][::-1], 2)
        try:
            events = s.learn([(n, (row >> i) & 1) for i, n in enumerate(hoods)])
        except ValueError as exc:
            raise ValueError(f"Такт {t}. {exc}") from exc
        chain = digest([chain, row, s.state()])
        frames.append(snapshot(s, row, prediction, events, chain))
        if cfg["early"] and s.mature():
            break
    future = forecast(s, row, cfg["horizon"])
    score = grade(future, rule, row, cfg.get("rows", [])[s.tact + 1 :])
    law = s.law()
    result = {
        "version": version,
        "config": cfg,
        "initial": initial,
        "frames": frames,
        "tacts": s.tact,
        "mature": s.mature(),
        "seen": s.mask.bit_count(),
        "seenHits": s.mask.bit_count() - ((law ^ s.values) & s.mask).bit_count(),
        "law": f"{law:032b}",
        "raw": f"{s.raw():032b}",
        "program": frames[-1]["program"],
        "truth": f"{rule:032b}" if rule is not None else None,
        "truthHits": 32 - (law ^ rule).bit_count() if rule is not None else None,
        "rawHits": 32 - (s.raw() ^ rule).bit_count() if rule is not None else None,
        "forks": s.forks(),
        "future": future,
        "score": score,
        "chain": chain,
    }
    result["digest"] = digest(result)
    return result


def verify(report):
    if not isinstance(report, dict) or not isinstance(report.get("config"), dict):
        raise InvalidDocument("Нужен экспорт эксперимента ВЕЕР")
    return canonical(experiment(report["config"])) == canonical(report)
