"""Team A only: writes spec.json. Examples are copied from observed.json, supported ranges from units.json."""
import json
import random
from pathlib import Path

HERE = Path(__file__).parent
UNITS = json.loads((HERE / "units.json").read_text("utf-8"))
SEEN = json.loads((HERE / "observed.json").read_text("utf-8"))
G = "Yes: "
NOG = "No whole-number sum, difference or product of the inputs is needed."
INT, BOOL, INTS, REAL = "whole number", "true or false", "list of whole numbers", "real number (64-bit binary floating point)"
W = ("n", "word width in bits; must be 2 or more", INT)
Z = ("one_zero", "true: the all-ones result is replaced by 0; false: it is kept", BOOL)
A, B = ("a", "a word; only its lowest n bits count", INT), ("b", "a second word; only its lowest n bits count", INT)
CH = ("n", "channel width; must be 2 or more", INT)
EX = ("extra", "true: four channels, false: three channels", BOOL)
XR, YR = ("x", "remainders, one per channel, any length, any whole numbers", INTS), ("y", "same as x", INTS)
SV = [("K", "largest order the test covers", INT), ("L", "largest prime candidate, inclusive", INT), ("N", "the number to test", INT)]
CK = [("label", "a text without any influence", "text"), ("s", "duration of one bit", REAL), ("p", "bits per beat", INT),
      ("q", "beats per step", INT)]
SMALL = "n is less than 2"
NEG = "k is less than 1, or x is negative"
SVN = "N is negative, K is 1 or more and L is 3 or more (all three together)"
PLANE = "a bit plane; bit v belongs to position v"

