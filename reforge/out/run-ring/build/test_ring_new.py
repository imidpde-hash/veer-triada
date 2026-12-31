"""Black-box tests for ring_new.py, written from spec.json alone.

Every test runs the program as a subprocess: one JSON request on stdin, one
JSON reply on stdout. Every run is also checked against the I/O contract:
exit code 0, nothing on stderr, and exactly one JSON object followed by a
newline on stdout.

Run:  PYTHONDONTWRITEBYTECODE=1 python test_ring_new.py
"""
import json
import os
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROGRAM = HERE / "ring_new.py"
SPEC = json.loads((HERE / "spec.json").read_text(encoding="utf-8"))
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

LIMIT = 2 ** 1024          # arguments must have absolute value below this
FAIL = {"ok": False}
OK_ADD = {"op": "add", "n": 8, "canonical_zero": True, "args": [1, 2]}  # valid base request

ARITY = {
    "norm": 1, "add": 2, "sub": 2, "neg": 1, "rot": 2, "ctz": 1,
    "is_negative": 1, "encode": 1, "decode": 1, "residue": 1,
    "mask": 0, "sign_bit": 0, "fold": 2, "nfold": 2,
}


def req(op, n, cz, *args):
    return {"op": op, "n": n, "canonical_zero": cz, "args": list(args)}


def ok(result):
    return {"ok": True, "result": result}


def as_bytes(request):
    """bytes are sent unchanged; anything else is serialised as JSON."""
    return request if isinstance(request, bytes) else json.dumps(request).encode("utf-8")


def run_raw(data):
    """Run the program once: (exit code, stdout bytes, stderr bytes)."""
    proc = subprocess.run([sys.executable, str(PROGRAM)], input=data,
                          capture_output=True, env=ENV, timeout=30)
    return proc.returncode, proc.stdout, proc.stderr


def canon(value):
    """Canonical JSON text, so that true != 1 and 255 != 255.0 when compared."""
    return json.dumps(value, sort_keys=True)


class ContractCase(unittest.TestCase):
    """Base class: run requests and enforce the I/O contract on every reply."""

    maxDiff = None

    def check_contract(self, label, code, out, err):
        self.assertEqual(code, 0, f"{label}: exit code")
        self.assertEqual(err, b"", f"{label}: stderr must be empty")
        self.assertTrue(out.endswith(b"\n"), f"{label}: stdout must end with a newline: {out!r}")
        reply = json.loads(out.decode("utf-8"))   # fails on zero or several JSON values
        self.assertIsInstance(reply, dict, f"{label}: reply must be a JSON object")
        if reply.get("ok") is True:
            self.assertEqual(set(reply), {"ok", "result"}, f"{label}: keys of a success reply")
        else:
            self.assertEqual(canon(reply), canon(FAIL), f"{label}: a failure is exactly {{\"ok\": false}}")
        return reply

    def call(self, request):
        data = as_bytes(request)
        return self.check_contract(repr(request)[:200], *run_raw(data))

    def call_many(self, requests):
        """Run many requests in parallel; returns replies in input order."""
        datas = [as_bytes(r) for r in requests]
        with ThreadPoolExecutor(max_workers=8) as pool:
            raws = list(pool.map(run_raw, datas))
        return [self.check_contract(repr(r)[:200], *raw) for r, raw in zip(requests, raws)]

    def assertReply(self, request, expected):
        self.assertEqual(canon(self.call(request)), canon(expected), repr(request)[:200])

    def assertTable(self, rows):
        """rows: list of (request, expected reply); run in parallel, one subTest each."""
        replies = self.call_many([r for r, _ in rows])
        for (request, expected), reply in zip(rows, replies):
            with self.subTest(request=repr(request)[:200]):
                self.assertEqual(canon(reply), canon(expected))

    def assertAllFail(self, requests):
        self.assertTable([(r, FAIL) for r in requests])


# --------------------------------------------------------------------------
# 1. One test per example in spec.json
# --------------------------------------------------------------------------

class SpecExamples(ContractCase):
    """Generated below: test_example_NN_<op> for every spec example."""


def _example_test(example):
    def test(self):
        self.assertReply(example["input"], example["output"])
    return test


for _i, _ex in enumerate(SPEC["examples"]):
    _inp = _ex["input"]
    _label = _inp.get("op", "object") if isinstance(_inp, dict) else "non_object"
    setattr(SpecExamples, f"test_example_{_i:02d}_{_label}", _example_test(_ex))


# --------------------------------------------------------------------------
# 2. Invalid requests: exactly {"ok": false}, exit 0, empty stderr
# --------------------------------------------------------------------------

