"""Black-box tests for audit_new.py: real subprocess, bytes in, bytes out."""
import json
import subprocess
import sys
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROGRAM = HERE / "audit_new.py"
SPEC = json.loads((HERE / "spec.json").read_text(encoding="utf-8"))

OK = b"0,0,100,0,0,0,0,0"
OK_OUT = (b'{"expected":0,"decoded":0,"range_ok":true,"consistent":true,'
          b'"mismatched_moduli":[],"matches_operands":true,"used":0,"used_ok":true}\n')

COUNT = "expected a,b,limit,r15,r16,r17,r31,used"
DECIMAL = "invalid decimal"
RANGE = "unrepresentable score or bound"
RESIDUE = "invalid residue word"
UTF8_ERR = b"stream did not contain valid UTF-8\n"

WHITESPACE = [0x09, 0x0B, 0x0C, 0x0D, 0x20, 0x85, 0xA0, 0x1680,
              *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F, 0x3000]


def run(data, *args):
    done = subprocess.run([sys.executable, str(PROGRAM), *args],
                          input=data, capture_output=True, timeout=60)
    return done.returncode, done.stdout, done.stderr


def to_bytes(text):
    return text.encode("utf-8", "surrogateescape")


class Base(unittest.TestCase):
    maxDiff = None

    def ok(self, data, out=OK_OUT):
        self.assertEqual(run(data), (0, out, b""))

    def fails(self, data, message, line=1, out=b""):
        self.assertEqual(run(data), (2, out, f"line {line}: {message}\n".encode()))


class SpecExamples(Base):
    def check(self, *args):
        self.assertTrue(SPEC["examples"])
        for i, example in enumerate(SPEC["examples"]):
            want = example["output"]
            with self.subTest(example=i, stdin=ascii(example["input"]["stdin"])):
                self.assertEqual(
                    run(to_bytes(example["input"]["stdin"]), *args),
                    (want["exit"], to_bytes(want["stdout"]), to_bytes(want["stderr"])))

    def test_examples_without_argument(self):
        self.check()

    def test_examples_with_audit_argument(self):
        self.check("audit")


class Lines(Base):
    def test_final_line_without_newline(self):
        self.ok(OK)
        self.ok(OK + b"\n" + OK, OK_OUT * 2)
        self.fails(b"x", COUNT)
        self.fails(OK + b"\n ", COUNT, line=2, out=OK_OUT)
        self.assertEqual(run(OK + b"\n\xff"), (2, OK_OUT, UTF8_ERR))

    def test_only_lf_splits_lines(self):
        for char in "\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029":
            with self.subTest(char=ascii(char)):
                sep = char.encode("utf-8")
                self.fails(OK + sep + OK + b"\n", COUNT)
                self.fails(b"0,0,100,0,0,0,0" + sep + b",0\n", DECIMAL)

    def test_line_number_counts_valid_lines(self):
        self.fails((OK + b"\n") * 11 + b"x\n", COUNT, line=12, out=OK_OUT * 11)

    def test_stops_at_first_error(self):
        self.fails(b"x\n\xff\n" + OK + b"\n", COUNT)


class Whitespace(Base):
    def test_every_whitespace_character_is_stripped_at_both_ends(self):
        for code in WHITESPACE:
            with self.subTest(code=hex(code)):
                ws = chr(code).encode("utf-8")
                self.ok(ws + ws + OK + ws + ws + b"\n")
        everything = "".join(map(chr, WHITESPACE)).encode("utf-8")
        self.ok(everything + OK + everything + b"\r\r\n")

    def test_whitespace_only_line_is_a_count_error(self):
        self.fails("".join(map(chr, WHITESPACE)).encode("utf-8") + b"\n", COUNT)

    def test_other_characters_are_not_stripped(self):
        for code in (0x00, 0x08, 0x0E, 0x1C, 0x1D, 0x1E, 0x1F, 0x7F, 0x84, 0x86,
                     0x180E, 0x200B, 0x200C, 0x200D, 0x2060, 0x2800, 0xFEFF):
            with self.subTest(code=hex(code)):
                char = chr(code).encode("utf-8")
                self.fails(char + OK + b"\n", DECIMAL)
                self.fails(OK + char + b"\n", DECIMAL)

    def test_no_whitespace_around_inner_commas(self):
        for code in WHITESPACE:
            with self.subTest(code=hex(code)):
                ws = chr(code).encode("utf-8")
                self.fails(b"0" + ws + b",0,100,0,0,0,0,0\n", DECIMAL)
                self.fails(b"0," + ws + b"0,100,0,0,0,0,0\n", DECIMAL)


