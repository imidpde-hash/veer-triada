# Team A notes: audit mode

## Static facts (reforge inspect / analyze --deep on hybrid.origin.bin)
- ELF, amd64, 64-bit, 568056 bytes, sha256 4eea51f9...2a51 (atoms.json, files[0]).
- No exports; entropy 6.25; no high-entropy ranges; Rust toolchain commit detected (atoms.json, inspection.facts).
- analyze reported functions: 0, so atoms.json holds no internal names (ledger.jsonl line 1; report.html).
- `unavailable` entries (complete list):
  - `inspect-binary-layout`: "The initial real-verified pwntools artifact profile supports Linux x64 only."
- Evidence files in analysis/rea/: byte-entropy, elf-notes, go-binary, native-exports, rust-binary.

## What was verified (black box, in the locked container only)
- 1751 probe cases recorded in cases.jsonl (adapter format). Every one was compared against a behaviour model
  written from the spec rules (exit code, every stdout line, stderr text): 0 differences.
- Coverage: sweeps of A, B, L (0..10 and 0..100), L boundary 4079/4080 and powers of two up to 126481, U 0..20 and
  4079/4080, each residue at m-1, m, and large values, u32 max and max+1 in every field, 20-digit values,
  signs, spaces, tabs, hex, exponent, decimal point, underscore, Arabic-Indic and full-width digits, BOM,
  zero-width space, NUL, control chars 0x1C/0x1F, 10 Unicode whitespace kinds, CR/CRLF/lone CR, trailing and leading
  commas, other separators, 7/9/10/3/1 fields, empty and blank lines at start/middle/end, invalid UTF-8 at line 1,
  line 2 and mid-line, multi-line runs of up to 50 lines, an error after 2 and after 5 good lines, 800 randomized
  cases (valid, malformed and multi-line mixes).
- Rules found: expected = A+B; decoded = CRT of the first three residues over 4080; range_ok = decoded <= L;
  consistent = decoded mod 31 equals the mod-31 digit; mismatched_moduli = moduli whose digit differs from
  expected mod m; matches_operands = that list is empty; used echoes U; used_ok = U equals A+B.

## Uncertain / not verified
- Whether A+B overflow is checked as a sum or per field: both give the same observable error, so it does not matter
  for compatibility.
- Behaviour on a broken stdout pipe, on extremely long lines (megabytes), or on more than ~50 lines per call.
- Invalid UTF-8 detection is per line; whether a later line's invalid bytes could suppress earlier output under
  buffering was not seen (earlier output always appeared).
- stdout buffering/flush timing is not observable through the adapter and was not tested interactively.
- The exact Unicode whitespace set is inferred from 10 tested characters plus the standard White_Space property;
  U+1680, U+2000..U+200A (except U+2003), U+2029, U+202F, U+205F were not individually probed.

## Leak-check blind spots
- The barrier reported `leak_check_blind_for: ["hybrid.origin.bin"]`: the binary yielded no function or identifier
  atoms, so the barrier cannot detect internal names leaking into the spec. Its pass is therefore weak evidence.
- The spec reproduces observable output strings (JSON keys, error messages including
  `expected a,b,limit,r15,r16,r17,r31,used`); these are required for byte-identical output, not internal names, but
  the barrier cannot tell the difference either way.
- Strings inside the binary were not dumped and not used; the other modes' usage text was observed only once and
  not copied into the spec.
