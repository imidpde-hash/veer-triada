import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from reforge import atoms, binary, check, distance, fuzz, hybrid, ledger, logic, oracle, report, server, spec  # noqa: E402
from reforge import __main__ as cli  # noqa: E402


class Reforge(unittest.TestCase):
    def setUp(self):
        # Temporary files stay inside the plugin folder.
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text, "utf-8")
        return path

    def test_recorded_case_264_becomes_9(self):
        r = check.verified_add(248, 16, faults={1: 9}, limit=544)
        self.assertEqual((r["residues"], r["seen"]), ([9, 9, 9, 16], 9))
        self.assertTrue(r["range_ok"])
        self.assertEqual((r["caught_by"], r["accepted"]), ("triada", 264))

    def test_consistent_substitution_needs_recompute(self):
        r = check.verified_add(248, 16, faults={0: 9, 1: 9, 2: 9, 3: 9})
        self.assertTrue(r["triada_ok"])
        self.assertEqual(r["caught_by"], "recompute")

    def test_all_single_faults_detected(self):
        r = check.exhaustive_single_faults()
        self.assertEqual((r["faults"], r["missed"], r["false_alarms"]), (306000, 0, 0))

    def test_secrets_are_not_opened_and_code_is_not_run(self):
        self.write(".env", "TOKEN=abc")
        self.write("mod.py", "raise SystemExit('executed')\ndef hidden_step(x):\n    return x\n")
        found = atoms.decompose(self.dir)
        self.assertEqual([f["path"] for f in found["files"]], ["mod.py"])
        self.assertEqual(found["skipped"][0]["path"], ".env")
        self.assertNotIn("abc", json.dumps(found))

    def test_barrier(self):
        self.write("mod.py", "def hidden_step(value):\n    return value\n")
        found = atoms.decompose(self.dir)
        clean = {"goal": "echo a number", "interface": [], "functions": ["echo"], "behaviour": ["same value out"],
                 "constraints": [], "excluded": [], "examples": [{"input": 1, "output": 1}]}
        self.assertEqual(spec.check(clean, found), [])
        leaked = dict(clean, behaviour=["call hidden_step first"])
        self.assertIn("internal name leaked: hidden_step", spec.check(leaked, found))

    def test_barrier_warns_about_names_written_as_words(self):
        self.write("mod.py", "def order_of_two(n): return n\ndef largest_proper_divisor(n): return n\n"
                   "def foldWord(n): return n\ndef in_bits(n): return n\ndef is_negative(n): return n < 0\n")
        found = atoms.decompose(self.dir)
        base = {"goal": "study whole numbers", "interface": [], "functions": [], "behaviour": [], "constraints": [],
                "excluded": [], "examples": [1]}

        def warned(*texts, **changes):
            leak = dict(base, behaviour=list(texts), **changes)
            self.assertEqual(spec.check(leak, found), [])  # a warning alone does not close the barrier
            return spec.warnings(leak, found)
        self.assertEqual(warned("Order of two"), ["original name in ordinary words: order_of_two"])
        self.assertEqual(warned("Largest proper divisor by trial"),
                         ["original name in ordinary words: largest_proper_divisor"])
        self.assertEqual(warned("fold-word", "FoldWord"), ["original name in ordinary words: foldWord"])
        # Ordinary prose: common phrases, words apart, across a full stop, in another field, inside longer words.
        self.assertEqual(warned("The width is given in bits; x is negative.", "Two numbers in rising order.",
                                "Keep the order. Of two answers take the first.", "largest proper", "divisor",
                                "reorder of two", "order порядок of two", "the largest divisor that is proper"), [])
        self.assertEqual(warned("Order of two", interface=[{"name": "order_of_two"}]), [])
        self.assertEqual(spec.warnings(["not an object"], found), [])

    def test_barrier_allows_class_and_method_of_the_interface(self):
        self.write("mod.py", "class FoldSieve:\n    def smallest_hit(self): pass\n    def hidden_step(self): pass\n")
        found = atoms.decompose(self.dir)
        text = {"goal": "FoldSieve gives its smallest_hit", "functions": [], "behaviour": [], "constraints": [],
                "excluded": [], "examples": [1], "interface": [{"name": "FoldSieve.smallest_hit"}]}
        self.assertEqual((spec.check(text, found), spec.warnings(text, found)), ([], []))
        self.assertEqual(spec.check(dict(text, goal="then hidden_step"), found), ["internal name leaked: hidden_step"])

    def test_barrier_command_shows_warnings(self):
        self.write("mod.py", "def order_of_two(n): return n\n")
        found = self.write("atoms.json", json.dumps(atoms.decompose(self.dir)))
        leak = self.write("spec.json", json.dumps({
            "goal": "Order of two", "interface": [], "functions": [], "behaviour": [], "constraints": [],
            "excluded": [], "examples": [1]}))
        done = subprocess.run([sys.executable, "-m", "reforge", "barrier", str(leak), str(found)], capture_output=True,
                              text=True, env=dict(os.environ, PYTHONPATH=str(Path(spec.__file__).parents[1])))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["warnings"], ["original name in ordinary words: order_of_two"])

    def test_other_languages_and_blind_spots(self):
        self.write("a.rs", '// fn comment_fn() {}\npub struct RingWord;\nfn fold_word(x: u32) -> u32 { let s = "fn in_text()"; x }\n')
        self.write("b.v", "module ring_adder(input a, output b);\nassign b = a;\nendmodule\n")
        self.write("c.js", "const makeRoute = (a) => a;\nfunction readUser(id) { if (id) { return id } }\n")
        self.write("d.c", "static int add_mod(int a, int b) {\n  if (a) { return b; }\n  return a;\n}\n")
        (self.dir / "e.bin").write_bytes(b"\x7fELF" + b"\0" * 60)
        found = atoms.decompose(self.dir)
        names = {f["path"]: [x["name"] for x in f.get("functions", []) + f.get("classes", [])] for f in found["files"]}
        self.assertEqual(names, {"a.rs": ["fold_word", "RingWord"], "b.v": ["ring_adder"],
                                 "c.js": ["makeRoute", "readUser"], "d.c": ["add_mod"], "e.bin": []})
        leak = {"goal": "x", "interface": [], "functions": [], "behaviour": ["uses fold_word"], "constraints": [],
                "excluded": [], "examples": [1]}
        self.assertEqual(spec.check(leak, found), ["internal name leaked: fold_word"])
        self.assertEqual(spec.names_unknown(found), ["e.bin"])

    @unittest.skipUnless(binary.REA.is_file() and shutil.which("node"), "REA and Node.js are needed")
    def test_rea_reads_windows_program(self):
        sample = binary.PLUGIN.parent / "rea-work" / "test_samples" / "safe_pe_sample.exe"
        found = binary.inspect(sample)
        self.assertEqual(found["facts"]["imports"], {"KERNEL32.dll": ["ExitProcess"], "USER32.dll": ["MessageBoxA"]})
        self.assertEqual((found["format"], found["facts"]["entropy"]), ("pe", 1.2088))

    def test_oracle_pass_fail_and_double_error(self):
        good = self.write("a.py", "import json,sys;print(json.dumps(json.load(sys.stdin)*2))")
        bad = self.write("b.py", "import json,sys;x=json.load(sys.stdin);print(json.dumps(x*2 if x<3 else 0))")
        broken = self.write("c.py", "raise SystemExit(2)")
        run = lambda path: [sys.executable, str(path)]
        self.assertTrue(oracle.compare(run(good), run(good), [1, 2])["equivalent_on_cases"])
        self.assertEqual(oracle.compare(run(good), run(bad), [1, 5])["first"]["case"], 1)
        self.assertFalse(oracle.compare(run(broken), run(broken), [1])["equivalent_on_cases"])
        self.assertFalse(oracle.compare(run(good), run(good), [])["equivalent_on_cases"])

    def test_logic_survey_keeps_only_what_depends_on_its_arguments(self):
        self.write("app.py", """
import math, random, time
from pathlib import Path
LIMIT = 10
STATE = {}
class Ring:
    def __init__(self, n): self.n = n
    def add(self, a, b): return (a + b) % self.n
    @staticmethod
    def half(a): return a // 2
    @property
    def size(self): return self.n
class Counter:
    def __init__(self): self.n = 0
    def step(self, by): self.n += by
def pure(a, b=2):
    out = []
    out.append(min(a, LIMIT) * b)
    return out
def uses_pure(a): return pure(a) + [math.gcd(a, 4), Ring(5).add(a, 1)]
def clock(): return time.time()
def calls_clock(a): return a + clock()
def dice(a): return random.randint(0, a)
def remembers(a): STATE[a] = 1
def changes_argument(xs): xs.append(1)
def changes_item(xs): xs[0] = 1
def writes(path, text): path.write_text(text)
def reads(name): return open(name).read()
""")
        found = logic.survey(self.dir)
        self.assertEqual([f["name"] for f in found["logic"]],
                         ["Ring.add", "Ring.half", "Ring.size", "pure", "uses_pure"])
        self.assertEqual([f["init"] for f in found["logic"]], [1, 0, 1, 0, 0])
        self.assertEqual([p["name"] for p in found["logic"][0]["params"]], ["n", "a", "b"])
        self.assertEqual({f["name"] for f in found["left_out"]},
                         {"Counter.step", "clock", "calls_clock", "dice", "remembers", "changes_argument",
                          "changes_item", "writes", "reads"})

    def test_logic_answers_may_hold_unusual_line_ends(self):
        # Rust writes U+2028 and U+0085 as they are; only a line feed ends an answer.
        text = '{"value":"a\u2028b\u0085c"}\n{"error":true}\n'
        self.assertEqual(logic._answers(text, [{}, {}]), [{"value": "a\u2028b\u0085c"}, {"error": True}])

    def test_only_a_line_feed_ends_a_json_line(self):
        odd = "a\u2028b\u2029c\u0085d"
        path = self.dir / "l.jsonl"
        for number in range(3):  # the second append reads what the first one wrote
            ledger.append(path, "analyst", odd, {"v": odd, "n": number})
        self.assertEqual([e["data"]["v"] for e in ledger.read(path)], [odd] * 3)
        self.assertEqual(ledger.verify(path), {"ok": True, "bad_entry": None})
        path.write_text(path.read_text("utf-8").replace('"n": 1', '"n": 7'), "utf-8")
        self.assertEqual(ledger.verify(path)["bad_entry"], 1)
        row = json.dumps({"a": odd}, ensure_ascii=False)
        for name, end in (("unix", "\n"), ("windows", "\r\n"), ("old_mac", "\r")):
            for start in ("", "\ufeff"):
                cases = self.dir / name
                cases.write_bytes((start + end.join([row, "", "  ", "2", ""])).encode())
                self.assertEqual(cli._lines(cases), [{"a": odd}, 2], (name, start))
            entries = self.dir / (name + ".ledger")
            entries.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", (end + end).encode()))
            self.assertEqual(ledger.read(entries), ledger.read(path), name)

    def test_answer_of_the_file_reader_may_hold_unusual_line_ends(self):
        said = '{"rea_progress":1}\n{"normalized":{"name":"a\u2028b"}}\n'
        done = subprocess.CompletedProcess([], 0, said, "")
        with mock.patch.object(binary.subprocess, "run", return_value=done):
            self.assertEqual(binary._rea("inspect-pe-imports", "x"), {"normalized": {"name": "a\u2028b"}})

    SLOW = ("import os, sys\ndef quick(x):\n    if x < 0:\n        raise ValueError\n    return x > 1\n"
            "def endless(x):\n    while x > 1:\n        pass\n    return True\n"
            "def stubborn(x):\n    while True:\n        try:\n            while True:\n                pass\n"
            "        except BaseException:\n            pass\n"
            "def deep(x):\n    return sum(range(10 ** 13))\n"
            "def quits(x):\n    sys.exit(0)\n")

    def slow_units(self):
        self.write("app.py", self.SLOW)
        return {name: {"module": "app", "name": name, "init": 0, "limits": [[-5, 5]]}
                for name in ("quick", "endless", "stubborn", "deep", "quits")}

    @unittest.skipUnless(shutil.which("docker"), "Docker is needed to run the original")
    def test_logic_observe_marks_a_slow_case_and_goes_on(self):
        units = self.slow_units()
        ask = lambda *names: [{"unit": n, "args": [x]} for n, x in names]  # noqa: E731
        slow, late = {"skipped": "over 5 seconds"}, {"skipped": "time ran out"}
        cases = ask(("quick", 2), ("endless", 2), ("quick", -1), ("stubborn", 0), ("endless", 0), ("deep", 0), ("quick", 1))
        self.assertEqual(logic.observe(self.dir, units, cases),
                         [{"value": True}, slow, {"error": True}, slow, {"value": True}, slow, {"value": False}])
        cases = ask(("quick", 2), ("endless", 2), ("quick", 2), ("quick", 2))
        self.assertEqual(logic.observe(self.dir, units, cases, budget=2), [{"value": True}, slow, late, late])
        with self.assertRaisesRegex(ValueError, "stopped at.*quits"):  # an end of the program is not a slow case
            logic.observe(self.dir, units, ask(("quick", 2), ("quits", 1)))

    @unittest.skipUnless(shutil.which("docker"), "Docker is needed")
    def test_logic_container_over_time_is_reported_and_stopped(self):
        mark = f"own-test-{random.SystemRandom().getrandbits(64):x}"
        with self.assertRaisesRegex(ValueError, "no answer within 4 seconds"):
            logic._docker(logic.PYTHON, [], ["python", "-c", f"while True: pass # {mark}"], timeout=4)
        left = subprocess.run(["docker", "ps", "--no-trunc", "--format", "{{.Command}}"], capture_output=True, text=True)
        self.assertEqual(left.returncode, 0)
        self.assertFalse(mark in left.stdout, "still running")  # other people's command lines are not printed

    def test_logic_waits_until_a_stopped_container_is_gone(self):
        """Docker may still list a container after the stop command has returned."""
        lists = iter(["4f1c\n", "4f1c\n", ""])

        def docker(args, **_):
            return subprocess.CompletedProcess(args, 0, next(lists) if args[1] == "ps" else "", "")

        with mock.patch.object(logic.subprocess, "run", docker), mock.patch.object(logic.time, "sleep"):
            self.assertTrue(logic._stop("slow"))
            self.assertIsNone(next(lists, None))  # it asked until the list was empty
            lists = iter(["4f1c\n"] * 3)
            self.assertFalse(logic._stop("stuck", tries=3))

    def test_logic_compare_counts_skipped_cases_apart(self):
        units = {"U01": {"limits": [None]}, "U02": {"limits": [None]}}
        cases = [{"unit": u, "args": [a]} for u, a in (("U01", 1), ("U01", 2), ("U02", 3), ("U01", 4))]
        original = [{"value": 1}, {"skipped": "over 5 seconds"}, {"skipped": "time ran out"}, {"value": 4}]
        asked = []

        def rebuilt(_, given):  # must not be asked what the original did not answer
            asked.extend(c["args"][0] for c in given)
            return [{"value": 1}, {"value": 5}][:len(given)]
        with mock.patch.object(logic, "observe", return_value=original), mock.patch.object(logic, "rebuilt", rebuilt):
            got = logic.compare("x", units, cases, "y")
        self.assertEqual(asked, [1, 4])
        self.assertEqual((got["cases"], got["compared"], got["skipped"], got["disagreements"]), (4, 2, 2, 1))
        self.assertEqual(got["first"], [{"unit": "U01", "args": [4], "original": {"value": 4}, "rebuilt": {"value": 5}}])
        self.assertEqual(got["first_skipped"][0], {"unit": "U01", "args": [2], "skipped": "over 5 seconds"})
        self.assertEqual(got["per_unit"], {"U01": {"values": 2, "refused": 0, "skipped": 1},
                                           "U02": {"values": 0, "refused": 0, "skipped": 1}})
        self.assertEqual(got["units_never_giving_a_value"], ["U02"])

    def test_logic_prove_fails_when_nothing_was_compared(self):
        self.write("units.json", json.dumps({"U01": {"limits": [None]}}))
        self.write("cases.jsonl", '{"unit": "U01", "args": [1]}\n')
        fine = {"disagreements": 0, "units_never_giving_a_value": []}
        for tried, code in ((0, 1), (5, 0)):
            with mock.patch.object(logic, "compare", return_value=fine), mock.patch("builtins.print"), \
                    mock.patch.object(logic, "fuzz", return_value={"inputs_tried": tried, "disagreements": 0}):
                with mock.patch.object(sys, "stdout"), mock.patch.object(sys, "stderr"):
                    self.assertEqual(cli.main(["logic", "prove", "x", str(self.dir), "--program", "y"]), code)

    def test_logic_decide_does_not_call_a_slow_case_refused(self):
        units = {"U01": {"limits": [[0, 9]], "facts": ["a[0] > 5"]}}
        rows = [{"unit": "U01", "args": [n], "bits": [int(n > 5)], "recorded": True} for n in (1, 7, 8)]
        for answers, refused, skipped in (
                ([{"value": True}, {"skipped": "over 5 seconds"}, {"error": True}], [], [[1]]),
                ([{"value": True}, {"skipped": "time ran out"}, {"skipped": "time ran out"}], [], [[1]]),
                ([{"value": True}, {"error": True}, {"error": True}], [[1]], [])):
            learned = {"formula": "a", "formula_alone_fits": True, "fits_observations": True, "confirmed": False,
                       "observed_cases": 1, "possible_cases": 2, "unknown_cases": [{"in": [1]}],
                       "rust_and_python_identical": True, "rust_not_run": None}
            with mock.patch.object(logic, "_inputs", return_value=rows), \
                    mock.patch.object(logic, "observe", return_value=answers), \
                    mock.patch.object(hybrid, "learn", return_value=(learned, None)):
                got = logic.decisions("x", units, [])["U01"]
            self.assertEqual((got["always_refused"], got["skipped"], got["no_input_found"]), (refused, skipped, []))

    def test_logic_fuzz_varies_text(self):
        units = {"U01": {"limits": [None, [0, 9], None]}, "U02": {"limits": ["fixed", None]}}
        cases = [{"unit": "U01", "args": ["Abc 12", 5, [["x", 7], {"k": "yz"}]]}, {"unit": "U01", "args": ["", 5, []]},
                 {"unit": "U02", "args": ["EUR", 3]}]
        seen = []

        def compare(target, units, tries, program):
            seen.extend(tries)
            return {"compared": len(tries), "skipped": 0, "disagreements": 0, "first": [], "first_skipped": []}
        with mock.patch.object(logic, "compare", compare):
            logic.fuzz("x", units, cases, "y", seconds=0, seed=3, batch=3000)
            again, seen = seen, []
            logic.fuzz("x", units, cases, "y", seconds=0, seed=3, batch=3000)
        self.assertEqual(seen, again)  # the seed repeats the run
        first = [c["args"] for c in seen if c["unit"] == "U01"]
        texts = {a[0] for a in first}
        self.assertGreater(len(texts), 250)
        self.assertTrue({"", "Abc 12"} <= texts)
        joined = "".join(texts)
        for char in "\u2028\u0085\n\t\0\"\\\u00df\u0130\u0663\U0001f600":
            self.assertIn(char, joined, ascii(char))
        joined.encode()  # no half characters
        self.assertLess(max(map(len, texts)), 200)
        inner = [a[2] for a in first if a[2]]
        self.assertTrue(all(isinstance(i[0][0], str) and i[0][1] == 7 and list(i[1]) == ["k"] for i in inner))
        self.assertGreater(len({i[0][0] for i in inner}), 100)
        self.assertGreater(len({i[1]["k"] for i in inner}), 100)
        self.assertEqual({json.dumps(c["args"]) for c in seen if c["unit"] == "U02"}, {'["EUR", 3]'})
        self.assertEqual(cases[0]["args"], ["Abc 12", 5, [["x", 7], {"k": "yz"}]])

    def test_fuzz_varies_text_of_known_cases(self):
        rng = random.Random(1)
        found = [fuzz.mutate({"t": "abc"}, [{"t": "abc"}], rng) for _ in range(2000)]
        self.assertGreater(len({c["t"] for c in found if isinstance(c, dict) and isinstance(c.get("t"), str)}), 100)

    def test_logic_survey_does_not_trust_harmless_names(self):
        # A method called get or count is only harmless when no class of the program defines it otherwise.
        self.write("app.py", """
class Box:
    def __init__(self, path): self.path = path
    def get(self, key): return open(self.path).read()
class Tally:
    def __init__(self, n): self.n = n
    def index(self, a): return self.n + a
def through_object(box): return box.get("x")
def through_pure_method(tally): return tally.index(1)
""")
        found = logic.survey(self.dir)
        self.assertEqual([f["name"] for f in found["logic"]], ["Tally.index", "through_pure_method"])

    def test_logic_survey_understands_text_search(self):
        self.write("app.py", """
import json, re
WORD = re.compile(r"[a-z]+", re.I)
BUILT = re.compile(open("rules.txt").read())
def clean(text): return re.sub(r"\\s+", " ", text).strip()
def words(text): return list(dict.fromkeys(WORD.findall(text)))
def first(text):
    hit = WORD.search(text)
    return hit.group() if hit else None
def shout(text): return WORD.sub(lambda m: m.group().upper(), text)
def parsed(text): return json.loads(text)
def from_file(handle): return json.load(handle)
def unknown_pattern(text): return BUILT.findall(text)
def given_pattern(pattern, text): return pattern.scanner(text)
def replaced_by_dirty(text): return WORD.sub(dirty, text)
def dirty(m): return open(m.group()).read()
""")
        found = logic.survey(self.dir)
        self.assertEqual([f["name"] for f in found["logic"]], ["clean", "first", "parsed", "shout", "words"])
        self.assertEqual({f["name"] for f in found["left_out"]},
                         {"from_file", "unknown_pattern", "given_pattern", "replaced_by_dirty", "dirty"})

    def test_logic_survey_names_outside_packages(self):
        self.write("plain.py", "import math\ndef f(a): return math.gcd(a, 2)\n")
        self.write("direct.py", "import amaranth.hdl\ndef g(a): return a\n")
        self.write("indirect.py", "from direct import g\ndef h(a): return g(a)\n")
        needs = {f["name"]: f["needs_packages"] for f in logic.survey(self.dir)["logic"]}
        self.assertEqual(needs, {"f": [], "g": ["amaranth"], "h": ["amaranth"]})

    def test_logic_answers_differ_by_type(self):
        self.assertFalse(logic._same({"value": 1}, {"value": True}))
        self.assertFalse(logic._same({"value": 1}, {"value": 1.0}))
        self.assertFalse(logic._same({"value": 0}, {"error": True}))
        self.assertTrue(logic._same({"value": [1, 2]}, {"value": [1, 2]}))

    def test_distance_refuses_other_languages_clearly(self):
        rust = self.write("a.rs", "fn main() { let x = 1; }\n")
        with self.assertRaisesRegex(ValueError, "Python source only"):
            distance.measure(rust, rust)

    def test_distance_separates_copy_from_rewrite(self):
        original = self.write("orig.py", "def scale_values(readings, factor):\n    total_sum = 0\n"
                              "    for reading in readings:\n        total_sum += reading * factor\n    return total_sum\n")
        renamed = self.write("copy.py", "def scale_values(readings, factor):\n    total_sum = 0\n"
                             "    for reading in readings:\n        total_sum += reading * factor\n    return total_sum\n")
        rewrite = self.write("new.py", "import math\n\ndef weighted(xs, k):\n    return k * math.fsum(xs)\n")
        copied = distance.measure(original, renamed)
        self.assertTrue(copied["copied_run_found"])
        self.assertEqual(copied["shared_distinctive_names"], ["factor", "reading", "readings", "scale_values", "total_sum"])
        fresh = distance.measure(original, rewrite)
        self.assertFalse(fresh["copied_run_found"])
        self.assertEqual(fresh["shared_distinctive_names"], [])
        self.assertLess(fresh["shape_similarity"], copied["shape_similarity"])
        public = distance.measure(original, renamed, {"interface": [{"name": "scale_values"}], "goal": "multiply readings"})
        self.assertEqual(public["shared_distinctive_names"], ["factor", "reading", "total_sum"])
        self.assertEqual(public["shared_names_explained_by_spec"], ["readings"])

    def test_fuzz_finds_and_shrinks_hidden_difference(self):
        good = self.write("a.py", "import json,sys;x=json.load(sys.stdin);print(json.dumps(x['n'] % 256))")
        bad = self.write("b.py", "import json,sys;x=json.load(sys.stdin);n=x['n'];print(json.dumps(n if 0<=n<256 else n&127))")
        run = lambda path: [sys.executable, str(path)]
        found = fuzz.fuzz(run(good), run(bad), [{"n": 5, "note": "x"}], seconds=8, max_findings=1)
        case = found["findings"][0]
        self.assertNotIn("note", case["input"])
        self.assertNotEqual(case["original"], case["rebuilt"])
        self.assertEqual(fuzz.fuzz(run(good), run(good), [{"n": 5}], seconds=1)["disagreements"], 0)

    def test_first_divergence(self):
        d = oracle.first_divergence([{"t": 0, "sum": 264}], [{"t": 0, "sum": 9}])
        self.assertEqual((d["step"], d["keys"]), (0, ["sum"]))
        self.assertIsNone(oracle.first_divergence([1], [1]))

    def test_ledger_detects_edit(self):
        path = self.dir / "l.jsonl"
        ledger.append(path, "analyst", "x", {"v": 1})
        ledger.append(path, "builder", "y", {"v": 2})
        self.assertTrue(ledger.verify(path)["ok"])
        path.write_text(path.read_text("utf-8").replace('"v": 1', '"v": 7'), "utf-8")
        self.assertEqual(ledger.verify(path)["bad_entry"], 0)

    def observations(self, rule, width=5, skip=()):
        rows = [[n >> s & 1 for s in reversed(range(width))] for n in range(1 << width) if n not in skip]
        return [{"in": r, "out": rule(r)} for r in rows]

    def test_kit_changes_are_only_phase_a(self):
        # Phase A changed exactly these files of the copy from drive D; anything else is a surprise.
        self.assertEqual(sorted(hybrid.status()["changed_since_origin"]), [
            "bin/veer-triada-linux-x86_64", "run.py", "src/experiment.rs", "src/formula.rs", "src/main.rs",
            "src/triada.rs", "src/veer.rs", "veer/engine.py", "veer/formula.py"])

    def test_learn_finds_rule_and_predicts_unseen(self):
        rows = self.observations(lambda r: r[0] ^ (r[2] | r[4]), skip=(5, 10))
        found, _ = hybrid.learn(rows, engine="python")
        self.assertTrue(found["fits_observations"] and found["formula_alone_fits"])
        self.assertFalse(found["confirmed"])
        self.assertEqual([(u["in"], u["swarm_vote"]) for u in found["unknown_cases"]],
                         [([0, 0, 1, 0, 1], 1), ([0, 1, 0, 1, 0], 0)])

    def test_learn_parity_and_narrow_targets(self):
        parity, _ = hybrid.learn(self.observations(lambda r: sum(r) % 2), engine="python")
        self.assertTrue(parity["confirmed"] and parity["formula_alone_fits"])
        narrow, _ = hybrid.learn(self.observations(lambda r: r[0] & (1 - r[1]), width=2), engine="python")
        self.assertTrue(narrow["confirmed"])
        self.assertEqual((narrow["possible_cases"], narrow["formula"]), (4, "(a AND \u00acb)"))

    def printed(self, text, bits):
        """What the printed rule says for these inputs: only the text counts, not the numbers behind it."""
        rule, _, exceptions = text.partition(" EXCEPT ")
        for exception in filter(None, exceptions.split(", ")):
            case, out = exception.split(" gives ")
            if case == "".join(map(str, bits)):
                return int(out)
        names = {**dict(zip("abcde", bits)), "IF": lambda a, b, c: b if a else c, "MAJ": lambda *x: int(sum(x) > 1),
                 "AT_LEAST": lambda k: int(sum(bits) >= k), "EXACTLY": lambda k: int(sum(bits) == k)}
        for sign, python in (("AND", "&"), ("XOR", "^"), (" OR ", " | "), ("\u00ac", "1^"), (" of a..e", "")):
            rule = rule.replace(sign, python)
        return eval(re.sub(r"1\^(\w)", r"(1^\1)", rule), names)

    def test_learn_prints_a_rule_that_fits_what_was_seen(self):
        rng, rules = random.Random(5), [(4, lambda r: r[0] | r[1] | (r[2] & r[3]))]
        for width, count in ((2, 16), (3, 60), (4, 40), (5, 40)):
            for _ in range(count):
                table = [rng.randrange(2) for _ in range(1 << width)]
                rules.append((width, lambda r, t=table: t[int("".join(map(str, r)), 2)]))
        # For this table the swarm's formula names an input that does not exist.
        rules.append((4, lambda r: 0b1000000011011110 >> (15 - int("".join(map(str, r)), 2)) & 1))
        for number, (width, rule) in enumerate(rules):
            seen = self.observations(rule, width=width, skip=(1, 2) if number % 3 == 1 and number + 1 < len(rules) else ())
            found, _ = hybrid.learn(seen, engine="python")
            for row in seen:
                self.assertEqual(self.printed(found["formula"], row["in"]), row["out"], (found["formula"], row))
            self.assertNotRegex(found["formula"], rf"\b[{'abcde'[width:] or '_'}]\b")
            self.assertEqual(found["formula_alone_fits"], " EXCEPT " not in found["formula"])

    def test_learn_rejects_contradiction(self):
        with self.assertRaisesRegex(ValueError, "row 2.*both 0 and 1"):
            hybrid.learn([{"in": [1], "out": 0}, {"in": [1], "out": 1}], engine="python")

    @unittest.skipUnless(shutil.which("docker"), "Docker is needed to run the original")
    def test_logic_decide_finds_missing_cases_itself(self):
        self.write("shop.py", "def free(member, amount, abroad):\n    return not abroad and (member or amount >= 10000)\n"
                              "def odd(x, y):\n    return x > 5 and y != 3\n"
                              "def word(t):\n    return t.startswith('a') and len(t) > 3\n"
                              "def picky(x):\n    if x > 90:\n        raise ValueError\n    return x > 50\n")
        units = {"U01": {"module": "shop", "name": "free", "init": 0, "limits": [None, [0, 20000], None],
                         "facts": ["a[0]", "a[1] >= 10000", "a[2]"]},
                 "U02": {"module": "shop", "name": "odd", "init": 0, "limits": [[0, 9], [0, 9]], "facts": ["a[0] > 5"]},
                 "U03": {"module": "shop", "name": "word", "init": 0, "limits": [None],
                         "facts": ["a[0][0] == 'a'", "len(a[0]) > 3"]},
                 "U04": {"module": "shop", "name": "picky", "init": 0, "limits": [[0, 100]],
                         "facts": ["a[0] > 50", "a[0] > 90"]}}
        cases = [{"unit": "U01", "args": [False, 5, True]}, {"unit": "U02", "args": [7, 1]},
                 {"unit": "U03", "args": ["abcd"]}, {"unit": "U03", "args": ["b"]}, {"unit": "U03", "args": [""]},
                 {"unit": "U04", "args": [3]}]
        got = logic.decisions(self.dir, units, cases)
        self.assertTrue(got["U01"]["confirmed"])
        self.assertEqual(got["U01"]["observed_cases"], 8)
        for found in got["U01"]["found_cases"]:
            member, amount, abroad = found["args"]
            self.assertEqual(found["bits"], [int(member), int(amount >= 10000), int(abroad)])
        self.assertEqual(len(got["U01"]["found_cases"]), 7)  # one of the eight was recorded
        # The rule also needs y: the same fact gives both answers, so a fact is missing.
        self.assertRegex(got["U02"]["does_not_fit_veer"], "both 0 and 1")
        first, second = got["U02"]["same_facts_other_answer"]
        self.assertNotEqual(first[1] == 3, second[1] == 3)
        # No recorded text has these facts, and texts are not invented: say so instead of guessing.
        self.assertFalse(got["U03"]["confirmed"])
        self.assertEqual(got["U03"]["no_input_found"], [[0, 1], [1, 0]])
        # Refused by the original, or impossible: both stay open, but for different reasons.
        self.assertFalse(got["U04"]["confirmed"])
        self.assertEqual((got["U04"]["always_refused"], got["U04"]["no_input_found"]), ([[1, 1]], [[0, 1]]))
        self.assertEqual(got, logic.decisions(self.dir, units, cases))
        noted = [{**cases[0], "bits": [1, 1, 1]}]
        with self.assertRaisesRegex(ValueError, "U01.*noted"):
            logic.decisions(self.dir, {"U01": units["U01"]}, noted)

    def small_rebuild(self):
        """An original with four units and its rebuild on the real host crate. Returns the built program."""
        self.write("app.py", "def same(t):\n    return t\ndef strict(t):\n    t.encode()\n    return len(t)\n"
                             "def big(n):\n    return n % 7\ndef inner(d):\n    return len(d)\n")
        (self.dir / "new" / "src").mkdir(parents=True)
        shutil.copy(logic.ROOT / "examples/logic_demo/new/Cargo.toml", self.dir / "new")
        self.write("new/src/main.rs", """#![forbid(unsafe_code)]
use reforge_host::{serve, Answer, Refused, Value};
fn dispatch(unit: &str, args: &[Value]) -> Answer {
    match (unit, args) {
        ("U01", [Value::Text(t)]) => Ok(Value::Text(t.clone())),
        ("U02", [Value::Text(t)]) => Ok(Value::Int(t.chars().count() as i128)),
        ("U03", [Value::Int(n)]) => Ok(Value::Int(n.rem_euclid(7))),
        ("U04", [Value::Map(pairs)]) => Ok(Value::Int(pairs.len() as i128)),
        _ => Err(Refused("unknown call")),
    }
}
fn main() -> std::io::Result<()> { serve(dispatch) }
""")
        names = {"U01": "same", "U02": "strict", "U03": "big", "U04": "inner"}
        units = {u: {"module": "app", "name": n, "init": 0, "limits": [None]} for u, n in names.items()}
        return units, logic.build(self.dir / "new")

    @unittest.skipUnless(shutil.which("docker"), "Docker is needed to build the rebuild")
    def test_logic_rebuild_refuses_what_it_cannot_hold_and_goes_on(self):
        units, program = self.small_rebuild()
        refused = {"error": True}
        asked = [("U01", "a", {"value": "a"}), ("U01", "\ud83d", refused), ("U01", "x\ude00y", refused),
                 ("U01", "\ud83dA", refused), ("U01", "\ud83d\n", refused), ("U01", "\ud83d\ud83d\ude00", refused),
                 ("U01", "\ude00\ud83d", refused), ("U04", {"\ud83d": 1}, refused), ("U04", {"a": ["\ud83d"]}, refused),
                 ("U01", "\U0001f600\U0010ffff\ufffd", {"value": "\U0001f600\U0010ffff\ufffd"}),
                 ("U03", 2**127, refused), ("U03", -2**127 - 1, refused), ("U03", 10**400, refused),
                 ("U03", 2**127 - 1, {"value": (2**127 - 1) % 7}), ("U03", -2**127, {"value": -2**127 % 7}),
                 ("U01", "z", {"value": "z"})]
        got = logic.rebuilt(program, [{"unit": u, "args": [a]} for u, a, _ in asked])
        for (unit, arg, want), answer in zip(asked, got):
            self.assertEqual(answer, want, (unit, ascii(arg)))
        # A line that is not a call at all still ends the run: then the protocol is broken, not the input.
        for line in ("[", '{"unit":"U01","args":["\\ud83d",]}', '{"unit":"U01","args":["\\ud83d"]', '{"unit":"U01","args":["\\ud83d"]} x',
                     '{"args":["\\ud83d"]}',
                     '{"unit":"U01"}', '{"unit":"U03","args":[%s-1]}' % 10**400, '{"unit":"U01","args":["\\ud83d\\u00"]}'):
            with self.assertRaisesRegex(ValueError, "container failed", msg=line):
                logic._docker(logic.RUST, [(program, "/rebuilt", False)], ["/rebuilt"], line + "\n")

    @unittest.skipUnless(shutil.which("docker"), "Docker is needed to build the rebuild")
    def test_logic_prove_reports_half_a_character(self):
        units, program = self.small_rebuild()
        cases = [{"unit": "U01", "args": ["ab"]}, {"unit": "U01", "args": ["\ud83d"]}, {"unit": "U02", "args": ["\ud83d"]},
                 {"unit": "U02", "args": ["ab"]}, {"unit": "U03", "args": [8]}, {"unit": "U04", "args": [{}]}]
        self.write("units.json", json.dumps({u: {**about, "limits": ["fixed"]} for u, about in units.items()}))
        self.write("cases.jsonl", "".join(json.dumps(c) + "\n" for c in cases))
        # A real pipe: an in-memory stream would take text that UTF-8 cannot carry.
        done = subprocess.run([sys.executable, "-m", "reforge", "logic", "prove", str(self.dir), str(self.dir),
                               "--program", str(program), "--seconds", "1"], capture_output=True, encoding="utf-8",
                              env=dict(os.environ, PYTHONPATH=str(Path(spec.__file__).parents[1])))
        self.assertEqual((done.returncode, done.stderr), (1, ""))
        # The original answers U01 with the half character, the rebuild refuses it: a difference. U02 is refused by both.
        self.assertEqual(json.loads(done.stdout)["recorded"]["first"],
                         [{"unit": "U01", "args": ["\ud83d"], "original": {"value": "\ud83d"}, "rebuilt": {"error": True}}])

    @unittest.skipUnless(shutil.which("docker"), "Docker is needed for the tests of the Rust host")
    def test_rust_host_tests_pass(self):
        logic._docker(logic.RUST, [(logic.ROOT / "rebuild" / "host", "/src", False)],
                      ["sh", "-c", "cp -r /src /tmp/h && cd /tmp/h && cargo test --offline && "
                                   "cargo clippy --offline --all-targets -- -D warnings"])

    def test_guards_on_recorded_faults(self):
        cases = hybrid.kit.demo_python()
        used = {name: r["run"]["event"]["used"] for name, r in cases.items() if r["run"]["event"]}
        self.assertEqual(used, {"range": 9, "triada": 264, "hybrid": 264, "coherent_triada": 9, "coherent_hybrid": 264})
        self.assertEqual([n for n, r in cases.items() if r["first_divergence"]], ["range", "coherent_triada"])

    @unittest.skipUnless(shutil.which("docker"), "Docker is needed for the Rust core on Windows")
    def test_rust_matches_python_state_for_state(self):
        for rule in (lambda r: r[0] ^ (r[2] | r[4]), lambda r: sum(r) > 2):
            found, _ = hybrid.learn(self.observations(rule, skip=(3, 17)))
            self.assertIsNone(found["rust_not_run"])
            self.assertIs(found["rust_and_python_identical"], True)

    RULE = {"formula": "(a AND b)", "confirmed": True, "observed_cases": 4, "possible_cases": 4, "unknown_cases": [],
            "rust_and_python_identical": True, "rust_not_run": None}

    def rules_part(self, rules, units=None):
        page = report.render(atoms.decompose(self.dir), rules, units)
        return page.split("<h2>Confirmed rules (VEER)</h2>")[1].split("<h2>")[0]

    def test_report_shows_confirmed_rules(self):
        units = {"U01": {"module": "shop", "name": "free", "facts": ["a[0] < 3", "a[1]"]}, "U02": {"module": "m", "name": "n"}}
        part = self.rules_part({"U01": self.RULE, "U02": {**self.RULE, "rust_and_python_identical": None,
                                                          "rust_not_run": "no docker"}}, units)
        self.assertIn("<td>U01</td><td>shop.free</td><td><code>(a AND b)</code></td>", part)
        self.assertIn("a: <code>a[0] &lt; 3</code><br>b: <code>a[1]</code>", part)
        self.assertIn("<td>4 of 4</td><td>Rust and Python agree</td>", part)
        self.assertIn("<td>a: fact 1<br>b: fact 2</td>", part)  # noted "bits" have no stated meaning
        self.assertIn("only Python ran", part)
        self.assertNotIn("Not confirmed", part)

    def test_report_gives_no_formula_for_an_unconfirmed_rule(self):
        part = self.rules_part({
            "U01": {**self.RULE, "formula": "GUESS", "confirmed": False, "observed_cases": 3},
            "U02": {**self.RULE, "formula": "GUESS", "rust_and_python_identical": False},
            "U03": {"does_not_fit_veer": "both 0 and 1 for <b>"}})
        self.assertIn("No rule is confirmed.", part)
        self.assertNotIn("GUESS", part)
        self.assertNotIn("<table", part)
        for line in ("U01: 3 of 4 combinations seen", "U02: Rust and Python disagree", "U03: both 0 and 1 for &lt;b&gt;"):
            self.assertIn(line, part)

    def test_report_without_rules_says_why(self):
        self.assertIn("No rules learned yet", self.rules_part(None))
        self.assertIn("found no yes/no decision", self.rules_part({}))

    def test_logic_decide_puts_the_rules_into_the_report(self):
        self.write("units.json", json.dumps({"U01": {"module": "shop", "name": "free", "facts": ["a[0] == '\ud83d'"]}}))
        self.write("cases.jsonl", "")
        def decide():
            with mock.patch.object(logic, "decisions", return_value={"U01": self.RULE}), \
                    mock.patch("sys.stdout", io.TextIOWrapper(io.BytesIO())) as shown, \
                    mock.patch("sys.stderr", io.TextIOWrapper(io.BytesIO())) as notes:
                self.assertEqual(cli.main(["logic", "decide", "x", str(self.dir)]), 0)
                for stream in (shown, notes):
                    stream.flush()
                self.assertEqual(json.loads(shown.buffer.getvalue()), {"U01": self.RULE})
                return notes.buffer.getvalue().decode()
        self.assertIn("report.html", decide())  # no analysis here: said, and nothing written
        self.assertFalse((self.dir / "report.html").exists())
        self.write("atoms.json", json.dumps(atoms.decompose(self.dir)))
        self.assertEqual(decide(), "")
        page = (self.dir / "report.html").read_text("utf-8")
        self.assertIn("(a AND b)", page)
        self.assertIn("a[0] == &#x27;\\ud83d&#x27;", page)

    def test_server(self):
        self.write("report.html", report.render(atoms.decompose(self.dir)))
        httpd = server.make_server(self.dir, 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        base = f"http://127.0.0.1:{httpd.server_port}"
        with urlopen(base + "/api/check?a=248&b=16&channel=1&value=9") as response:
            self.assertEqual(json.load(response)["accepted"], 264)
        for url, headers, code in (("/api/check?a=x", {}, 400), ("/../mod.py", {}, 404), ("/", {"Host": "evil"}, 403)):
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(base + url, headers=headers))
            self.assertEqual(caught.exception.code, code)


if __name__ == "__main__":
    unittest.main()