class InvalidRequests(ContractCase):

    def test_malformed_or_empty_input(self):
        self.assertAllFail([
            b"", b"   \n", b"{", b'{"op": "add"', b"not json", b"{'op': 'add'}",
            b"[1, 2", b"\xff\xfe\x00garbage", b'{"op": "add", "n": 8,}',
        ])

    def test_non_object_json(self):
        self.assertAllFail([
            [], ["add", 8, True, [1, 2]], "add", 5, 1.5, None, True, False,
        ])

    def test_missing_key(self):
        rows = [{}]
        for key in ("op", "n", "canonical_zero", "args"):
            r = dict(OK_ADD)
            del r[key]
            rows.append(r)
        self.assertAllFail(rows)

    def test_unknown_or_miscased_op(self):
        bad_ops = ["ADD", "Add", "mul", "", " add", "add ", "Norm", "isNegative",
                   None, 5, True, ["add"], {"op": "add"}]
        self.assertAllFail([dict(OK_ADD, op=o) for o in bad_ops])

    def test_bad_n(self):
        bad_n = [1, 0, 65, -8, 2 ** 70, 8.0, 8.5, "8", True, False, None, [8], {"n": 8}]
        self.assertAllFail([dict(OK_ADD, n=v) for v in bad_n])

    def test_bad_canonical_zero(self):
        bad = [1, 0, "true", "false", None, [], {}, 1.0]
        self.assertAllFail([dict(OK_ADD, canonical_zero=v) for v in bad])

    def test_args_not_array(self):
        bad = ["1,2", {"0": 1, "1": 2}, None, 5, True, "[1, 2]"]
        self.assertAllFail([dict(OK_ADD, args=v) for v in bad])

    def test_wrong_arity_for_every_op(self):
        rows = []
        for op, arity in ARITY.items():
            for length in range(4):
                if length != arity:
                    rows.append(req(op, 8, True, *([1] * length)))
        self.assertAllFail(rows)

    def test_non_integer_argument(self):
        bad_values = [1.5, 2.0, 0.0, -1.0, True, False, "1", None, [1], {"v": 1}]
        rows = []
        for v in bad_values:
            rows += [req("add", 8, True, v, 1), req("add", 8, False, 1, v),
                     req("norm", 8, True, v), req("encode", 8, True, v),
                     req("fold", 8, True, v, 3), req("fold", 8, True, 5, v),
                     req("rot", 8, True, 1, v)]
        self.assertAllFail(rows)

    def test_argument_magnitude_limit(self):
        too_big = [LIMIT, -LIMIT, LIMIT + 1, 2 ** 1025, -(2 ** 2000)]
        rows = []
        for v in too_big:
            rows += [req("add", 64, True, v, 1), req("sub", 8, False, 1, v),
                     req("norm", 8, False, v), req("rot", 8, True, 1, v),
                     req("decode", 8, True, v), req("fold", 8, True, v, 3),
                     req("nfold", 8, True, v, 3)]
        self.assertAllFail(rows)

    def test_n_and_mode_validated_for_every_op(self):
        self.assertAllFail([
            req("fold", 1, True, 5, 3), req("nfold", 65, False, 5, 3),
            req("mask", 0, True), req("sign_bit", 65, True),
            req("mask", True, True), req("sign_bit", 8, "true"),
            req("fold", 8, None, 5, 3), req("nfold", 8, 0, 5, 3),
            req("ctz", 8, 1, 4), req("residue", 8.0, True, 4),
        ])

    def test_encode_out_of_range(self):
        self.assertAllFail([
            req("encode", 8, True, 128), req("encode", 8, False, -128),
            req("encode", 8, True, 1000), req("encode", 8, True, -1000),
            req("encode", 2, True, 2), req("encode", 2, False, -2),
            req("encode", 64, True, 2 ** 63), req("encode", 64, True, -(2 ** 63)),
        ])

    def test_fold_and_nfold_domain(self):
        rows = []
        for op in ("fold", "nfold"):
            rows += [req(op, 8, True, -1, 3), req(op, 8, True, 5, 0),
                     req(op, 8, True, 5, -1), req(op, 8, True, 5, 1025),
                     req(op, 8, True, -(LIMIT - 1), 8), req(op, 8, True, 5, LIMIT - 1)]
        self.assertAllFail(rows)


# --------------------------------------------------------------------------
# 3. Valid boundaries
# --------------------------------------------------------------------------

