# ring.py — behaviour notes (white-box)

File: `examples/triada_app/triada/ring.py` (99 lines). All line numbers refer to
that file. Every claim below was also checked by running the original (see
`results.jsonl`, produced by `run_cases.py` through `original_cli.py`).

Notation: `M = 2^n - 1` (the all-ones word), `S = 2^(n-1)` (the sign bit),
`a' = a mod 2^n` (Python floor-mod; for a negative int this is its two's-complement
low n bits, e.g. n=8: -1 -> 255, -2 -> 254).

## Module surface

* Exports exactly `Ring`, `fold`, `nfold` (ring.py:10).
* No imports at all; standard library only (ring.py:1-10).
* No type checking anywhere: arguments are used directly with `&`, `<<`, `%`,
  comparisons. Non-int input fails with whatever TypeError Python raises, or in
  a few cases slips through (see "What raises").

## Ring construction and attributes

* Signature `Ring(n=32, canonical_zero=True)` (ring.py:16). Defaults: 32-bit
  word, canonical zero on.
* `n < 2` raises `ValueError` (ring.py:17-18). n = 1, 0, negative are rejected;
  there is no upper limit in the original (huge n only costs memory).
* `n` attribute = n (ring.py:19); `mask` = 2^n - 1 (ring.py:20); `sign_bit` =
  2^(n-1) (ring.py:21); `canonical_zero` stored as given, used only by truth
  value (ring.py:22, 26).
* Class docstring: n-bit word in ones' complement, sign in the top bit
  (ring.py:14).

## The two zeros and `canonical_zero`

* +0 is the word 0, -0 is the word M (module docstring ring.py:5).
* The only place the mode acts is the reduction step `norm` (ring.py:24-28):
  take `x' = x & M` (ring.py:25); if canonical mode is on and `x' == M`, give 0
  (ring.py:26-27); otherwise give `x'` (ring.py:28).
* `norm` is applied to the results of `add` (ring.py:34), `neg` (ring.py:38),
  `rot` (ring.py:47) and, through add/neg, `sub` (ring.py:41). Therefore:
  * canonical mode on: these five operations never give M; results lie in 0..M-1.
  * canonical mode off: results lie in 0..M and -0 (= M) can appear.
* The mode does **not** affect `ctz`, `is_negative`, `encode`, `decode`,
  `residue` (ring.py:49-71 never call `norm`, except `encode` via `neg`, which
  never reaches M — see below), nor `fold`/`nfold` (module functions, no ring).
  So -0 passed directly to those is seen as-is: `ctz(M) = 0` but `ctz(0) = n`;
  `is_negative(M) = True`; `decode(M) = 0`; `residue(M) = 0`.

## norm(x) (ring.py:24-28)

* Result `x'` (low n bits, two's complement for negatives), except M -> 0 in
  canonical mode. Examples n=8: norm(255)=0 (canon) / 255 (raw); norm(-1)=0 / 255;
  norm(256)=0; norm(511)=0 / 255.

## add(a, b) (ring.py:30-34)

* Both inputs are first cut to n bits: `s = a' + b'` (ring.py:31). So values
  wider than n bits lose their high bits; negative ints are taken as their
  two's-complement bit pattern (add(-1, 0) treats -1 as M, i.e. -0, **not** as
  the ones'-complement -1 = M-1).
* End-around carry: if `s > M`, `s = (s & M) + 1` (ring.py:32-33), which equals
  `s - M` because `s <= 2M`.
* Then `norm` (ring.py:34).
* Closed form, canonical mode: result = (a' + b') mod (2^n - 1), in 0..M-1.
* Closed form, raw mode (canonical off): result is 0 only if a' = b' = 0;
  otherwise it is the unique value in 1..M congruent to a' + b' modulo M. In
  particular x + (M - x) = M (-0), M + M = M, M + 0 = M, 0 + 0 = 0, 1 + M = 1.
* Signed meaning: for encoded x, y with |x + y| <= S - 1, decode(add(encode x,
  encode y)) = x + y (tested in verify.py:102-105, 140-143). Overflow is not
  detected; it simply wraps modulo M.

## neg(a) (ring.py:36-38)

* Bitwise inversion within n bits, no "+1" (docstring ring.py:37):
  `~a & M` = M - a' (ring.py:38), then `norm`.
* canonical: neg(0) = 0, neg(M) = 0; raw: neg(0) = M, neg(M) = 0.
* neg(-1) = 0 (because -1 -> a' = M); neg(256) with n=8 -> a' = 0 -> M (raw) / 0
  (canon); neg(300), n=8 -> a' = 44 -> 211.

## sub(a, b) (ring.py:40-41)

* Defined as add(a, neg(b)) (ring.py:41). Consequences:
  * canonical: (a' - b') mod M, in 0..M-1.
  * raw: neg(b) = M - b' (may be M when b' = 0), then raw add. Result is 0 only
    when a' = 0 and b' = M (sub(+0, -0) = +0); otherwise the value in 1..M
    congruent to a' - b' mod M. So sub(x, x) = M, sub(0, 0) = M, sub(5, 0) = 5.

## rot(a, k) (ring.py:43-47)

* Docstring: rotate by k = multiply by 2^k modulo 2^n - 1 (ring.py:44).
* `k %= n` (ring.py:45): Python floor-mod, so negative k is a right rotation,
  k >= n wraps, any size of k is fine (k = 10^18 with n = 8 -> k = 0).
* a is cut to n bits (ring.py:46), then cyclic left rotation by k within n
  bits (ring.py:47); k = 0 gives a' unchanged (a' >> n is 0). Then `norm`.
