"""Audit residue-encoded sums: one CSV line in, one JSON line out (see spec.json)."""
import sys

MODULI = (15, 16, 17, 31)
MAX_VALUE = 15 * 16 * 17 - 1  # 4079
MAX_DECIMAL = 4294967295

# Unicode White_Space. Plain str.strip() would also remove 0x1C..0x1F.
WHITESPACE = (
    "\t\n\x0b\x0c\r \x85\xa0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000"
)


class LineError(Exception):
    pass


def parse_decimal(piece):
    # isdigit() alone accepts non-ASCII digits.
    if not (piece.isascii() and piece.isdigit()):
        raise LineError("invalid decimal")
    digits = piece.lstrip("0") or "0"
    # The length check comes first: int() refuses very long digit strings.
    if len(digits) > 10 or int(digits) > MAX_DECIMAL:
        raise LineError("invalid decimal")
    return int(digits)


def json_bool(value):
    return "true" if value else "false"


def audit_line(line):
    pieces = line.strip(WHITESPACE).split(",")
    if len(pieces) != 8:
        raise LineError("expected a,b,limit,r15,r16,r17,r31,used")
    a, b, limit, r15, r16, r17, r31, used = map(parse_decimal, pieces)
    expected = a + b
    if limit > MAX_VALUE or expected > limit or used > MAX_VALUE:
        raise LineError("unrepresentable score or bound")
    residues = (r15, r16, r17, r31)
    if any(r >= m for r, m in zip(residues, MODULI)):
        raise LineError("invalid residue word")

    # Chinese remainder theorem: each factor is 1 mod its own modulus, 0 mod the others.
    decoded = (2176 * r15 + 3825 * r16 + 2160 * r17) % 4080
    mismatched = [str(m) for r, m in zip(residues, MODULI) if expected % m != r]
    return (
        f'{{"expected":{expected},"decoded":{decoded}'
        f',"range_ok":{json_bool(decoded <= limit)}'
        f',"consistent":{json_bool(decoded % 31 == r31)}'
        f',"mismatched_moduli":[{", ".join(mismatched)}]'
        f',"matches_operands":{json_bool(not mismatched)}'
        f',"used":{used},"used_ok":{json_bool(used == expected)}}}\n'
    )


def main():
    if sys.argv[1:] not in ([], ["audit"]):
        sys.stderr.buffer.write(b"only the audit mode is supported\n")
        return 2
    # Binary streams: LF only, and no dependence on the console encoding.
    for number, raw in enumerate(sys.stdin.buffer, 1):
        try:
            output = audit_line(raw.decode("utf-8"))
        except UnicodeDecodeError:
            sys.stderr.buffer.write(b"stream did not contain valid UTF-8\n")
            return 2
        except LineError as error:
            sys.stderr.buffer.write(f"line {number}: {error}\n".encode())
            return 2
        sys.stdout.buffer.write(output.encode())
        sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
