import unittest

from veer.bench import aggregate, cases, split, trial


class BenchTests(unittest.TestCase):
    def test_partition(self):
        for seed in range(50):
            train, test = split(seed)
            self.assertEqual(len(train), 24)
            self.assertEqual(len(test), 8)
            self.assertEqual(set(train) | set(test), set(range(32)))
            self.assertFalse(set(train) & set(test))

    def test_inverting_test_labels_does_not_change_models(self):
        rule = cases(0)[0][1]
        _, hidden = split(101)
        other = rule ^ sum(1 << x for x in hidden)
        a = trial(rule, 101, 42)
        b = trial(other, 101, 42)
        for key in ("table", "formula", "evolution", "short", "majority"):
            self.assertEqual(a[key] + b[key], 8)

    def test_summary_is_honest(self):
        rows = [
            {
                "tacts": 3,
                "seen": 31,
                "full": False,
                "observed": True,
                "perfect": True,
                "future": 512,
            },
            {
                "tacts": 9,
                "seen": 32,
                "full": True,
                "observed": True,
                "perfect": False,
                "future": 501,
            },
        ]
        a = aggregate(rows)
        self.assertEqual(a["meanTacts"], "6.00")
        self.assertEqual(a["full"], 1)
        self.assertEqual(a["observed"], 2)
        self.assertEqual(a["forecastHits"], 1013)
