import csv
import hashlib
import json
import threading
import unittest
from http.client import HTTPConnection

import app
from bridge import Accumulator, ArithmeticFault, Fault, checked_step, valid
from integration import compare_case
from sensors import grade, read_rows, train
from study import ROOT, batch_for, fit, ruleset
from veer.engine import Learner, digest
from veer.formula import extended_nursery
from veer.research import control_cases, score


class StudyTests(unittest.TestCase):
    def test_device_manifest(self):
        from portable import FILES, OUTPUTS, hashes

        r = json.loads((ROOT / "results/replication.json").read_bytes())
        self.assertEqual(len(r["platforms"]), 4)
        self.assertEqual([x["matches"] for x in r["platforms"]], [10] * 4)
        self.assertEqual(r["inputs"], hashes(ROOT, FILES))
        self.assertEqual(r["outputs"], hashes(ROOT / "results", OUTPUTS))

    def test_baseline(self):
        with (ROOT / "data/reference11.csv").open() as fp:
            rows = list(csv.DictReader(fp))
        self.assertEqual(len(rows), 128)
        for i, row in enumerate(rows):
            self.assertEqual(
                {k: str(v) for k, v in score(i, int(row["rule"], 2)).items()}, row
            )

    def test_excluded(self):
        laws = ruleset()
        self.assertEqual(len(set(laws)), 128)
        self.assertFalse(
            set(laws) & (set(control_cases()) | set(dict(extended_nursery())))
        )
        self.assertEqual(laws, ruleset())

    def test_no_hidden_labels(self):
        for i in (0, 25, 95, 127):
            batch, hidden = batch_for(ruleset()[i], 301000 + 4 * i)
            twin, other = batch_for(
                ruleset()[i] ^ sum(1 << n for n in hidden), 301000 + 4 * i
            )
            self.assertEqual(hidden, other)
            self.assertEqual(batch, twin)
            self.assertEqual(fit(batch, 401000 + i), fit(twin, 401000 + i))

    def test_transfer_metrics_recomputed(self):
        with (ROOT / "results/transfer.csv").open() as fp:
            rows = list(csv.DictReader(fp))
        self.assertEqual(len(rows), 512)
        for row in rows:
            mask = int(row["testMask"], 2)
            self.assertEqual(mask.bit_count(), 8)
            rule = int(row["rule"], 2)
            for k in ("leader", "vote", "table", "lookup", "randomSearch"):
                self.assertEqual(
                    int(row[k]),
                    8 - ((rule ^ int(row[k + "Rule"], 2)) & mask).bit_count(),
                )
            votes = list(map(int, row["supportByBit31to0"].split()))[::-1]
            for c in (32, 48, 56, 64):
                bits = mask & sum(1 << n for n, v in enumerate(votes) if v >= c)
                self.assertEqual(int(row["answered" + str(c)]), bits.bit_count())
                self.assertEqual(
                    int(row["correct" + str(c)]),
                    bits.bit_count()
                    - ((rule ^ int(row["voteRule"], 2)) & bits).bit_count(),
                )

    def test_no_crystal(self):
        s = Learner("extended", 0, crystallize=False)
        for _ in range(10):
            s.learn([(0, 1)])
        self.assertEqual(s.lock, 0)


