# Black box: audit mode of the compiled Triada/VEER program

Intake (orchestrator)
- Target: `hybrid.origin.bin`, a Linux x86_64 executable, mode `audit`. Built from the user's own
  Triada/VEER code, so the user has the right to study it.
- How it runs: only inside the locked container `reforge-audit` (no network, read-only, no capabilities).
- Interface known before analysis: text lines on standard input, one result line per input line on
  standard output, an error text on standard error, an exit code.
- Goal: an independent program with the same observable behaviour, written from a spec only.
- Clean-room work gives no protection against patents or contract bans.

Team A adds the inputs, outputs and modes it observes below.

## Team A observations (black-box probing, 1751 recorded cases in cases.jsonl)

Modes
- Argument `audit` is the mode under study. Other arguments (none, `audit extra`, `AUDIT`, `--help`) are a different
  path: no argument runs a demo that prints one large JSON object; wrong arguments print a usage line and exit 2.
  These are out of scope.

Input
- UTF-8 text on stdin, lines split on LF. Each line is trimmed of Unicode whitespace at both ends only, then split on
  commas into exactly 8 fields: A, B, L (bound), four residue digits for moduli 15, 16, 17, 31, and U (claimed result).
- Fields: ASCII digits only, leading zeros allowed, value <= 4294967295. No signs, no spaces around commas.
- Bounds: L <= 4079, A+B <= L, U <= 4079. Residue digit for modulus m must be < m.
- Empty input: no output, exit 0. Empty or blank line anywhere: field-count error.

Output
- One compact JSON object per valid line, keys: expected, decoded, range_ok, consistent, mismatched_moduli,
  matches_operands, used, used_ok. The array uses ", " between elements; nothing else has spaces.

Errors (stderr, exit 2, processing stops; earlier output stays)
- `line N: expected a,b,limit,r15,r16,r17,r31,used`, `line N: invalid decimal`,
  `line N: unrepresentable score or bound`, `line N: invalid residue word`, and without prefix
  `stream did not contain valid UTF-8`. Precedence: count, decimal, bound, residue.
