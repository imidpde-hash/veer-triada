"""Recreate the saved local report from the two offline replay fixtures."""

import json
from pathlib import Path

from run import SAMPLE, fit

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"


def read(path):
    return json.loads(path.read_bytes())


def collect():
    text = (SAMPLE / "observations.csv").read_text()
    baseline = fit(text, 401088, engine="python", states=True)
    data = {}
    for name, file in [("single", "triada"), ("coherent", "coherent")]:
        record = read(SAMPLE / (file + ".json"))
        if "trial" in record:
            record = record["trial"]["event"]
        run = fit(
            text, 401088, engine="python", states=True, record=record, tick=1, slot=22
        )
        other = fit(
            text,
            401088,
            engine="python",
            states=True,
            record=record,
            tick=1,
            slot=22,
            mode="triada",
        )
        data[name] = {"word": record["after"]}
        for key, r in [("triada", other), ("hybrid", run)]:
            cells = []
            for before, after in zip(baseline["states"], r["states"]):
                cells.append(
                    [
                        int(before["genes"][i] != after["genes"][i])
                        + 2 * int(before["strength"][i] != after["strength"][i])
                        for i in range(64)
                    ]
                )
            data[name][key] = {
                "cells": cells,
                "same": sum(a==b for a,b in zip(baseline["states"],r["states"])),
                "used": r["event"]["used"],
                "lock": r["model"]["locked"],
                "rule": r["model"]["effective"],
                "future": read(SAMPLE / "demo.json")[
                    ("coherent_" if name == "coherent" else "") + key
                ]["future"],
            }
    data["model"] = [
        read(RESULTS / f)["correct"]
        for f in ("model-tests.json", "model-tests-ru.json")
    ]
    data["nodes"] = read(RESULTS / "model-final.json")["facts"]["matched_nodes"]
    return data


if __name__ == "__main__":
    page = (ROOT / "report.template.html").read_text(encoding="utf-8")
    (ROOT / "report.html").write_text(
        page.replace("/*DATA*/", json.dumps(collect(), separators=(",", ":"))),
        encoding="utf-8",
    )