class FaultTests(unittest.TestCase):
    def test_wide_trajectory_and_prediction(self):
        from wide import demo

        simple = demo("range")
        protected = demo("triada")
        self.assertEqual(simple["trial"]["event"]["used"], 9)
        self.assertEqual(simple["trial"]["future"], 2320)
        self.assertEqual(protected["trial"]["event"]["used"], 264)
        self.assertEqual(protected["trial"]["future"], 4096)
        self.assertTrue(protected["same"])
        self.assertEqual(simple["baseline"], protected["baseline"])

    def test_wide_sweep(self):
        with (ROOT / "results/wide.csv").open() as fp:
            rows = list(csv.DictReader(fp))
        self.assertEqual(len(rows), 1440)
        self.assertEqual(sum(r["rangeUsed"] != r["expected"] for r in rows), 121)
        for r in rows:
            self.assertEqual(r["triadaMatch"], "1")
            self.assertEqual(r["triadaFuture"], r["referenceFuture"])

    def test_original_rns(self):
        self.assertEqual(
            hashlib.sha256((ROOT / "triada/rns.py").read_bytes()).hexdigest(),
            "d42c0b52270c1a7ddeaCbca02c78453c013f216e7c56e51f190e6308fd63c38d".lower(),
        )

    def test_invalid_word(self):
        for word in (
            (0, 0, 0),
            (-1, 0, 0, 0),
            (0, 0, 0, 31),
            (0, 0, 0, False),
            (0, 0, 0, 0, 0),
        ):
            self.assertFalse(valid(word))
        self.assertTrue(valid((0, 0, 2, 23)))

    def test_score_range(self):
        for mode in ("integer", "duplicate", "three", "range", "triada"):
            a = Accumulator(mode)
            for x in range(65):
                for y in range(33):
                    self.assertEqual(a.score(x, y, 96), x + y)
            for x, y in ((-1, 2), (96, 1), (4, False)):
                with self.assertRaises(ValueError):
                    a.score(x, y, 96)

    def test_rollback(self):
        a = Accumulator("triada", Fault(2, 7, 0, "persistent"))
        s = Learner("extended", 42, arithmetic=a)
        checked_step(s, [(0, 1)])
        old = digest(s.state())
        with self.assertRaises(ArithmeticFault):
            checked_step(s, [(0, 0), (1, 1)])
        self.assertEqual(old, digest(s.state()))
        self.assertEqual((a.detected, a.retried), (2, 1))

    def test_all_channels(self):
        for c in range(4):
            record = compare_case(13, "triada", c, tick=1, position=0)
            self.assertTrue(record["same"])
            self.assertEqual(record["trial"]["retried"], 1)
            self.assertEqual(record["trial"]["event"]["used"], 20)

    def test_real_effect(self):
        unguarded = compare_case(13, "three", 2, tick=1, position=0)
        self.assertFalse(unguarded["sameLaw"])
        self.assertEqual(
            (unguarded["baseline"]["hits"], unguarded["trial"]["hits"]), (4, 3)
        )
        self.assertTrue(compare_case(13, "range", 2, tick=1, position=0)["same"])

    def test_limits(self):
        for kind in ("common", "coherent"):
            result = compare_case(13, "triada", 2, kind, 1, 0)
            self.assertEqual(result["trial"]["detected"], 0)
            self.assertNotEqual(result["trial"]["event"]["used"], 20)
        blocked = compare_case(13, "triada", 2, "persistent", 1, 0)
        self.assertIsNone(blocked["trial"]["law"])
        self.assertEqual(blocked["trial"]["ticks"], 0)

    def test_stress(self):
        with (ROOT / "results/stress.csv").open() as fp:
            rows = list(csv.DictReader(fp))
        self.assertEqual(len(rows), 1536)
        self.assertEqual(len({(r["id"], r["tick"], r["position"]) for r in rows}), 1536)
        self.assertEqual(sum(r["threeLaw"] != r["reference"] for r in rows), 29)
        for r in rows:
            for k in ("triada", "range"):
                self.assertEqual(r[k + "Chain"], "1")
                self.assertEqual(r[k + "Alarm"], "1")
                self.assertEqual(r[k + "Law"], r["reference"])


class SensorTests(unittest.TestCase):
    def test_public_data(self):
        r = json.loads((ROOT / "results/sensors.json").read_bytes())
        self.assertEqual(r["training"], 8143)
        self.assertTrue(r["protectedMatches"])
        self.assertEqual(r["laws"]["light"], r["laws"]["leader"])
        for k in ("test1", "test2"):
            a = r[k]["models"]["leader"]
            self.assertEqual(a["correct"] + a["fn"] + a["fp"], r[k]["total"])

    def test_private_format(self):
        head = b"date,Temperature,Humidity,Light,CO2,HumidityRatio,Occupancy\n"
        rows = read_rows(head + b"a,20,20,0,400,0.004,0\nb,22,25,500,700,0.006,1\n")
        result = train(rows)
        self.assertEqual(grade(result, rows)["models"]["light"]["correct"], 2)
        for bad in (b"", head, head + b"a,1,1,1,nan,1,1", head + b"a,1,1,1,1,1,2"):
            with self.assertRaises(ValueError):
                read_rows(bad)


class HttpTests(unittest.TestCase):
    def test_form_controls_do_not_hide_dom_methods(self):
        import re

        markup = (ROOT / "ui/index.html").read_text(encoding="utf-8")
        controls = set(re.findall(r'(?:id|name)="([^"]+)"', markup))
        self.assertFalse(
            controls.intersection({"reset", "submit", "action", "elements", "method"})
        )
        ids = re.findall(r'id="([^"]+)"', markup)
        self.assertEqual(len(ids), len(set(ids)))
        code = (ROOT / "ui/app.js").read_text(encoding="utf-8")
        self.assertFalse(
            set(re.findall(r'(?<!\$)\$\("([a-zA-Z0-9]+)"\)', code)) - set(ids)
        )

    @classmethod
    def setUpClass(cls):
        cls.s = app.server(port=0)
        cls.t = threading.Thread(target=cls.s.serve_forever, daemon=True)
        cls.t.start()

    @classmethod
    def tearDownClass(cls):
        cls.s.shutdown()
        cls.s.server_close()
        cls.t.join()

    def get(self, path, **headers):
        c = HTTPConnection(*self.s.server_address, timeout=5)
        try:
            c.request("GET", path, headers=headers)
            res = c.getresponse()
            return res.status, res.read()
        finally:
            c.close()

    def test_api(self):
        query = "/case?id=13&mode=triada&kind=single&channel=2&tick=1&position=0"
        self.assertTrue(json.loads(self.get(query)[1])["same"])
        for bad in (
            query + "&id=0",
            query.replace("id=13", "id=32"),
            query.replace("triada", "bogus"),
            query.replace("channel=2", "channel=4"),
            "/case",
            "/case?bad",
        ):
            self.assertEqual(self.get(bad)[0], 400)
        self.assertEqual(self.get("/health", Host="bad.example")[0], 403)
        self.assertEqual(self.get("/health", Origin="https://other.example")[0], 403)
        self.assertEqual(self.get("/../bridge.py")[0], 404)
        self.assertEqual(self.get("/health")[0], 200)

    def test_assets(self):
        for path in app.ASSETS:
            self.assertEqual(self.get(path)[0], 200, path)
