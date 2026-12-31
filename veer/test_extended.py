import unittest

from veer import formula as f
from veer.bench import cases, split, trial
from veer.engine import Learner
from veer.lab import experiment, verify
from veer_mini import SplitMix64


class ExtendedTests(unittest.TestCase):
    def test_select_majority_truth(self):
        for i in range(32):
            a, c, e = i >> 4, (i >> 2) & 1, i & 1
            self.assertEqual((f.evaluate("?cae") >> i) & 1, a if c else e)
            self.assertEqual((f.evaluate("#ace") >> i) & 1, int(a + c + e >= 2))
        self.assertIn("IF", f.display("?cae"))
        self.assertIn("MAJ", f.display("#ace"))
        for bad in ("?ab", "#", "?abc0", "??acde", "##abc"):
            with self.assertRaises(ValueError):
                f.evaluate(bad)

    def test_crossover_with_ternary_nodes(self):
        rng = SplitMix64(659)
        code = "#?abc^de&aC"
        self.assertEqual(f.subtree_end(code, 1), 5)
        for _ in range(2000):
            code = f.breed(code, f.random_program(rng, 2, rich=True), rng, rich=True)
            self.assertLessEqual(len(code), f.MAX_NODES)
            self.assertEqual(f.subtree_end(code, 0), len(code))
            self.assertIn(f.evaluate(code), range(1 << 32))

    def test_catalogue_and_affine_cases(self):
        self.assertEqual(len(f.nursery()), 1252)
        library = dict(f.extended_nursery())
        self.assertGreater(len(library), 1252)
        for subset in range(32):
            for bias in (0, 1):
                rule = sum(
                    (((n & subset).bit_count() & 1) ^ bias) << n for n in range(32)
                )
                self.assertIn(rule, library)
                self.assertEqual(f.evaluate(library[rule]), rule)
        self.assertEqual(len(library), len(f.extended_nursery()))

    def test_new_mode_predicts_without_memory(self):
        a = experiment(
            {"source": "parity", "mode": "extended", "world": 42, "tacts": 1}
        )
        self.assertEqual(a["seen"], 27)
        self.assertEqual(a["frames"][0]["crystals"], 0)
        self.assertEqual(a["rawHits"], 32)
        self.assertEqual(a["score"]["hits"], 512)
        self.assertEqual(a["version"], "1.1.0")
        self.assertTrue(verify(a))
        self.assertEqual(experiment({})["version"], "1.0.0")

    def test_cannot_read_heldout_values(self):
        _, hidden = split(23765)
        for family, rule in cases(5):
            mirror = rule ^ sum(1 << n for n in hidden)
            a, b = trial(rule, 23765, 17), trial(mirror, 23765, 17)
            for name in ("extended", "library11"):
                self.assertEqual(a[name] + b[name], 8, family)

    def test_learning_parity_all_splits(self):
        rule = sum((x.bit_count() & 1) << x for x in range(32))
        for j in range(32):
            s = Learner("extended", 10000 + j)
            training, hidden = split(0xD000 + j)
            s.learn([(x, (rule >> x) & 1) for x in training])
            self.assertEqual(s.raw(), rule)
            self.assertEqual(len(s.forks()), len(hidden))
            self.assertFalse(s.lock)

    def test_mixed_family_not_precomputed(self):
        library = dict(f.extended_nursery())
        for j in range(32):
            self.assertNotIn(dict(cases(j))["mixed"], library)

    def test_control_family(self):
        from veer.research import control_cases

        group = list(control_cases())
        self.assertEqual(len(set(group)), 128)
        self.assertFalse(set(group) & set(dict(f.extended_nursery())))
        self.assertEqual(group, list(control_cases()))

    def test_report_does_not_depend_on_hidden_labels(self):
        from veer.bench import split
        from veer.research import score

        hidden = split(74000)[1]
        a = score(0, 0)
        b = score(0, sum(1 << n for n in hidden))
        for key in ("swarm", "lookup", "table"):
            self.assertEqual(a[key] + b[key], 8)
            self.assertEqual(a[key + "Rule"], b[key + "Rule"])