class ValidBoundaries(ContractCase):

    def test_largest_accepted_arguments(self):
        big = LIMIT - 1                      # low 64 bits all ones
        self.assertTable([
            (req("norm", 8, False, big), ok(255)),
            (req("norm", 8, False, -big), ok(1)),                     # -(2^1024 - 1) mod 256 = 1
            (req("add", 64, True, big, big), ok(0)),                  # spec: both read as 2^64 - 1
            (req("add", 64, False, big, big), ok(2 ** 64 - 1)),
            (req("rot", 8, True, 1, big), ok(1 << (big % 8))),
            (req("rot", 8, True, 1, -big), ok(1 << (-big % 8))),
            (req("fold", 8, True, big, 1024), ok(0)),                 # fold(2^k - 1, k) = 0
            (req("fold", 8, True, 2 ** 1023, 1023), ok(1)),           # fold(2^k, k) = 1
        ])

    def test_width_bounds(self):
        self.assertTable([
            (req("mask", 2, False), ok(3)),
            (req("sign_bit", 2, True), ok(2)),
            (req("mask", 64, False), ok(18446744073709551615)),
            (req("sign_bit", 64, False), ok(2 ** 63)),
            (req("mask", 8, True), ok(255)),
        ])

    def test_encode_range_edges(self):
        self.assertTable([
            (req("encode", 64, True, 2 ** 63 - 1), ok(2 ** 63 - 1)),
            (req("encode", 64, False, -(2 ** 63 - 1)), ok(2 ** 63)),
            (req("encode", 2, True, 1), ok(1)),
            (req("encode", 2, True, 0), ok(0)),
            (req("encode", 2, True, -1), ok(2)),
        ])

    def test_extra_keys_ignored(self):
        self.assertTable([
            (dict(OK_ADD, note="x", extra=[1, 2], nested={"op": "mul"}), ok(3)),
            (dict(req("mask", 8, False), args_extra=[1]), ok(255)),
        ])


# --------------------------------------------------------------------------
# 4. Behaviour statements from the spec text (beyond the example list)
# --------------------------------------------------------------------------

