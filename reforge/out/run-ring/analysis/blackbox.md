# ring.py as a black box

Written **before** reading the body of `ring.py`. Sources: the module docstring
(the only part of ring.py read so far) and the call sites in the other files of
`examples/triada_app/triada/` (isa.py, programs.py, sieve.py, verify.py).

## Purpose (from the module docstring, translated)

Ring arithmetic in ones'-complement with end-around carry, i.e. modulo 2^n - 1.
A carry out of the top bit is fed back into the lowest bit. The code has two
zeros: +0 (all bits clear) and -0 (all bits set). The mode
`canonical_zero=True` suppresses -0 "in hardware"; `canonical_zero=False`
keeps -0 as a trap on which the Kilburn program hangs.

## Constructor / configuration

| Input | Seen at | Meaning (inferred) |
|---|---|---|
| word width `n` (positional) | `Ring(8)`, `Ring(16)`, `Ring(32)` (verify.py:85,110,125; isa.py:81; programs.py:107,114) | number of bits in a word |
| `canonical_zero` (keyword, bool) | `Ring(32, canonical_zero=False)` (verify.py:300) | whether -0 is replaced by +0; default appears to be True (docstring) |

Attributes read by callers:

* `mask` (verify.py:86,111,126) – used as the modulus 2^n - 1 and as the
  all-ones word (-0). Values `0..mask` are the full word range.
* `sign_bit` (isa.py:89, programs.py:108, verify.py:98,127) – tested with
  `acc & sign`, so it is the top-bit value 2^(n-1); `sign_bit - 1` is the
  largest positive signed value.

## Operations (black-box signatures)

| Operation | Inputs | Output | Expected behaviour (from callers / verify.py) |
|---|---|---|---|
| `add(a, b)` | two words | word | residue equals (a + b) mod (2^n - 1); in canonical mode the result is never the all-ones word (verify.py:90-92) |
| `sub(a, b)` | two words | word | residue equals (a - b) mod (2^n - 1); never all-ones in canonical mode (verify.py:90-92) |
| `neg(a)` | word | word | residue equals (-a) mod (2^n - 1) (verify.py:94,115,135) — presumably bitwise inversion |
| `rot(a, k)` | word, int shift `k` | word | residue equals a·2^k mod (2^n - 1); `k` may be negative (verify.py:131 uses k in -32..32) — so it is a cyclic rotation in both directions, and k = ±n is accepted |
| `ctz(a)` | word | int | count of trailing zero bits, compared against a reference `_ctz_reference(a, n)` (verify.py:116); value for a = 0 unknown from outside |
| `residue(w)` | word | int in 0..2^n-2 | maps a word to its canonical residue (both zeros → 0 presumably) (verify.py:92) |
| `encode(x)` | signed int | word | signed integer → ones'-complement word; used for x in -(2^(n-1)-1)..(2^(n-1)-1) (verify.py:99-101, programs.py:110,118) |
| `decode(w)` | word | signed int | inverse of encode; `decode(encode(x)) == x` on that range (verify.py:101) |

Module-level functions (no ring object):

| Function | Inputs | Output | Expected behaviour |
|---|---|---|---|
| `fold(x, k)` | non-negative int `x`, width `k` | int | equals x mod (2^k - 1) for k = 1..31 (verify.py:153,164) — "cyclic fold" |
| `nfold(x, k)` | non-negative int `x`, width `k` | int | equals x mod (2^k + 1) (verify.py:154,165) — "negacyclic fold" |

Callers also pass the machine accumulator (a word of the ring) to fold/nfold
with a small immediate `k` (isa.py:124-127) and large N to them in sieve.py:81.

## Modes

* `canonical_zero=True` (default): -0 never appears as a result of arithmetic.
* `canonical_zero=False`: -0 (all ones) can appear; a loop testing `acc == 0`
  will not see it as zero (isa.py:110 tests `acc == 0` only).

## Open questions to answer from the source

1. What happens with inputs wider than n bits, or negative inputs, to add/sub/neg/rot?
2. Which op is affected by `canonical_zero` (add, sub, neg, rot, encode?) and does neg(0) give -0?
3. Rotation by k >= n, k < 0, k much larger than n.
4. Allowed n (n < 2? n = 1?).
5. encode/decode outside the range; decode(-0).
6. ctz(0), ctz of -0.
7. fold/nfold with k <= 0, negative x, x = 0, and whether the result is fully reduced (e.g. fold(2^k-1, k) = 0 or 2^k-1?). verify.py says it equals the Python `%`, so fully reduced on the tested range.
8. Exact exception types and messages.