class FieldCount(Base):
    def test_wrong_counts(self):
        for line in (b"0", b"0,0,100,0,0,0,0", OK + b",0", b"," + OK, OK + b",",
                     b"0 0 100 0 0 0 0 0", b"0\t0\t100\t0\t0\t0\t0\t0", b"   "):
            with self.subTest(line=line):
                self.fails(line + b"\n", COUNT)

    def test_eight_empty_pieces_are_a_decimal_error(self):
        self.fails(b",,,,,,,\n", DECIMAL)


class Decimals(Base):
    def test_bad_piece_in_every_position(self):
        for position in range(8):
            with self.subTest(position=position):
                pieces = OK.split(b",")
                pieces[position] = b"x"
                self.fails(b",".join(pieces) + b"\n", DECIMAL)

    def test_bad_forms(self):
        for piece in ("", "+1", "-1", "-0", "1.0", "1e1", "0x1", "1_0", "1 0", "a",
                      "\u0661", "\uff11", "\u00b2", "\u0967", "0\u0660", "1\x00"):
            with self.subTest(piece=ascii(piece)):
                self.fails(f"0,0,100,{piece},0,0,0,0\n".encode("utf-8"), DECIMAL)

    def test_upper_limit(self):
        self.fails(b"4294967295,0,100,0,0,0,0,0\n", RANGE)
        self.fails(b"4294967295,4294967295,4079,0,0,0,0,0\n", RANGE)
        self.fails(b"0004294967295,0,100,0,0,0,0,0\n", RANGE)
        for big in (b"4294967296", b"0004294967296", b"9999999999", b"10000000000",
                    b"18446744073709551616", b"9" * 5000, b"0" * 5000 + b"9" * 5000):
            with self.subTest(length=len(big), start=big[:20]):
                self.fails(big + b",0,100,0,0,0,0,0\n", DECIMAL)

    def test_leading_zeros(self):
        for count in (1, 22, 4299, 4300, 4301, 100_000):
            with self.subTest(count=count):
                zeros = b"0" * count
                line = b",".join(zeros + p for p in b"1,2,100,3,3,3,3,3".split(b","))
                self.ok(line + b"\n",
                        OK_OUT.replace(b'"expected":0,"decoded":0', b'"expected":3,"decoded":3')
                        .replace(b'"used":0', b'"used":3'))


class RangeAndResidue(Base):
    def test_range_boundaries(self):
        r = b",14,15,16,18,"  # residues of 4079
        full = (b'{"expected":4079,"decoded":4079,"range_ok":true,"consistent":true,'
                b'"mismatched_moduli":[],"matches_operands":true,"used":4079,"used_ok":true}\n')
        self.ok(b"4079,0,4079" + r + b"4079\n", full)
        self.ok(b"2000,2079,4079" + r + b"4079\n", full)
        self.fails(b"2000,2080,4079" + r + b"4079\n", RANGE)
        self.fails(b"4079,0,4078" + r + b"4079\n", RANGE)
        self.fails(b"4079,0,4079" + r + b"4080\n", RANGE)
        self.fails(b"0,0,4080,0,0,0,0,0\n", RANGE)
        self.fails(b"0,1,0,0,0,0,0,0\n", RANGE)
        self.ok(b"0,0,0,0,0,0,0,0\n")

    def test_residue_boundaries(self):
        for position, modulus in ((3, 15), (4, 16), (5, 17), (6, 31)):
            with self.subTest(modulus=modulus):
                pieces = OK.split(b",")
                pieces[position] = str(modulus - 1).encode()
                self.assertEqual(run(b",".join(pieces) + b"\n")[0], 0)
                pieces[position] = str(modulus).encode()
                self.fails(b",".join(pieces) + b"\n", RESIDUE)
                pieces[position] = b"4294967295"
                self.fails(b",".join(pieces) + b"\n", RESIDUE)