class Behaviour(ContractCase):

    def test_norm(self):
        self.assertTable([
            (req("norm", 8, False, -1), ok(255)), (req("norm", 8, True, -1), ok(0)),
            (req("norm", 8, False, 511), ok(255)), (req("norm", 8, True, 511), ok(0)),
            (req("norm", 8, False, 256), ok(0)), (req("norm", 8, True, 256), ok(0)),
            (req("norm", 8, True, 261), ok(5)), (req("norm", 8, True, -2), ok(254)),
            (req("norm", 8, False, -8), ok(248)),
        ])

    def test_add(self):
        self.assertTable([
            (req("add", 8, True, 5, 250), ok(0)), (req("add", 8, True, 255, 255), ok(0)),
            (req("add", 8, True, 200, 100), ok(45)),
            (req("add", 8, False, 5, 250), ok(255)), (req("add", 8, False, 255, 255), ok(255)),
            (req("add", 8, False, 255, 0), ok(255)), (req("add", 8, False, 0, 0), ok(0)),
            (req("add", 8, False, 1, 255), ok(1)), (req("add", 8, False, 200, 100), ok(45)),
            (req("add", 8, False, -1, 1), ok(1)),     # -1 is read as 255 (minus zero)
        ])

    def test_sub(self):
        self.assertTable([
            (req("sub", 8, True, 3, 7), ok(251)), (req("sub", 8, True, 0, 0), ok(0)),
            (req("sub", 8, False, 0, 255), ok(0)), (req("sub", 8, False, 5, 0), ok(5)),
            (req("sub", 3, False, 5, 5), ok(7)), (req("sub", 8, False, 0, 0), ok(255)),
            (req("sub", 8, False, 255, 255), ok(255)), (req("sub", 8, False, 77, 77), ok(255)),
        ])

    def test_neg(self):
        self.assertTable([
            (req("neg", 8, False, 0), ok(255)), (req("neg", 8, True, 0), ok(0)),
            (req("neg", 8, False, 255), ok(0)), (req("neg", 8, True, 255), ok(0)),
            (req("neg", 8, False, 300), ok(211)), (req("neg", 8, True, 300), ok(211)),
            (req("neg", 8, False, -1), ok(0)), (req("neg", 8, True, -1), ok(0)),
        ])

    def test_rot(self):
        self.assertTable([
            (req("rot", 8, True, 1, -1), ok(128)), (req("rot", 8, True, 1, 9), ok(2)),
            (req("rot", 8, True, 1, 8), ok(1)), (req("rot", 8, False, 3, 7), ok(129)),
            (req("rot", 64, False, 1, -1), ok(9223372036854775808)),
            (req("rot", 8, True, 1, 10 ** 18), ok(1)), (req("rot", 8, True, 1, -10 ** 18), ok(1)),
            (req("rot", 8, True, 1, 0), ok(1)), (req("rot", 8, True, 1, -16), ok(1)),
            (req("rot", 8, False, 0, 3), ok(0)), (req("rot", 8, True, 0, 3), ok(0)),
            (req("rot", 8, False, 255, 5), ok(255)), (req("rot", 8, True, 255, 5), ok(0)),
            (req("rot", 8, True, 5, 3), ok(40)), (req("rot", 8, True, 300, 1), ok(88)),
        ])

    def test_rot_equals_multiplication_by_power_of_two(self):
        n, m = 5, 31
        rows = [(req("rot", n, False, a, k), ok(a * 2 ** (k % n) % m))
                for a in range(1, m) for k in (-7, -1, 1, 2, 4, 6, 13)]
        self.assertTable(rows)

    def test_ctz(self):
        for cz in (True, False):
            self.assertTable([
                (req("ctz", 8, cz, 0), ok(8)), (req("ctz", 8, cz, 255), ok(0)),
                (req("ctz", 8, cz, 256), ok(8)), (req("ctz", 8, cz, -8), ok(3)),
                (req("ctz", 8, cz, 128), ok(7)), (req("ctz", 64, cz, 0), ok(64)),
                (req("ctz", 64, cz, 2 ** 63), ok(63)),
            ])

    def test_is_negative(self):
        for cz in (True, False):
            self.assertTable([
                (req("is_negative", 8, cz, 255), ok(True)), (req("is_negative", 8, cz, 128), ok(True)),
                (req("is_negative", 8, cz, 127), ok(False)), (req("is_negative", 8, cz, -1), ok(True)),
                (req("is_negative", 8, cz, 256), ok(False)), (req("is_negative", 8, cz, 0), ok(False)),
            ])

    def test_encode(self):
        for cz in (True, False):
            self.assertTable([
                (req("encode", 8, cz, -1), ok(254)), (req("encode", 8, cz, -127), ok(128)),
                (req("encode", 8, cz, 127), ok(127)), (req("encode", 8, cz, 0), ok(0)),
            ])

    def test_decode(self):
        for cz in (True, False):
            self.assertTable([
                (req("decode", 8, cz, 255), ok(0)), (req("decode", 8, cz, 128), ok(-127)),
                (req("decode", 8, cz, 127), ok(127)), (req("decode", 8, cz, -2), ok(-1)),
                (req("decode", 8, cz, 261), ok(5)), (req("decode", 8, cz, 0), ok(0)),
            ])

    def test_residue(self):
        for cz in (True, False):
            self.assertTable([
                (req("residue", 8, cz, 255), ok(0)), (req("residue", 8, cz, 254), ok(254)),
                (req("residue", 8, cz, 300), ok(44)), (req("residue", 8, cz, -1), ok(0)),
                (req("residue", 8, cz, 0), ok(0)),
            ])

    def test_fold(self):
        self.assertTable([
            (req("fold", 8, True, 255, 8), ok(0)), (req("fold", 8, False, 256, 8), ok(1)),
            (req("fold", 8, True, 7, 1), ok(0)), (req("fold", 8, True, 2 ** 100, 7), ok(4)),
            (req("fold", 8, True, 0, 5), ok(0)), (req("fold", 8, True, 2 ** 13 - 1, 13), ok(0)),
            (req("fold", 8, True, 2 ** 13, 13), ok(1)), (req("fold", 64, False, 12345, 1), ok(0)),
            (req("fold", 2, True, 1000, 10), ok(1000 % 1023)),
        ])

    def test_nfold(self):
        self.assertTable([
            (req("nfold", 8, True, 2, 1), ok(2)), (req("nfold", 8, True, 3, 1), ok(0)),
            (req("nfold", 8, False, 256, 8), ok(256)), (req("nfold", 8, True, 2 ** 100, 7), ok(4)),
            (req("nfold", 8, True, 0, 9), ok(0)), (req("nfold", 8, True, 0, 1024), ok(0)),
            (req("nfold", 8, True, LIMIT - 1, 1024), ok(LIMIT - 1)),
        ])

    def test_fold_and_nfold_ignore_n_and_mode(self):
        rows = []
        for n in (2, 8, 64):
            for cz in (True, False):
                rows += [(req("fold", n, cz, 2 ** 100, 7), ok(4)),
                         (req("nfold", n, cz, 256, 8), ok(256))]
        self.assertTable(rows)


