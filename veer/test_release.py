import json
import re
import unittest
from html.parser import HTMLParser

from veer.lab import experiment, verify
from veer.web import FILES, ROOT


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.icons = []
        self.paths = []

    def handle_starttag(self, tag, attrs):
        info = dict(attrs)
        if "id" in info:
            self.ids.append(info["id"])
        if "data-icon" in info:
            self.icons.append(info["data-icon"])
        if tag in ("script", "link"):
            self.paths.append(info.get("src") or info.get("href"))


class RegressionTests(unittest.TestCase):
    def test_paired_results(self):
        import csv

        with (ROOT / "reports" / "control.csv").open() as fp:
            data = list(csv.DictReader(fp))
        metrics = json.loads((ROOT / "reports" / "control.json").read_bytes())
        self.assertEqual(len(data), 128)
        self.assertEqual(len({r["rule"] for r in data}), 128)
        for name in ("swarm", "lookup", "table"):
            for row in data:
                mask = int(row["testMask"], 2)
                self.assertEqual(mask.bit_count(), 8)
                errors = (int(row["rule"], 2) ^ int(row[name + "Rule"], 2)) & mask
                self.assertEqual(int(row[name]), 8 - errors.bit_count())
            self.assertEqual(sum(int(r[name]) for r in data), metrics[name])
        self.assertEqual(metrics["total"], 1024)
        diff = [int(r["swarm"]) - int(r["lookup"]) for r in data]
        self.assertEqual(
            [sum(v > 0 for v in diff), diff.count(0), sum(v < 0 for v in diff)],
            [metrics[k] for k in ("wins", "ties", "losses")],
        )
        self.assertEqual(sum(r["rule"] == r["swarmRule"] for r in data), 4)

    def test_cross_device_records(self):
        import hashlib

        reports = ROOT / "reports"
        runs = json.loads((reports / "devices.json").read_bytes())["runs"]
        self.assertEqual(len(runs), 4)
        self.assertEqual(len({r["label"] for r in runs}), 4)
        for r in runs:
            self.assertTrue(r["match"])
            self.assertEqual(len(r["outputs"]), 6)
            self.assertEqual(r["sources"], runs[0]["sources"])
            for name, digest in r["outputs"].items():
                self.assertEqual(
                    hashlib.sha256((reports / name).read_bytes()).hexdigest(), digest
                )
            for name, digest in r["sources"].items():
                self.assertEqual(
                    hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest
                )
            self.assertEqual(
                r["mini"],
                "35236bc69c0cbb29d4d7dc4fe23f064d0b2574f57669333bf359279b43fdec5e",
            )
            self.assertEqual(
                r["parity"],
                "365895821cbd202688da00051b1e55f42afe59841528cb8bbb788bd99be95391",
            )

    def test_local_dictionary(self):
        from veer.formula import display, extended_nursery

        docs = ROOT / "reports"
        terms = json.loads((docs / "glossary.json").read_bytes())
        self.assertEqual(len(terms), len({t["term"] for t in terms}))
        self.assertTrue(all(t["term"] and t["meaning"] for t in terms))
        formulas = json.loads((docs / "formulas.json").read_bytes())
        self.assertEqual(len(formulas), 1808)
        self.assertEqual(
            formulas,
            [
                {"code": code, "expression": display(code), "law": f"{law:032b}"}
                for law, code in extended_nursery()
            ],
        )

    def test_ui_references(self):
        page = Page()
        page.feed(FILES["/"].read_text(encoding="utf-8"))
        self.assertEqual(len(page.ids), len(set(page.ids)))
        self.assertFalse(
            {"reset", "submit", "action", "method", "elements"} & set(page.ids)
        )
        js = FILES["/app.js"].read_text(encoding="utf-8")
        self.assertFalse(set(re.findall(r'\$\("([A-Za-z0-9]+)"\)', js)) - set(page.ids))
        for path in page.paths + ["/assets/" + icon + ".svg" for icon in page.icons]:
            self.assertTrue(FILES[path].is_file(), path)

    def test_pinned_blind_and_symbolic_digests(self):
        results = [
            ({}, "f84d65e6003bcd4dacbbe8b9811cf6f764f5157728eceb1dc354af0a3ebe8b9b"),
            (
                {"world": 3},
                "131b90ac4029c6cb4e4f40fedfc37dff986489e1b6b3dbef94bd6a5097d7113b",
            ),
            (
                {"source": "logic", "mode": "formula"},
                "f844f9c0372e19be604abc0d8aac50db63aaed8236bda678007b541f29dec900",
            ),
        ]
        for config, expected in results:
            with self.subTest(config=config):
                self.assertEqual(experiment(config)["digest"], expected)

    def test_logic_after_one_tact(self):
        r = experiment({"source": "logic", "mode": "formula", "tacts": 1})
        self.assertEqual([x[0] for x in r["forks"]], [5, 10])
        self.assertEqual(r["seen"], 30)
        self.assertEqual(r["rawHits"], 32)
        self.assertEqual(r["frames"][0]["crystals"], 0)
        self.assertEqual(r["score"]["hits"], 512)
        self.assertGreater(r["score"]["unsupported"], 0)
        self.assertGreater(r["score"]["fan"], 0)

    def test_static_summary_matches_csv(self):
        import csv

        with (ROOT / "reports" / "summary.json").open() as fp:
            summary = json.load(fp)
        for group in ("mini", "blind"):
            with (ROOT / "reports" / (group + ".csv")).open() as fp:
                data = list(csv.DictReader(fp))
            self.assertEqual(len(data), 183)
            self.assertEqual(
                summary[group]["forecastHits"], sum(int(d["future"]) for d in data)
            )
            self.assertEqual(
                summary[group]["full"], sum(d["truth"] == d["law"] for d in data)
            )
        with (ROOT / "reports" / "holdout.csv").open() as fp:
            data = list(csv.DictReader(fp))
        self.assertEqual(len(data), summary["splits"])
        for name, result in summary["families"].items():
            group = [d for d in data if d["family"] == name]
            self.assertEqual(result["total"], len(group) * 8)
            for key in result.keys() - {"total"}:
                self.assertEqual(result[key], sum(int(d[key]) for d in group))

    def test_limits_and_no_history_loss(self):
        cfg = {
            "seed": 4294967295,
            "world": 0,
            "source": "custom",
            "mode": "formula",
            "rule": "01" * 16,
            "tacts": 128,
            "horizon": 16,
            "early": False,
        }
        r = experiment(cfg)
        self.assertEqual(len(r["frames"]), 128)
        self.assertEqual(len(r["future"]), 16)
        self.assertLess(len(json.dumps(r, indent=2).encode()), 1048576)
        self.assertTrue(verify(r))

    def test_data_replay(self):
        reference = experiment({"world": 3})
        sequence = [reference["initial"]] + [f["row"] for f in reference["frames"]]
        sequence.extend(f["actual"] for f in reference["future"])
        replay = experiment({"source": "rows", "rows": sequence, "holdout": 8})
        self.assertEqual(reference["frames"], replay["frames"])
        self.assertEqual(reference["future"], replay["future"])
        self.assertEqual(reference["chain"], replay["chain"])
        self.assertIsNone(replay["truth"])

    def test_shock_is_not_hidden_from_errors(self):
        r = experiment({"source": "switch", "change": 16, "tacts": 40})
        self.assertEqual(r["frames"][16]["errors"], 64)
        self.assertEqual(len(r["frames"][16]["thawed"]), 26)
        self.assertEqual(r["frames"][15]["crystals"], 32)
        self.assertEqual(r["frames"][16]["crystals"], 6)
        self.assertEqual(r["truthHits"], 29)