class Precedence(Base):
    def test_one_line_with_several_errors(self):
        self.fails(b"x,0,4080,15,0,0,0\n", COUNT)
        self.fails(b"0,0,4080,15,0,0,0,x\n", DECIMAL)
        self.fails(b"0,0,4080,0,0,0,4294967296,0\n", DECIMAL)
        self.fails(b"0,0,4080,15,0,0,0,0\n", RANGE)
        self.fails(b"0,0,100,15,16,17,31,4080\n", RANGE)

    def test_utf8_error_comes_first(self):
        self.assertEqual(run(b"x,\xff\n"), (2, b"", UTF8_ERR))
        self.assertEqual(run(b"x\n\xff\n"), (2, b"", b"line 1: " + COUNT.encode() + b"\n"))


class Utf8(Base):
    def test_malformed_sequences(self):
        for bad in (b"\x80", b"\xc0\xaf", b"\xe2\x82", b"\xed\xa0\x80",
                    b"\xf4\x90\x80\x80", b"\xf8\x88\x80\x80\x80"):
            with self.subTest(bad=bad):
                self.assertEqual(run(OK + b"\n" + OK + bad + b"\n"), (2, OK_OUT, UTF8_ERR))

    def test_valid_multibyte_text_is_not_a_utf8_error(self):
        self.fails("\U0001f600\n".encode("utf-8"), COUNT)


def template(a, b, limit, digits, used, decoded):
    """Expected output line, with decoded supplied by the caller."""
    total = a + b
    wrong = [m for m, r in zip((15, 16, 17, 31), digits) if total % m != r]
    flag = lambda value: "true" if value else "false"
    return (f'{{"expected":{total},"decoded":{decoded},"range_ok":{flag(decoded <= limit)},'
            f'"consistent":{flag(decoded % 31 == digits[3])},'
            f'"mismatched_moduli":{wrong},"matches_operands":{flag(not wrong)},'
            f'"used":{used},"used_ok":{flag(used == total)}}}\n').encode()


class Values(Base):
    def test_decoding_of_every_residue_combination(self):
        lines, want = [], []
        for x in range(4080):
            a, b, limit = x // 3, x // 5, 4079 - x // 4
            digits = (x % 15, x % 16, x % 17, x % 31 if x % 2 else x % 29)
            used = a + b if x % 3 else x
            lines.append(",".join(map(str, (a, b, limit, *digits, used))) + "\n")
            want.append(template(a, b, limit, digits, used, x))
        self.ok("".join(lines).encode(), b"".join(want))

    def test_range_ok_boundary(self):
        self.ok(b"0,0,5,5,5,5,5,0\n", template(0, 0, 5, (5, 5, 5, 5), 0, 5))
        self.ok(b"0,0,4,5,5,5,5,0\n", template(0, 0, 4, (5, 5, 5, 5), 0, 5))

    def test_every_subset_of_mismatched_moduli(self):
        for mask in range(16):
            with self.subTest(mask=mask):
                digits = [mask >> i & 1 for i in range(4)]
                names = [str(m) for m, d in zip((15, 16, 17, 31), digits) if d]
                line = "0,0,100," + ",".join(map(str, digits)) + ",0\n"
                code, out, err = run(line.encode())
                self.assertEqual((code, err), (0, b""))
                self.assertIn(('"mismatched_moduli":[' + ", ".join(names) + "],").encode(), out)


class Streaming(Base):
    def test_output_appears_while_input_is_open_and_error_ends_the_program(self):
        with subprocess.Popen([sys.executable, str(PROGRAM)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            guard = threading.Timer(20, process.kill)
            guard.start()
            try:
                process.stdin.write(OK + b"\n")
                process.stdin.flush()
                self.assertEqual(process.stdout.readline(), OK_OUT)
                process.stdin.write(b"x\n")
                process.stdin.flush()
                self.assertEqual(process.stderr.readline(), b"line 2: " + COUNT.encode() + b"\n")
                self.assertEqual(process.wait(), 2)  # stdin is still open here
            finally:
                guard.cancel()
                process.kill()

    def test_output_precedes_error_on_a_shared_stream(self):
        done = subprocess.run([sys.executable, str(PROGRAM)], input=OK + b"\nx\n",
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        self.assertEqual(done.stdout, OK_OUT + b"line 2: " + COUNT.encode() + b"\n")


if __name__ == "__main__":
    unittest.main()
