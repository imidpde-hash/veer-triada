# ring_new — design

Source: `spec.json` in this folder, and nothing else.

`ring_new.py` reads one JSON request from stdin and writes one JSON reply to
stdout, always with exit code 0 and nothing on stderr. It covers ones'-complement
(end-around-carry) word arithmetic on n-bit words (2 <= n <= 64), and reduction
of a non-negative integer modulo 2^k - 1 (`fold`) or 2^k + 1 (`nfold`).

## 1. Structures considered

### A. One function with an `if/elif` chain on `op`

Read the JSON, then one branch per op. Each branch checks its own arity and
argument types, then computes.

- Good: the least code, and each op reads top to bottom in one place.
- Bad: validation is spread over 14 branches, so the same checks are repeated
  (integer, not bool, below 2^1024, arity), and a forgotten check in one branch
  is easy to miss. Checking and computing are mixed, so a half-checked value can
  reach the arithmetic.

### B. Table-driven: parse into a checked request, then compute (chosen)

A single table `OPS` maps each op name to an `Op` record:

- `roles`: one letter per argument. `w` means a word, read as a' (low n bits).
  `i` means a plain integer, used as given. The arity is `len(roles)`.
- `run`: the computation, written for checked inputs only.
- `accepts`: an optional domain check. Only `encode` (v fits in n bits) and
  `fold`/`nfold` (x >= 0, 1 <= k <= 1024) use it.

