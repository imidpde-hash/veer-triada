# Audit filter: design

Source: `spec.json` only.

## Possible structures

| | Structure | For | Against |
|---|---|---|---|
| A | **One loop, one pure line function.** `audit_line(text)` returns the output line or raises an error carrying the message; `main` does bytes, line numbers and exit codes. | Smallest. Error precedence is simply the order of statements. Streams with constant memory (per line). | Validation and formatting share one module. |
| B | Pipeline of typed stages (reader, parser, validator, auditor, writer), each with its own data class. | Each stage can be tested or replaced alone. | About three times the code for eight integers; precedence is spread over several places. |
| C | Read all input, validate with one regular expression per line, then format. | Compact. | Not streaming, so it breaks the spec's streaming rule for live input; a regular expression cannot tell the error kinds apart without extra passes. |

**Recommended: A.** The spec describes a short sequence of checks, and A reads like it. B adds no behaviour; C breaks a rule.

## Contradictions in the spec

Exact compatibility with the original wins in every case.

| Contradiction | Decision | How |
|---|---|---|
| Whitespace: strict rules or friendly input | Strict | Strip only the whole line, with an explicit character list. Pieces are never stripped, so `1, 2,...` is `invalid decimal`. |
| Stop at the first bad line or audit the rest | Stop | The first error writes one line to stderr and returns 2. Nothing more is read. |
| Irregular array spacing or canonical JSON | Irregular | The line is built from a fixed template; the array is joined with `", "`. No JSON serializer. |

## Python differences that matter

- `str.strip()` without an argument also removes 0x1C..0x1F, which the spec says are not whitespace. The set is therefore written out.
- `str.isdigit()` accepts non-ASCII digits, so it is combined with `isascii()`.
- `int()` refuses very long digit strings (4300 digits by default). Leading zeros are removed first and anything longer than 10 digits is rejected before conversion.
- Text streams on Windows write CRLF and use the console encoding. Only the binary buffers are used.
- `str.splitlines()` breaks on CR and others. Reading lines from the binary stream splits on LF only.

## Flow

```mermaid
flowchart TD
    S([start, N = 0]) --> R{read up to LF}
    R -- end of input --> E0([exit 0])
    R -- line --> N[N = N + 1]
    N --> U{valid UTF-8?}
    U -- no --> EU[stderr: stream did not contain valid UTF-8]
    U -- yes --> T[strip listed whitespace, split on commas]
    T --> C{exactly 8 pieces?}
    C -- no --> E1[line N: expected a,b,limit,r15,r16,r17,r31,used]
    C -- yes --> D{all pieces ASCII digits and at most 4294967295?}
    D -- no --> E2[line N: invalid decimal]
    D -- yes --> B{L at most 4079, A+B at most L, U at most 4079?}
    B -- no --> E3[line N: unrepresentable score or bound]
    B -- yes --> M{each residue below its modulus?}
    M -- no --> E4[line N: invalid residue word]
    M -- yes --> O[compute, write JSON line, flush]
    O --> R
    EU --> X([exit 2])
    E1 --> X
    E2 --> X
    E3 --> X
    E4 --> X
```

## Data

```mermaid
erDiagram
    INPUT_LINE ||--o| AUDIT : "valid line gives"
    INPUT_LINE ||--o| FAILURE : "invalid line gives"
    INPUT_LINE {
        int A "first operand"
        int B "second operand"
        int L "bound, 0..4079"
        int R15 "0..14"
        int R16 "0..15"
        int R17 "0..16"
        int R31 "0..30"
        int U "claimed result, 0..4079"
    }
    AUDIT {
        int expected "A + B"
        int decoded "from R15, R16, R17; 0..4079"
        bool range_ok "decoded <= L"
        bool consistent "decoded mod 31 = R31"
        list mismatched_moduli "subset of 15, 16, 17, 31"
        bool matches_operands "list is empty"
        int used "U"
        bool used_ok "U = expected"
    }
    FAILURE {
        int line_number "absent for invalid UTF-8"
        string message "fixed text"
        int exit_code "always 2"
    }
```

## Decoding

`decoded = (2176*R15 + 3825*R16 + 2160*R17) mod 4080`. Each factor is 1 modulo its own modulus and 0 modulo the other two. The tests check all 4080 residue combinations against values derived the other way, from X to its residues.
