import copy
import unittest

import veer_mini as mini
from veer.engine import Learner, row_bits
from veer.formula import MAX_NODES, breed, display, evaluate, random_program
from veer.lab import experiment, parse_config, verify


class ReferenceTests(unittest.TestCase):
    def test_reference(self):
        r = mini.run(42, 7, verbose=False)
        self.assertEqual((r["tacts"], r["seen"], r["forecast_ok"]), (13, 32, 512))
        self.assertEqual(
            r["fingerprint"], "35236bc69c0cbb29d4d7dc4fe23f064d0b2574f57669333bf359279b43fdec5e"
        )

    def test_forks(self):
        r = mini.run(42, 3, verbose=False)
        self.assertEqual(r["forks"], [(23, 16, 48)])
        self.assertNotEqual(r["hidden"], r["law"])

    def test_bit_order_and_wrap(self):
        self.assertEqual(mini.neighborhoods(1, 64)[:3], [4, 8, 16])
        self.assertEqual(mini.neighborhoods(1, 64)[-2:], [1, 2])
        self.assertEqual(row_bits(1), "1" + "0" * 63)
        self.assertEqual(mini.step(evaluate("c"), mini.neighborhoods(12345, 64)), 12345)


class FormulaTests(unittest.TestCase):
    def test_program_truth_table(self):
        self.assertEqual(
            evaluate("^a|cE"),
            sum((((x >> 4) ^ (((x >> 2) & 1) | (1 - (x & 1)))) << x) for x in range(32)),
        )
        self.assertIn("XOR", display("^ae"))
        for bad in ["", "aa", "^a", "__import__", "+ab", "^^bc", "f"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate(bad)

    def test_offspring_is_always_valid(self):
        rng = mini.SplitMix64(123)
        p = random_program(rng)
        for _ in range(1500):
            p = breed(p, random_program(rng), rng)
            self.assertLessEqual(len(p), MAX_NODES)
            self.assertTrue(0 <= evaluate(p) <= mini.FULL)

    def test_generalization_without_locking_hidden(self):
        train = [(n, (n >> 4) ^ (n & 1)) for n in range(32) if n % 5 != 2 and n not in (0, 31)]
        self.assertEqual(len(train), 24)
        swarm = Learner("formula", 42)
        for _ in range(12):
            swarm.learn(train)
        self.assertEqual(swarm.law(), evaluate("^ae"))
        self.assertEqual(swarm.raw(), evaluate("^ae"))
        self.assertEqual(swarm.mask.bit_count(), 24)
        self.assertEqual(swarm.lock.bit_count(), 24)
        self.assertEqual(len(swarm.forks()), 8)

    def test_thaw_and_relock(self):
        for mode in ["formula", "table"]:
            s = Learner(mode, 42)
            for _ in range(30):
                s.learn([(5, 1)])
            self.assertEqual(s.lock, 32)
            info = s.learn([(5, 0)])
            self.assertEqual(info["thawed"], [5])
            self.assertEqual(s.lock, 0)
            self.assertEqual(s.counts[5], 1)
            for _ in range(30):
                s.learn([(5, 0)])
            self.assertEqual(s.lock, 32)
            self.assertEqual(s.law() & 32, 0)

    def test_reject_ambiguous_evidence_atomically(self):
        s = Learner("formula", 0)
        state = copy.deepcopy(s.state())
        for batch in ([], [(1, 0), (1, 1)], [(33, 1)], [(0, 2)], [(-1, 1)]):
            with self.assertRaises(ValueError):
                s.learn(batch)
            self.assertEqual(s.state(), state)

    def test_lock_is_respected_by_population(self):
        for mode in ["table", "formula"]:
            s = Learner(mode, 10)
            for i in range(20):
                s.learn([(n, (n >> 2) & 1) for n in range(32)])
                self.assertEqual(len(s.rules()), 64)
                self.assertTrue(all(not ((r ^ s.values) & s.lock) for r in s.rules()))
                if i < 2:
                    self.assertFalse(s.lock)
            self.assertEqual(s.lock, mini.FULL)


class LabTests(unittest.TestCase):
    def test_blind_matches_reference_dynamics(self):
        r = experiment({})
        self.assertEqual((r["tacts"], r["seen"], r["score"]["hits"]), (13, 32, 512))
        self.assertEqual(r["law"], r["truth"])
        self.assertEqual(len(r["frames"]), 13)
        self.assertEqual(r["score"]["total"], 512)
        self.assertEqual(r["forks"], [])
        self.assertEqual(experiment({"world": 3})["forks"], [[23, 16, 48]])

    def test_forecast_does_not_read_future(self):
        for mode in ("table", "formula"):
            base = {"source": "rows", "mode": mode, "holdout": 1}
            a = experiment(dict(base, rows=["0" * 64] * 3))
            b = experiment(dict(base, rows=["0" * 64] * 2 + ["1" * 64]))
            c = experiment(dict(base, rows=["0" * 64] * 2, holdout=0))
            self.assertEqual(a["frames"], b["frames"])
            self.assertEqual(a["law"], b["law"])
            self.assertEqual(a["future"][0]["prediction"], b["future"][0]["prediction"])
            self.assertEqual(a["score"]["hits"] + b["score"]["hits"], 64)
            self.assertIsNone(c["score"]["hits"])
            self.assertIsNone(c["truth"])
            self.assertEqual(c["score"]["total"], 0)
            self.assertEqual(c["frames"], a["frames"])

    def test_forecast_is_autoregressive(self):
        for mode in ("table", "formula"):
            r = experiment({"tacts": 1, "mode": mode, "horizon": 16})
            pred = int(r["frames"][-1]["row"][::-1], 2)
            for f in r["future"]:
                pred = mini.step(int(r["law"], 2), mini.neighborhoods(pred, 64))
                self.assertEqual(row_bits(pred), f["prediction"])
                self.assertEqual(len(f["votes"]), 64)

    def test_first_prediction_uses_no_observation(self):
        a = experiment({"source": "custom", "rule": "1" * 32, "tacts": 1})
        b = experiment({"source": "custom", "rule": "0" * 32, "tacts": 1})
        self.assertEqual(a["initial"], b["initial"])
        self.assertEqual(a["frames"][0]["prediction"], b["frames"][0]["prediction"])
        self.assertNotEqual(a["frames"][0]["hash"], b["frames"][0]["hash"])

    def test_replay_and_tamper(self):
        config = {"source": "logic", "mode": "formula", "seed": 1, "world": 99}
        r = experiment(config)
        self.assertEqual(r, experiment(config))
        self.assertTrue(verify(r))
        self.assertEqual(len({f["hash"] for f in r["frames"]}), r["tacts"])
        altered = copy.deepcopy(r)
        altered["frames"][0]["errors"] += 1
        self.assertFalse(verify(altered))
        altered = copy.deepcopy(r)
        altered["future"][0]["votes"][2] += 1
        self.assertFalse(verify(altered))
        self.assertNotEqual(r["digest"], experiment(dict(config, seed=2))["digest"])

    def test_switch(self):
        r = experiment({"source": "switch", "tacts": 40, "change": 16})
        self.assertEqual(len(r["frames"]), 40)
        self.assertTrue(r["frames"][16]["thawed"])
        self.assertNotEqual(r["frames"][16]["errors"], 0)

    def test_invalid_config(self):
        for bad in (
            None,
            [],
            {"extra": 1},
            {"seed": True},
            {"mode": "magic"},
            {"world": -1},
            {"seed": 2**32},
            {"tacts": 0},
            {"tacts": 129},
            {"horizon": 17},
            {"source": "custom", "rule": "z" * 32},
            {"source": "rows", "rows": ["0" * 64]},
            {"source": "rows"},
            {"source": "rows", "rows": ["0" * 64] * 2, "holdout": 1},
            {"source": "switch", "change": 10, "tacts": 9},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_config(bad)
        with self.assertRaises(ValueError):
            experiment({"source": "rows", "rows": ["0" * 64, "01" * 32]})