# --------------------------------------------------------------------------
# 5. Properties stated in the spec
# --------------------------------------------------------------------------

class Properties(ContractCase):

    def test_add_and_sub_exhaustive_n3(self):
        """Exact definitions of add and sub for every word pair, n = 3, both modes."""
        n, m = 3, 7
        rows = []
        for a in range(m + 1):
            for b in range(m + 1):
                # canonical_zero true
                rows.append((req("add", n, True, a, b), ok((a + b) % m)))
                rows.append((req("sub", n, True, a, b), ok((a - b) % m)))
                # canonical_zero false: 0 only for 0+0 / 0-M, else the value in 1..M
                add_f = 0 if (a, b) == (0, 0) else (a + b - 1) % m + 1
                sub_f = 0 if (a, b) == (0, m) else (a - b - 1) % m + 1
                rows.append((req("add", n, False, a, b), ok(add_f)))
                rows.append((req("sub", n, False, a, b), ok(sub_f)))
        self.assertTable(rows)

    def test_canonical_true_never_gives_minus_zero(self):
        n, m = 4, 15
        words = [0, 1, 7, 8, 14, 15, -1, 16, 31]
        requests = [req("norm", n, True, a) for a in words]
        requests += [req("neg", n, True, a) for a in words]
        requests += [req("rot", n, True, a, k) for a in words for k in (-1, 2, 5)]
        requests += [req("add", n, True, a, b) for a in words for b in (0, 1, 15)]
        requests += [req("sub", n, True, a, b) for a in words for b in (0, 1, 15)]
        for request, reply in zip(requests, self.call_many(requests)):
            with self.subTest(request=request):
                self.assertIs(reply["ok"], True)
                self.assertIs(type(reply["result"]), int)
                self.assertTrue(0 <= reply["result"] < m)

    def test_decode_undoes_encode(self):
        for n in (2, 3, 8):
            s = 2 ** (n - 1)
            values = range(-(s - 1), s) if n < 8 else (-(s - 1), -64, -1, 0, 1, 64, s - 1)
            values = list(values)
            words = self.call_many([req("encode", n, True, v) for v in values])
            for w in words:
                self.assertIs(w["ok"], True)
                self.assertNotEqual(w["result"], 2 ** n - 1, "encode never gives minus zero")
            decoded = self.call_many([req("decode", n, False, w["result"]) for w in words])
            for v, d in zip(values, decoded):
                with self.subTest(n=n, v=v):
                    self.assertEqual(canon(d), canon(ok(v)))

    def test_decode_of_add_is_signed_sum_n3_both_modes(self):
        n, s = 3, 4
        vals = range(-(s - 1), s)
        enc = {v: (v if v >= 0 else 2 ** n - 1 + v) for v in vals}   # checked by encode tests
        pairs = [(v, w) for v in vals for w in vals if -(s - 1) <= v + w <= s - 1]
        for cz in (True, False):
            sums = self.call_many([req("add", n, cz, enc[v], enc[w]) for v, w in pairs])
            decoded = self.call_many([req("decode", n, cz, r["result"]) for r in sums])
            for (v, w), d in zip(pairs, decoded):
                with self.subTest(cz=cz, v=v, w=w):
                    self.assertEqual(canon(d), canon(ok(v + w)))


# --------------------------------------------------------------------------
# 6. Determinism and speed
# --------------------------------------------------------------------------

class RunProperties(ContractCase):

    def test_same_request_same_reply(self):
        for request in (req("rot", 64, False, 12345, -3), dict(OK_ADD, n=1), b"{"):
            outs = set()
            for _ in range(3):
                code, out, err = run_raw(as_bytes(request))
                self.check_contract(repr(request), code, out, err)
                outs.add(out)
            self.assertEqual(len(outs), 1, request)

    def test_each_request_finishes_well_under_one_second(self):
        heavy = [
            req("fold", 8, True, LIMIT - 1, 1023),
            req("nfold", 8, True, LIMIT - 1, 1024),
            req("rot", 64, False, LIMIT - 1, -(LIMIT - 1)),
            req("add", 64, True, LIMIT - 1, -(LIMIT - 1)),
            b"[" * 200000,                                   # deep nesting
            b'{"op": "add", "n": 8, "canonical_zero": true, "args": [' + b"9" * 6000 + b", 1]}",
        ]
        for request in heavy:
            start = time.perf_counter()
            self.call(request)
            elapsed = time.perf_counter() - start
            self.assertLess(elapsed, 1.0, f"{repr(request)[:80]} took {elapsed:.2f}s")


if __name__ == "__main__":
    unittest.main(verbosity=1)