* Numerically: for a' not in {0, M}, result = a' * 2^(k mod n) mod M. 0 stays
  0; M stays M in raw mode and becomes 0 in canonical mode.

## ctz(a) (ring.py:49-54)

* Docstring: number of trailing zeros; for zero, n (ring.py:50).
* a cut to n bits (ring.py:51); a' = 0 -> n (ring.py:52-53); otherwise index
  of the lowest set bit (ring.py:54). ctz(M) = 0. Values wider than n bits whose
  low n bits are zero (e.g. 2^n) give n. Negative ints use their two's-complement
  bits (n=8: ctz(-8) = 3). Independent of canonical mode.

## is_negative(a) (ring.py:56-57)

* True iff bit n-1 of a is set (`a & S`, ring.py:57). Works on the raw int,
  so negative ints test their two's-complement bit n-1 (is_negative(-1) = True)
  and bits above n-1 are ignored (is_negative(2^n) = False). -0 (M) is
  "negative" (True). Gives a Python bool. Independent of canonical mode.

## encode(v) (ring.py:59-63)

* Accepted range: -(S-1) <= v <= S-1 (ring.py:60-61); otherwise
  `OverflowError` (ring.py:62). So for n=8: -127..127; 128 and -128 raise.
* v >= 0 -> v itself (ring.py:63).
* v < 0 -> neg(-v) = M - |v| (ring.py:63). Since |v| >= 1 this is <= M-1, so the
  result never is -0 and canonical mode never changes it. encode(-(S-1)) = S.
* encode(0) = 0, never M.

## decode(a) (ring.py:65-67)

* a cut to n bits (ring.py:66); if bit n-1 set -> -(M - a') i.e. a' - M; else
  a' (ring.py:67). Range of results -(S-1)..S-1.
* decode(M) = 0 (minus zero reads as 0); decode(S) = -(S-1); decode(-2) with
  n=8 -> a' = 254 -> -1. Independent of canonical mode. Never raises for ints.

## residue(a) (ring.py:69-71)

* (a & M) % M (ring.py:71) = a' mod (2^n - 1), in 0..M-1; both zeros -> 0.
  Wider/negative ints are cut to n bits first (n=8: residue(300) = 44,
  residue(-1) = 0).

## fold(x, k) (ring.py:74-85)

* Docstring: x mod (2^k - 1) by summing k-bit chunks with end-around carry
  (ring.py:75).
* `k < 1` or `x < 0` raise `ValueError` (ring.py:76-77). No upper bound on k or x.
* Sum of k-bit chunks (ring.py:80-82), then repeated folding while s > m
  (ring.py:83-84), finally m -> 0 (ring.py:85).
* Result always equals x mod (2^k - 1), in 0..2^k-2. For k = 1 the modulus is 1
  and the result is always 0. fold(0, k) = 0. fold(2^k - 1, k) = 0,
  fold(2^k, k) = 1.
* Terminates for every valid input: x shrinks by right shifts (ring.py:82) and
  s strictly decreases while s > m (ring.py:84). Cost grows with
  bit_length(x)/k loop turns.

## nfold(x, k) (ring.py:88-99)

* Docstring: x mod (2^k + 1) by alternating sum of k-bit chunks (ring.py:89).
* Same validation as fold: `k < 1` or `x < 0` -> `ValueError` (ring.py:90-91).
* Alternating sum (ring.py:95-98), then Python floor-mod by m + 2 = 2^k + 1
  (ring.py:99). Result always equals x mod (2^k + 1), in 0..2^k (note: 2^k
  itself is a possible result, e.g. nfold(2^k, k) = 2^k; nfold(3, 1) = 0,
  nfold(2, 1) = 2).

## What raises (complete list for int inputs)

| Call | Condition | Exception | Line |
|---|---|---|---|
| Ring(n, ...) | n < 2 | ValueError | 17-18 |
| encode(v) | v < -(S-1) or v > S-1 | OverflowError | 61-62 |
| fold(x, k) | k < 1 or x < 0 | ValueError | 76-77 |
| nfold(x, k) | k < 1 or x < 0 | ValueError | 90-91 |

All other methods accept any Python int (negative, wider than n bits) without
raising. Non-int input: TypeError in most places (e.g. Ring(8.0) fails at
ring.py:20); a few slip through in the original (encode(3.5) gives 3.5 because
the range check and `v >= 0` both accept a float, ring.py:61-63; bools behave as
0/1 since bool is an int subtype). The harness rejects all of those up front.

## Rotation summary (n = 8, a = 1)

k: -9 -> 128, -8 -> 1, -1 -> 128, 0 -> 1, 1 -> 2, 7 -> 128, 8 -> 1, 9 -> 2,
10^18 -> 1.

## n = 2 (smallest allowed)

M = 3, S = 2. encode accepts only -1, 0, 1 (encode(-1) = 2). Canonical add(1, 1)
= 2, add(2, 2) = 1 (4 mod 3), add(1, 2) = 0; raw add(1, 2) = 3 (-0).

## Harness decisions (not original behaviour, documented in the spec)

* n restricted to 2..64; every request must carry a valid n and a boolean
  canonical_zero even for fold/nfold (where they have no effect) and for ops
  that the mode does not affect.
* Every integer argument must satisfy |v| < 2^1024 (keeps the run bounded and
  independent of JSON-parser digit limits).
* fold/nfold width k is limited to 1..1024 (k = 0 or negative is rejected by the
  original itself; k > 1024 is a harness limit to avoid huge allocations).
* bool is never accepted where an int is expected; floats, strings, null are
  rejected; canonical_zero must be a real JSON boolean.
* Any failure, including the original's own exceptions, gives exactly
  {"ok": false}; the exit code is always 0.
