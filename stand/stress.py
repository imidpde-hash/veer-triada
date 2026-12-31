"""Exploratory paired trials following the original fixed-position result."""

from bridge import Fault
from integration import simulate
from study import ROOT, dump, ruleset
from veer.bench import write_csv


def run(dest):
    rows = []
    for i, rule in enumerate(ruleset()[:32]):
        ref = simulate(rule, i, "reference")
        for t in range(1, 13):
            for j in range(4):
                site = (i + j * 17) % 64
                c = (i + j + t) % 3
                fault = Fault(t, site, c)
                row = {
                    "id": i,
                    "tick": t,
                    "position": site,
                    "channel": c,
                    "reference": ref["law"],
                    "refHits": ref["hits"],
                }
                for mode in ("three", "range", "triada"):
                    r = simulate(rule, i, mode, fault)
                    row[mode + "Chain"] = int(ref["trace"] == r["trace"])
                    row[mode + "Alarm"] = int(r["detected"] > 0)
                    row[mode + "Law"] = r["law"]
                    row[mode + "Hits"] = r["hits"]
                rows.append(row)
    write_csv(dest / "stress.csv", rows)
    summary = {}
    for m in ("three", "range", "triada"):
        summary[m] = {
            "total": len(rows),
            "changed": sum(1 - r[m + "Chain"] for r in rows),
            "alarms": sum(r[m + "Alarm"] for r in rows),
            "differentLaw": sum(r[m + "Law"] != r["reference"] for r in rows),
            "better": sum(r[m + "Hits"] > r["refHits"] for r in rows),
            "worse": sum(r[m + "Hits"] < r["refHits"] for r in rows),
        }
    dump(dest / "stress.json", summary)
    return summary


if __name__ == "__main__":
    print(run(ROOT / "results"))