# unit: (title, inputs, outputs, refuses_when, guarded arithmetic, behaviour)
D = {
"U01": ("Bring a number into an n-bit word", [W, Z, ("x", "any whole number", INT)], "whole number from 0 to 2^n - 1", [SMALL], NOG,
  "The answer is x modulo 2^n (always 0 or more, also for negative x). Only if one_zero is true and that value equals 2^n - 1, the answer is 0 instead."),
"U02": ("Sum of two words with end-around carry", [W, Z, A, B], "whole number from 0 to 2^n - 1", [SMALL], G + "one sum, and one more sum of 1 (or a difference) when the carry is brought back.",
  "Let A = a modulo 2^n, B = b modulo 2^n, S = A + B. If S is greater than 2^n - 1, replace S by S - 2^n + 1; the result is then at most 2^n - 1. Then apply the U01 rule: with one_zero true, 2^n - 1 becomes 0."
  " Note that a sum that is exactly 2^n - 1 has no carry and is 2^n - 1 (or 0 with one_zero). With one_zero false, A = 2^n - 1 and B = 0 gives 2^n - 1, while A = 2^n - 1 and B = 1 gives 1."),
"U03": ("Opposite of a word", [W, Z, A], "whole number from 0 to 2^n - 1", [SMALL], G + "one difference (it can also be done by flipping bits).",
  "The answer is (2^n - 1) - (a modulo 2^n), that is, all n bits flipped; then the U01 rule: with one_zero true, 2^n - 1 becomes 0. So the opposite of 0 is 0 with one_zero true and 2^n - 1 with one_zero false."),
"U04": ("Difference of two words with end-around carry", [W, Z, A, B], "whole number from 0 to 2^n - 1", [SMALL], G + "as in U02 and U03.",
  "First find the opposite of b exactly as U03 does with the same n and one_zero; then combine a with it exactly as U02 does with the same n and one_zero. With one_zero false, equal words give 2^n - 1, not 0; with one_zero true they give 0."),
"U05": ("Rotate a word towards the higher places", [W, Z, A, ("k", "number of places; any whole number, negative rotates the other way", INT)], "whole number from 0 to 2^n - 1", [SMALL], NOG,
  "Let t = k modulo n, taken from 0 to n - 1 also for negative k, and A = a modulo 2^n. The bit at place i of A moves to place (i + t) modulo n. Then the U01 rule: with one_zero true, 2^n - 1 becomes 0."),
"U06": ("Count of zero bits at the low end", [W, Z, A], "whole number from 0 to n", [SMALL], NOG,
  "Let A = a modulo 2^n. If A is 0 the answer is n; otherwise it is the largest t such that 2^t divides A. one_zero has no influence."),
"U07": ("Is the top bit of the word set", [W, Z, A], "true or false", [SMALL], NOG,
  "Three facts were noted for each input. Fact a: the bit at place n - 1 of the input is set, that is, (a divided by 2^(n-1), rounded down) is odd; negative numbers count as endless two's complement. Fact b: a lies outside 0 to 2^n - 1. Fact c: one_zero is true. "
  "Rule, confirmed on all 8 combinations of these facts: the answer is true exactly when fact a holds; facts b and c have no influence. The all-ones word counts as having its top bit set, whatever one_zero is."),
"U08": ("Write a signed number as a word", [W, Z, ("v", "a signed whole number", INT)], "whole number from 0 to 2^n - 1", [SMALL, "v is greater than 2^(n-1) - 1", "v is less than -(2^(n-1) - 1)"], G + "one difference for negative v.",
  "With H = 2^(n-1) - 1, v must lie from -H to H, both included. For v of 0 or more the answer is v. For negative v it is (2^n - 1) - |v|. one_zero has no influence, since neither branch can give 2^n - 1."),
"U09": ("Read a word as a signed number", [W, Z, A], "whole number from -(2^(n-1) - 1) to 2^(n-1) - 1", [SMALL], G + "one difference when the top bit is set.",
  "Let A = a modulo 2^n. If A is less than 2^(n-1) the answer is A. Otherwise it is minus ((2^n - 1) - A). The all-ones word gives 0. one_zero has no influence."),
"U10": ("Remainder of a word by 2^n - 1", [W, Z, A], "whole number from 0 to 2^n - 2", [SMALL], NOG,
  "Let A = a modulo 2^n. The answer is A modulo (2^n - 1): A itself, except that A = 2^n - 1 gives 0. Reduce modulo 2^n first; for inputs outside 0 to 2^n - 1 this differs from reducing a directly. one_zero has no influence."),
"U11": ("Remainder by 2^k - 1", [("x", "number to reduce; must be 0 or more", INT), ("k", "size; must be 1 or more", INT)], "whole number from 0 to 2^k - 2, always 0 for k = 1", [NEG], G + "sums, if the remainder is built by adding pieces of k bits.",
  "The answer is x modulo (2^k - 1), from 0 up. For k = 1 the divisor is 1 and the answer is always 0. If both inputs are invalid it is still one refusal."),
"U12": ("Remainder by 2^k + 1", [("x", "number to reduce; must be 0 or more", INT), ("k", "size; must be 1 or more", INT)], "whole number from 0 to 2^k", [NEG], G + "sums and differences, if the remainder is built from pieces of k bits with changing sign (partial results can be negative).",
  "The answer is x modulo (2^k + 1), from 0 up. For k = 1 the divisor is 3."),
"U13": ("Split a number into channel remainders", [CH, EX, ("x", "the number; from 0 to M - 1", INT)], "list of 3 or 4 whole numbers", [SMALL, "x is negative", "x is M or more"], G + "the products that form M, where they fit.",
  "The answer is the list of x modulo m1, m2, m3 and, if extra is true, m4, in this order (see channels in the common part). The legal range is 0 to M - 1 with M = m1 * m2 * m3 also when extra is true."),
"U14": ("Rebuild a number from channel remainders", [CH, EX, XR], "whole number from 0 to M - 1", [SMALL], G + "products and sums of the reconstruction, where they fit.",
  "Take only the first three entries of x. A missing entry counts as 0, further entries are ignored, and each entry may be any whole number: only its remainder modulo its channel matters. The answer is the one number V from 0 to M - 1 with V congruent to entry i modulo mi for i = 1, 2, 3. extra has no influence; a fourth entry is never checked. The empty list gives 0."),
"U15": ("Channel-wise sum", [CH, EX, XR, YR], "list of whole numbers", [SMALL], G + "one sum per channel.",
  "The result has as many entries as the shortest of: x, y, the channel list (3 channels, or 4 if extra is true). Entry i is (xi + yi) modulo mi, from 0 to mi - 1 also for negative inputs. Entries beyond the shortest are ignored; an empty input gives an empty list."),
"U16": ("Channel-wise difference", [CH, EX, XR, YR], "list of whole numbers", [SMALL], G + "one difference per channel.",
  "Length rule as in U15. Entry i is (xi - yi) modulo mi, from 0 to mi - 1 also when the difference is negative."),
"U17": ("Channel-wise product", [CH, EX, XR, YR], "list of whole numbers", [SMALL], G + "one product per channel. Two raw entries can have a product beyond 127 bits, so reduce each entry modulo mi first; this does not change the answer.",
  "Length rule as in U15. Entry i is (xi * yi) modulo mi, from 0 to mi - 1 also for negative inputs."),
"U18": ("Do the four channels describe one legal number", [CH, EX, XR], "true or false", [SMALL, "extra is false (whatever x is)"], G + "products and sums of the reconstruction, where they fit.",
  "Use the first four entries of x; missing entries count as 0, further ones are ignored, and only remainders matter. Let V be the number U14 rebuilds from the first three entries, P = V modulo m4, Q = (fourth entry) modulo m4, and h = k / 2 rounded down, where m4 = 2^k - 1. "
  "Four facts were noted. Fact a: the lowest h bits of P and Q agree. Fact b: the remaining higher bits of P and Q agree. Fact c: every given entry among the first four already lies from 0 to mi - 1. Fact d: x has exactly four entries. "
  "Rule, confirmed on all 16 combinations: the answer is true exactly when a and b both hold, that is, when P = Q; facts c and d have no influence. "
  "This is the same as saying that the one number from 0 to m1*m2*m3*m4 - 1 with these four remainders is less than M = m1*m2*m3. So the remainders of a number of M or more (below the product of all four) give false. The form P = Q needs no number beyond M."),
"U19": ("Size of the fourth channel", [CH, EX], "whole number", [SMALL], G + "2^k - 1 is one difference.",
  "The answer is m4 = 2^k - 1 with k = n + 1 for even n and k = n + 2 for odd n. extra has no influence: the answer is the same when it is false. (This k is the smallest above n for which 2^k - 1 has no common factor with the three other channels.)"),
"U20": ("All primes up to a bound", [("n", "the bound, inclusive", INT)], "list of whole numbers, ascending", [], G + "index sums and squares.",
  "The answer is the list of all primes from 2 to n, n included, ascending. For n below 2, also negative, it is the empty list."),
"U21": ("Different prime factors", [("n", "any whole number", INT)], "list of whole numbers, ascending, without repeats", [], G + "squares of trial divisors.",
  "The answer is the list of the primes that divide n, each once, ascending. For n of 1 or less, also 0 and negative numbers, it is the empty list."),
"U22": ("Order of two", [("p", "an odd number of 3 or more, prime or not", INT)], "whole number from 1 to p - 1", ["p is less than 3", "p is even"], G + "products inside the modular powers, where they fit.",
  "If 2^(p-1) leaves remainder 1 modulo p, the answer is the smallest t of 1 or more such that 2^t leaves remainder 1 modulo p; this holds for every odd prime and for some composite numbers such as 341 (answer 10). For every other composite p the answer is simply p - 1, although the true order is smaller: 9 gives 8."),
"U23": ("Remainder of a chosen kind", [("x", "number to reduce; must be 0 or more", INT), ("key", "list of exactly two entries: a text, then the size k (whole number, 1 or more)", "list: text, whole number")], "whole number", [NEG], G + "as in U11 and U12.",
  "If the text is exactly neg (small letters), the answer is that of U12 for x and k: x modulo (2^k + 1). For every other text, also the empty one and NEG, it is that of U11: x modulo (2^k - 1)."),
"U24": ("Covered primes that divide a number", SV, "list of whole numbers, ascending", [SVN], G + "as in U20 to U22.",
  "The answer is the list of all covered primes (see covered primes in the common part) that divide N, ascending. N = 0 gives all covered primes. If there are no covered primes (K below 1 or L below 3) the answer is the empty list for every N, also a negative one."),
"U25": ("Smallest covered prime that divides a number", SV, "whole number, or null if there is none", [SVN], G + "as in U24.",
  "The answer is the first entry of the U24 list, or null if that list is empty. It can miss a smaller prime divisor that is not covered, and it never reports 2."),
"U26": ("Smallest prime divisor that is certain", SV, "whole number, or null if there is none", [SVN], G + "as in U24.",
  "The answer is the smallest certain prime (see covered primes in the common part) that divides N, or null if none does. N = 0 gives 3 if K is 1 or more and L is 3 or more. If there are no certain primes the answer is null for every N, also a negative one."),
"U27": ("Duration of a beat", CK, REAL, [], NOG, "The answer is s * p: p converted to a real number, then one multiplication."),
"U28": ("Duration of a step", CK, REAL, [], NOG, "The answer is (s * p) * q, in exactly this order: s times p, rounded, then times q, rounded. Do not multiply p and q first."),
"U29": ("Duration of a number of steps", [*CK, ("c", "number of steps", INT)], REAL, [], NOG, "The answer is c * ((s * p) * q): first s times p, then times q, then times c, rounded after each multiplication."),
"U30": ("Time budget of one checked answer", [("s", "duration of one bit", REAL), ("w", "word size in bits", INT), ("e", "number of phases; not 0", INT)],
  "record with the five real numbers sync, execute, vote, verify, total", ["e is 0"], G + "w + 1 is a whole-number sum, made exactly before the conversion to a real number. For the largest w it needs 65 bits.",
  "Let T = w * s (w converted, one multiplication). sync = (T / e) / 2 in this order. execute = (w + 1) * s, where w + 1 is found exactly as a whole number, then converted. vote = s. verify = T. "
  "total is the sum of sync, execute, vote, verify in this order with error compensation, not the plain sum. Start with R = 0.0 and C = 0.0. For each term X in order: let Y = R + X. If the size of R is at least the size of X, add (R - Y) + X to C; otherwise add (X - Y) + R to C. Then R becomes Y. "
  "Every single operation is rounded to 64 bits. At the end, if C is not zero and is finite, total is R + C, otherwise R. A plain sum differs in the last bit for many inputs. A total of zero is always +0.0, also if all terms are -0.0."),
"U31": ("Table lookup on bit planes", [("m", "mask of the active positions", INT), ("t", "table; its lowest 16 bits are the entries 0 to 15", INT), *[(f"s{i}", PLANE + f"; it has weight {2**i} in the table index", INT) for i in range(4)]],
  "whole number", [], "No whole-number sum, difference or product is needed: these are bit operations.",
  "For every bit position v: if bit v of m is 0, bit v of the answer is 0. If it is 1, let j = (bit v of s0) + 2 * (bit v of s1) + 4 * (bit v of s2) + 8 * (bit v of s3); bit v of the answer is bit j of t. Negative numbers count as endless two's complement in all six inputs and in the answer, so the answer is negative exactly when m is negative and the table entry for the signs of the four planes is 1. Bits of t above place 15 are ignored, and so are bits of s0 to s3 where m is 0."),
"U32": ("Turn a list of numbers into bit planes", [("values", "the numbers", INTS), ("width", "bits per number", INT)], "list of width whole numbers",
  ["any value is negative", "any value is 2^width or more", "values is not empty and width is negative", "values is empty and width is 1 or more"], NOG,
  "The answer has width entries. Bit i of entry j is bit j of value number i, counting both from 0; so entry 0 holds the lowest bits and the first value sits in the lowest place. With width 0 and only zeros in values (or no values) the answer is the empty list. With no values and negative width it is also the empty list. No values and width 1 or more is refused."),
"U33": ("Turn bit planes back into a list of numbers", [("planes", "the bit planes, lowest bit first; each 0 or more", INTS), ("count", "how many numbers to read", INT)], "list of count whole numbers",
  ["planes is not empty and count is negative"], NOG,
  "The answer has count entries. Bit j of entry i is bit i of plane number j, counting from 0. Bits of a plane at place count and above are ignored. With no planes the answer is count zeros, and the empty list if count is 0 or negative. With planes and count 0 it is the empty list."),
"U34": ("Zero bits at the low end, up to a limit", [("a", "any whole number", INT), ("n", "the limit", INT)], "whole number from 0 up to n", [], NOG,
  "The answer is the smaller of n and the largest t such that 2^t divides a. For a = 0 it is n. For n of 0 or less it is 0. A negative a gives the same as its size without the sign."),
"U35": ("Largest proper divisor by trial", [("n", "the number", INT), ("divisors", "candidates, used in the given order; any whole numbers", INTS)], "whole number", ["a candidate 0 is reached while n is 0 or more"], G + "the square of each candidate.",
  "Go through the candidates in the given order. For each candidate d: first, if d * d is greater than n, stop with answer 1. Otherwise, if d divides n without remainder, stop with answer n / d (exact, so a negative d gives a negative answer). Otherwise go on. If the list ends, also if it is empty, the answer is 1. "
  "The square is compared before the division, so with a negative n the first candidate, whatever it is (also 0), gives 1. A candidate 0 with n of 0 or more is refused, but only if it is reached. The list need not be sorted or prime: a large candidate early in the list stops the search with 1. n = 0 with first candidate 2 gives 1."),
"U36": ("Table of smallest prime factors", [("limit", "last index of the table; 0 or more", INT)], "list of limit + 1 whole numbers", ["limit is negative"], G + "index sums and squares.",
  "Entry i, for i from 0 to limit, is the smallest prime that divides i, for i of 2 or more; a prime gives itself. Entry 0 is 0 and entry 1 is 1."),
}