`parse(bytes) -> Request | None` does all of the validation in one pass: JSON
syntax, object shape, the four keys, op name, n, canonical_zero, args type,
arity, each argument's type and magnitude, the a' reduction for word arguments,
and the op's domain check. It returns either `None` or a frozen `Request(op,
ring, args)`. Every `Request` that exists is therefore valid, and each `run`
function is total over the values it can receive.

- Good: each rule lives in exactly one place. The arithmetic never sees a bool,
  a float, an oversized number or a wrong arity. Adding an op is one table row.
- Bad: one level of indirection (the table) between the op name and its code,
  and the reader has to learn the `w`/`i` role letters.

### C. Object model: a `Word` value class with operator overloading

`Word(value, ring)` keeps the invariant 0 <= value <= M from construction on,
with `__add__`, `__sub__`, `__neg__`, a `rotate` method, and so on. A `Mode`
object carries canonical_zero. The request handler maps op names to methods.

- Good: the word invariant is enforced by a type, and the arithmetic reads like
  maths (`a + b`).
- Bad: much more code (a class, dunder methods and a mode context) for a
  program that does one operation per run. `fold`, `nfold`, `encode`, `mask` and
  `sign_bit` are not word-to-word operations and fit the class badly. The
  request still has to be validated separately, so C needs B's parser anyway.

### Choice

**B.** It keeps validation and computation apart (parse, then compute). It
makes the checked form the only way into the arithmetic. And it is barely
longer than A. From C it keeps just the small `Ring` value (n, canonical_zero,
M, S, the a' reduction and the minus-zero rule), so those formulas are written
once.

## 2. Contradictions and how each is resolved

| # | Contradiction | Separation used | How |
|---|---|---|---|
| 1 | Suppressing minus zero makes zero tests reliable, but loses faithfulness to the historical machine and costs an extra comparison. | **Condition** (and space) | Both behaviours exist, and the request's `canonical_zero` flag picks one per run. The minus-zero rule is one method, `Ring.out(w)` (M becomes 0 if canonical, otherwise unchanged). It is called only by the five ops that return a word (`norm`, `add`, `sub`, `neg`, `rot`). The other ops never pay for it. Each of those five first computes the faithful, minus-zero-keeping value, and `out` is applied last. |
| 2 | Reading every integer as its low n bits makes the word ops total, but hides caller mistakes (−1 is read as minus zero, not as ones'-complement −1). | **Space** (by argument role) | Each argument's reading is fixed by its role in the op table, at the boundary. `w` arguments are reduced to a' in `parse` (total, hardware-like). `i` arguments are used as signed integers. `encode` is the one checked way in for a signed value: it rejects out-of-range values instead of wrapping them. So the totality and the strictness live in different places. |
| 3 | Hard limits (n <= 64, \|arg\| < 2^1024, k <= 1024) guarantee bounded time, but reject requests whose answers are well defined. | **Scale** (system boundary vs. core) | The limits are constants checked only in `parse` (the harness boundary). The arithmetic core (`Ring` and the op functions) is written for any width and any integer size and has no limits of its own. Lifting a limit means changing one constant. The core would not change. |
| 4 | Strict type checking (no bools, no integral floats) makes replies predictable, but refuses inputs such as `2.0` or `true` that a library would accept as numbers. | **Time** (validate fully, then compute) and **space** | Strictness applies only at the JSON boundary, before any computing starts. `type(v) is int` rejects both floats and bools, and `isinstance(v, bool)` is required for canonical_zero. After parsing, the core works on plain Python ints and needs no type checks. |

## 3. Flow: request → validation → operation → reply

```mermaid
flowchart TD
    A[stdin bytes] --> B{UTF-8 and valid JSON?}
    B -- no --> F[reply ok:false]
    B -- yes --> C{JSON object with op, n, canonical_zero, args?}
    C -- no --> F
    C -- yes --> D{op is one of the 14 exact names?}
    D -- no --> F
    D -- yes --> E{n is int, not bool, 2..64?<br/>canonical_zero is a JSON boolean?}
    E -- no --> F
    E -- yes --> G{args is an array of length len of roles?}
    G -- no --> F
    G -- yes --> H{every arg is int, not bool,<br/>abs below 2^1024?}
    H -- no --> F
    H -- yes --> I[reduce each w-role arg to a' = a mod 2^n]
    I --> J{op domain ok?<br/>encode: abs v below S<br/>fold/nfold: x >= 0, 1 <= k <= 1024}
    J -- no --> F
    J -- yes --> K[checked Request]
    K --> L[run op on Ring n, canonical_zero]
    L --> M{op returns a word?<br/>norm add sub neg rot}
    M -- yes --> N[Ring.out: M to 0 if canonical_zero]
    M -- no --> O[result as is]
    N --> P[reply ok:true, result:R]
    O --> P
    F --> Q[one JSON object + newline on stdout, exit 0]
    P --> Q
```

## 4. Formulas used (all from the spec's behaviour section)

M = 2^n − 1, S = 2^(n−1), a' = a mod 2^n (non-negative remainder, i.e. `a & M`),
out(w) = 0 if canonical_zero and w = M, else w.

| op | result |
|---|---|
| norm | out(a') |
| add | s = a' + b'; out(s − M if s > M else s) |
| sub | 0 if a' = 0 and b' = M; else out(((a' − b' − 1) mod M) + 1), the value in 1..M congruent to a' − b' |
| neg | out(M − a') |
| rot | r = k mod n; out(((a' << r) \| (a' >> (n − r))) & M) |
| ctz | n if a' = 0, else index of the lowest set bit |
| is_negative | a' >= S |
| encode | needs \|v\| <= S − 1; v if v >= 0 else M + v |
| decode | a' − M if a' >= S else a' |
| residue | a' mod M |
| mask / sign_bit | M / S |
| fold / nfold | needs x >= 0 and 1 <= k <= 1024; x mod (2^k − 1) / x mod (2^k + 1) |

Check of the `out` step for add and sub with canonical_zero true: the
minus-zero-keeping value is congruent to the true result mod M and lies in 0..M,
so mapping M to 0 gives exactly (a' ± b') mod M, as the spec requires.

## 5. Decisions where the spec is silent

Each choice below is the most direct reading. None of them changes a spec example.

1. **Reply line ending:** the reply is written as bytes ending in `\n` (not
   `\r\n` on Windows). The spec says only "followed by a newline".
2. **Input encoding:** stdin is decoded as strict UTF-8. Invalid UTF-8, a UTF-8
   BOM or UTF-16 input count as malformed and give `{"ok": false}`.
3. **Duplicate keys** in the request object: Python's `json` keeps the last one.
   The spec does not say.
4. **Integral numbers written with an exponent** (`1e2`, `1E0`): treated as
   floats and rejected, the same as the spec's explicit `2.0`.
5. **Several JSON values or trailing garbage** on stdin: malformed, so
   `{"ok": false}` (the spec says "one JSON value"). Surrounding whitespace is
   allowed, as JSON allows it.
6. **`-0`** as an argument is the JSON integer 0 and is accepted.
7. **`rot`'s k** is subject to the general \|argument\| < 2^1024 limit, which
   the spec applies to "any argument".
8. **Reply formatting:** `json.dumps` defaults (`", "` and `": "`), key order
   `ok` then `result`. This matches the spec's literal `{"ok": false}`.
9. **Safety net:** `main` turns any unexpected exception into `{"ok": false}`,
   because the spec forbids tracebacks and non-zero exits. In normal operation it
   is never reached: `parse` catches the known failures (bad UTF-8, bad JSON,
   numbers over Python's 4300-digit limit, excessive nesting), and the
   arithmetic is total over checked input.
