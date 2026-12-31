# Open questions and answers (2026-12-23)

Rule: test it offline, install nothing, and where the original is silently wrong, refuse.

1. **Can the Rust base carry whole numbers up to 2^126 with sign?** Yes. Tested at 2^126, -2^126 and both
   ends of 128 bits; a larger number is an error, never a changed value. Now a permanent test
   (`rebuild/host/tests/big_numbers.rs`).
2. **What about negative bit planes in U33?** The original mostly refuses, but for some it answers
   without any warning and the answer has no meaning: planes [-4] with count 2 give [0, 0] and
   [1, -1] with count 2 give [3, 0]. Decision: the rebuild refuses every negative plane. This is a wanted
   difference; the approved spec excludes this range. Passed on as `build/addition-1.json`.
3. **Should the six skipped functions be covered?** Checked with an empty stand-in for the missing
   package `amaranth`; nothing was downloaded.
   - Five return circuit text, not a calculated answer (four seen running; `select_spec` refused my probe,
     so for it this rests on reading the source). Out of scope for "logic and calculations".
   - The sixth gives the number of bits needed for m - 1; confirmed for every m from 1 to 200,000. For m
     of 0 or below its answers (1, 2, 3 ...) mean nothing, so a rebuild should refuse them. Not added
     to this run: a new unit needs its own approval.
4. **Does the U30 total depend on the Python version?** The container is fixed to 3.12.16, where sums of
   real numbers are compensated; the spec describes exactly that. Older versions add plainly and may
   differ in the last digit. Not tested here, because no older version is installed.