def plain(v):
    return ((v["sync"] + v["execute"]) + v["vote"]) + v["verify"]


def pick(unit):
    """At least four answers that differ, and up to two refusals, all short and really observed."""
    rng = random.Random(unit)
    short = [r for r in SEEN if r["unit"] == unit and len(json.dumps(r)) < 330]
    rng.shuffle(short)
    values, seen = [], set()
    for r in sorted((r for r in short if "value" in r), key=lambda r: r["value"] in (0, None, []) or r["args"][-1] == 0):
        mark = json.dumps(r["value"])
        if mark not in seen or unit in ("U07", "U18") and len(values) < 6:
            seen.add(mark)
            values.append(r)
        if len(values) == 6:
            break
    if unit in ("U07", "U18"):
        values = [r for want in (True, False) for r in [r for r in short if r.get("value") is want][:4]]
    if unit in ("U27", "U28", "U29"):               # a negative zero
        values += [r for r in short if json.dumps(r.get("value")) == "-0.0"][:1]
    if unit == "U30":                               # totals where a plain sum is wrong
        values += [r for r in short if "value" in r and plain(r["value"]) != r["value"]["total"] and r not in values][:3]
    empty = [r for r in short if r.get("value", 1) in (None, []) and r not in values][:1]
    chosen = values + empty + [r for r in short if "error" in r][:2]
    return [{"input": {"unit": unit, "args": r["args"]},
             "output": {"error": True} if "error" in r else {"value": r["value"]}} for r in chosen]


