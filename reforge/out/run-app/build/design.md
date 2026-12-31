# rebuilt: design

Source: `spec.json` (36 units, 294 examples) plus `addition-1.json` (U33 refuses any negative plane).
The program is called one JSON line at a time through `reforge_host::serve(dispatch)`.

## Structures considered

| | Structure | For | Against |
|---|---|---|---|
| A | **One module per subject plus a shared arithmetic and argument layer** (recommended) | Matches the spec's own grouping (`functions`). Shared rules sit in one place: n-bit words, channels, the guarded route and modulo. Every unit stays a few lines. | Units in one module share helpers, so one wrong helper affects up to ten units. The tests cover this: each helper has its own cross-check. |
| B | One flat file, a `match` arm per unit | Easy to read from top to bottom, no indirection | About 900 lines. The word and channel rules would be repeated or tangled, and it is harder to keep clippy happy and to review. |
| C | A trait `Unit` with 36 structs and a registry table | Uniform, and units can be listed | A lot of ceremony for pure functions. Argument shapes differ per unit, so the trait buys nothing. |

**Recommended: A.** Modules:

- `main.rs`: `dispatch` routes the unit name to a module. Unknown units are refused.
- `args.rs`: reads typed arguments. A wrong count or type, or a real number that is not finite, is refused.
- `arith.rs`: `add`/`sub`/`mul` with the guarded route, `modulo` (Euclidean), `pow2`, `mulmod`, `pow2_mod`, `inverse`.
- `words.rs` (U01-U10): `Word {n, 2^n, 2^n-1, one_zero}` with `reduce`, `fix` (the U01 rule), `sum`, `opposite`.
- `remainders.rs` (U11, U12, U23).
- `channels.rs` (U13-U19): `Channels {m1..m4}`, `big_m`, and `rebuild`, which is Garner's CRT. Every intermediate stays below M < 2^126.
- `primes.rs` (U20-U22, U24-U26): a sieve to 10000 and a table of g for the odd primes up to 3000. Both are built once with `OnceLock`, do not depend on any input and are bounded in size. Trial factoring and an order search over the divisors of p - 1.
- `durations.rs` (U27-U30): f64 steps in the stated order, and a Neumaier sum for `total`.
- `planes.rs` (U31-U33): i128 bit operations. Endless two's complement is exact for inputs of up to 127 bits plus sign.
- `reference.rs` (U34-U36).

## Guarded arithmetic

`arith::{add, sub, mul}` first compute the exact result with `checked_*` in i128.
- If both operands and the result lie in 0..=u64::MAX, the returned value comes from `reforge_host::guard::{add,sub,mul}`. That function checks it in the four Triada channels. Because the correct result exists in 64 bits, the guard cannot refuse correct arithmetic.
- Otherwise (an operand that is negative or 64 bits or wider, or a result of that kind) the exact i128 result is used without the guard.
- A refusal happens only on a real 128-bit overflow. No supported input reaches one, so it acts as a safety net against panics.

**Where it is used.** These go through the route: word sums, end-around carry and opposites (U02-U04, U08, U09); 2^k ± 1 (U11, U12, U19, channel constants); M and the CRT products and sums (U13, U14, U18); channel-wise sums, differences and products after reducing each entry (U15-U17); w + 1 (U30); d·d (U35); the squares of trial divisors, the products in modular powers and the index steps (U21, U22, U24-U26).

**Where it is not used**, as the spec says ("no sum … needed"): pure bit work (U01 mask, U05 rotate, U06, U07, U31-U34), `%`/`rem_euclid` (not a sum, difference or product), f64 arithmetic (U27-U30), and the index loops of the sieves (usize, bounded by 10000).

## Contradictions (observed behaviour wins)

1. **U22 gives p - 1 for most composite numbers.** Kept. If `2^(p-1) mod p == 1`, the true order is found among the divisors of p - 1. Otherwise the answer is p - 1 (9 → 8, 25 → 24, while 341 → 10 and 2047 → 11).
2. **U25 may miss a smaller prime divisor; U26 is the careful form.** Kept. U25 takes the first *covered* prime that divides N. U26 only considers *certain* primes, those below the first uncovered odd prime up to L.
3. **U24-U26 refuse a negative N only when a prime is covered.** Implemented as exactly that condition (`n < 0 && !covered.is_empty()`). This is the same as "K ≥ 1 and L ≥ 3", because 3 (g = 1) is then always covered. With nothing covered, U24 gives `[]` and U25/U26 give `null` for a negative N.
4. **U32 refuses an empty list for width ≥ 1, but U33 accepts an empty list.** Both kept: U32 `[[],w≥1]` is refused, `[[],w≤0]` gives `[]`. U33 `[[],c]` gives c zeros (or `[]` for c ≤ 0).
5. **U14 ignores a wrong fourth channel; only U18 looks at it.** Kept. U14 uses entries 1-3 only. U18 compares `V mod m4` with `x4 mod m4`.
6. **U15-U17 accept lists of unequal length and shorten the result.** Kept: zip over the channels, x and y.

## Flow

```mermaid
flowchart TD
    L[stdin line] --> S[serve: parse JSON]
    S --> D{dispatch by unit}
    D --> W[words U01-U10]
    D --> R[remainders U11 U12 U23]
    D --> C[channels U13-U19]
    D --> P[primes U20-U22 U24-U26]
    D --> T[durations U27-U30]
    D --> B[planes U31-U33]
    D --> F[reference U34-U36]
    W & R & C & P & F --> A[arith route]
    A -->|operands and result in u64| G[guard add/sub/mul]
    A -->|otherwise| X[exact i128 checked]
    W & R & C & P & T & B & F --> O{Ok / Err Refused}
    O -->|Ok v| V["{value: v}"]
    O -->|Err| E["{error: true}"]
```

## Data

```mermaid
classDiagram
    class Value { Null; Bool; Int(i128); Float(f64); Text; List; Map }
    class Word { n: i128; size = 2^n; full = 2^n-1; one_zero: bool; reduce(); fix(); sum(); opposite() }
    class Channels { m: [m1=2^n-1, m2=2^n, m3=2^n+1, m4=2^k-1]; big_m(); used(extra); rebuild(x) }
    class PrimeTables { primes<=10000 : OnceLock; (p,g) for odd p<=3000 : OnceLock }
    class Budget { sync; execute; vote; verify; total : f64 (Map in this key order) }
    Value <.. Word : args
    Value <.. Channels : args
    Value <.. PrimeTables : args
    Value <.. Budget : answer
```

## Decisions on ambiguities

- **Inputs outside the supported range** (excluded by the spec) are refused before any shift or allocation could fail: word width > 126, k > 126, channel widths where M would overflow, U20 n > 10000, U21/U22 above 2^40, U24-U26 L > 3000, U36 limit > 3000, U32 width > 126, U33 count > 127.
- **U32/U33 with more than 127 items**: an answer entry would need bit 127 or above, which i128 cannot hold as a non-negative number. Such a call is refused only when a set bit would land there, otherwise it is answered.
- **U30 `total`**: a zero total is returned as +0.0. Integer to real conversion uses Rust `as f64` (nearest, ties to even).
- **U07** follows the "fact a" rule on the raw input, using an arithmetic shift (endless two's complement).
- **Real inputs** must be `Float` (the spec says reals are always given as reals). A whole number in that place is refused.