def ranges(unit):
    out = []
    for (name, meaning, kind), limit in zip(D[unit][1], UNITS[unit]["limits"]):
        item = {"name": name, "meaning": meaning, "type": kind}
        if limit:
            item["supported_range"] = f"{limit[0]} to {limit[1]}" + (" for every whole number in the list" if "list" in kind else "")
            item["range_note"] = "The rebuild must answer correctly on this whole range, including the refusals in it."
        else:
            item["supported_range"] = "both" if kind == BOOL else "any text"
        out.append(item)
    return out


assert list(D) == list(UNITS) and all(len(D[u][1]) == len(UNITS[u]["limits"]) for u in D)
spec = {
    "goal": "Rebuild 36 independent calculations as one program. Each unit takes plain values and gives one answer, or refuses. "
            "Every answer has to be equal to the described one, real numbers bit for bit.",
    "interface": [{"name": u, "title": t, "inputs": ranges(u), "outputs": [o], "refuses_when": no, "guarded_arithmetic": g}
                  for u, (t, _, o, no, g, _) in D.items()],
    "functions": [
        "U01 to U10: arithmetic on n-bit words where the carry out of the top place comes back in at the lowest place",
        "U11, U12, U23: remainders by numbers next to a power of two",
        "U13 to U19: numbers held as remainders in three or four channels",
        "U20 to U22: primes, prime factors, order of two",
        "U24 to U26: prime divisors of a number among the covered primes",
        "U27 to U30: durations in real numbers",
        "U31 to U33: bit planes",
        "U34 to U36: simple reference calculations"],
    "behaviour": {
        "common": {
            "answers": "A call gives either one value or a refusal. The kind of refusal is not told apart. Every call is independent; nothing is remembered.",
            "modulo": "x modulo m with m above 0 always means the number from 0 to m - 1 that differs from x by a multiple of m, also for negative x.",
            "whole and real numbers": "Whole-number answers are written without a decimal point, real answers always as real numbers: 1 and 1.0 and true are three different answers, and 0.0 and -0.0 differ too. "
                "Real inputs are always given as real numbers. A whole number is converted to the nearest 64-bit real number, ties to even. Every real operation is rounded to nearest, ties to even; no fused or wider operations.",
            "channels": "For channel width n of 2 or more: m1 = 2^n - 1, m2 = 2^n, m3 = 2^n + 1, m4 = 2^k - 1 with k = n + 1 for even n and k = n + 2 for odd n. No two of them have a common factor. M = m1 * m2 * m3. For the supported widths M stays below 2^126, but the product of all four does not fit in 128 bits for large n.",
            "covered primes": "For K and L: take every odd prime p from 3 to L, both included. Let t be the smallest number of 1 or more with 2^t leaving remainder 1 modulo p; let g = t / 2 if t is even, and g = t if t is odd. p is covered if g is at most K. 2 is never covered. "
                "The certain primes are the covered primes that are smaller than the smallest uncovered odd prime up to L; if every odd prime up to L is covered, all of them are certain. K below 1 or L below 3 means that nothing is covered and nothing is certain."},
        "units": {u: d[5] for u, d in D.items()}},
    "constraints": [
        "guarded arithmetic wherever both operands and the result fit in 64 unsigned bits; a guard refusal must never happen on correct arithmetic",
        "Whole numbers up to 127 bits plus sign occur in inputs and answers; where an operand or a result does not fit in 64 unsigned bits, exact wider arithmetic is used without the guard.",
        "No overflow may change an answer: intermediate values that could exceed 128 bits have to be avoided, for example by reducing each factor first.",
        "The supported ranges in the interface have to be covered completely; each call should take well under a second."],
    "excluded": [
        "Inputs of another type than stated, missing or additional inputs, and real numbers that are not finite.",
        "Numbers outside the supported ranges, in particular negative bit planes in U33.",
        "The texts of refusals.",
        "Everything of the original that is not one of the 36 calculations: files, reports, screens, processes and circuit descriptions."],
    "contradictions": [
        "U22 does not give the true order for most composite numbers; it gives p - 1. This is the observed behaviour and has to be kept.",
        "U25 may give a prime that is not the smallest prime divisor; U26 is the careful form.",
        "U24 to U26 refuse a negative N only when at least one prime is covered.",
        "U32 refuses an empty list for width 1 or more, but U33 accepts an empty list.",
        "U14 ignores a wrong fourth channel; only U18 looks at it.",
        "U15 to U17 accept lists of unequal length silently and shorten the result."],
    "examples": [e for u in D for e in pick(u)],
}
(HERE / "spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), "utf-8")
count = {u: [sum(e["input"]["unit"] == u and k in e["output"] for e in spec["examples"]) for k in ("value", "error")] for u in D}
print(count)
