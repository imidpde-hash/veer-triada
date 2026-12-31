"""Bridge to your VEER 1.5 x Triada x Rust kit in ../../hybrid (copied unchanged).

VEER proposes a rule from observations, Triada checks the score that decides which
worlds survive, and an independent recount from the raw observations checks Triada.
The Rust and Python versions run on the same data and every state is compared.
"""
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "hybrid"
MANIFEST = ROOT / "hybrid.origin.sha256"  # the kit as copied from drive D; Reforge now changes its own copy
IMAGE = "veer-trace-hybrid:dev"

sys.dont_write_bytecode = True  # keep the kit identical to its manifest
sys.path.insert(0, str(KIT))
import run as kit  # noqa: E402
from compare import compare  # noqa: E402
from veer import formula  # noqa: E402


def status():
    """Which kit files differ from the copy taken from drive D (expected: the Phase A changes)."""
    changed, count = [], 0
    for line in MANIFEST.read_text("utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        wanted, name = line.split(maxsplit=1)
        path = KIT / name.lstrip("*")
        count += 1
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != wanted:
            changed.append(path.relative_to(KIT).as_posix())
    return {"files": count, "changed_since_origin": changed}


def _cases(observations):
    """Check the rows and return (width, {input bits as a number: output})."""
    width, cases = None, {}
    for number, row in enumerate(observations, 1):
        bits, out = row["in"], row["out"]
        width = len(bits) if width is None else width
        if not 1 <= width <= 5 or len(bits) != width or any(b not in (0, 1) for b in [*bits, out]):
            raise ValueError(f"row {number}: each row needs the same 1 to 5 yes/no inputs and one yes/no output")
        value = int("".join(str(int(b)) for b in bits), 2)
        if cases.setdefault(value, int(out)) != int(out):
            raise ValueError(f"row {number}: input {bits} gave both 0 and 1, so these inputs do not decide "
                             "the output alone; add the missing input or remove noise first")
    if not cases:
        raise ValueError("no observations")
    return width, cases


def learn(observations, ticks=12, seed=42, engine="both", grammar="counting"):
    """observations: [{"in": [0/1, ...up to 5], "out": 0/1}, ...]. Returns (summary, full run)."""
    if engine not in ("both", "rust", "python") or not 1 <= ticks <= 128:
        raise ValueError("engine is both, rust or python; ticks 1 to 128")
    width, cases = _cases(observations)
    spare = 5 - width
    # An input the target does not have cannot matter: show every setting of it with the same output.
    known = {(value << spare) | extra: out for value, out in cases.items() for extra in range(1 << spare)}
    rows = [f"{tick},{n},{out},1" for tick in range(1, ticks + 1) for n, out in sorted(known.items())]
    text = "\n".join(["tick,hood,bit,count", *rows]) + "\n"

    runs, rust_problem = {}, None
    if engine != "rust":
        runs["python"] = kit.fit(text, seed, engine="python", states=True, grammar=grammar)
    if engine != "python":
        try:
            runs["rust"] = kit.fit(text, seed, engine="rust", states=True, grammar=grammar)
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            if engine == "rust":
                raise
            rust_problem = str(error)
    agree = compare(runs["python"], runs["rust"])["ok"] if len(runs) == 2 else None
    full = runs.get("rust") or runs["python"]
    model = full["model"]

    mask = sum(1 << n for n in known)
    values = sum(out << n for n, out in known.items())
    direct = (formula.suggest_counting if grammar == "counting" else formula.suggest_extended)(mask, values, 1)[0]
    direct_rule = formula.evaluate(direct)
    votes = {n: ones for n, ones, _ in model["forks"]}
    unknown = []
    for value in range(1 << width):
        n = value << spare
        if value not in cases:
            guesses = {"swarm_vote": model["vote"] >> n & 1, "leader": model["effective"] >> n & 1,
                       "direct_search": direct_rule >> n & 1}
            unknown.append({"in": [value >> (width - 1 - i) & 1 for i in range(width)], **guesses,
                            "worlds_for_1": votes[n], "all_agree": len(set(guesses.values())) == 1})
    # The swarm keeps a formula plus single exceptions. Print a rule that explains every observation by itself.
    def misses(rule):
        return [value for value, out in cases.items()
                if any(rule >> ((value << spare) | extra) & 1 != out for extra in range(1 << spare))]
    absent = re.compile(rf"\b[{'abcde'[width:]}]\b|a\.\.e") if spare else None  # inputs the target does not have
    options = [(formula.display(model["formula"]), model["raw"]), (formula.display(direct), direct_rule), ("0", 0)]
    text, exceptions = min(((shown, misses(rule)) for shown, rule in options if not (absent and absent.search(shown))),
                           key=lambda option: len(option[1]))
    if exceptions:
        text += " EXCEPT " + ", ".join(f"{value:0{width}b} gives {cases[value]}" for value in sorted(exceptions))
    fits = all(model["effective"] >> n & 1 == out for n, out in known.items())
    return {"formula": text, "formula_alone_fits": not exceptions,
            "fits_observations": fits,
            "direct_search_formula": formula.display(direct),
            "direct_search_fits": all(direct_rule >> n & 1 == out for n, out in known.items()),
            "observed_cases": len(cases), "possible_cases": 1 << width,
            "confirmed": fits and not unknown, "unknown_cases": unknown,
            "engines": sorted(runs), "rust_and_python_identical": agree, "rust_not_run": rust_problem,
            "grammar": grammar, "guard": "hybrid: range + Triada channel + recount from observations"}, full


def replay():
    """Your recorded 248 + 16 case in both languages, against the stored result."""
    python = kit.demo_python()
    rust = json.loads(kit.rust("demo"))
    stored = json.loads((KIT / "examples" / "demo.json").read_text("utf-8"))
    rows = {name: {"used": r["run"]["event"]["used"] if r["run"]["event"] else None,
                   "first_divergence": r["first_divergence"], "future_bits_right": r["future"], "of": 4096}
            for name, r in rust.items()}
    return {"rust_python_and_stored_identical": rust == python == stored, "cases": rows}


def verify():
    """Your full verify.py: every state, 1440 + 384 + 384 fault cases, Rust against Python."""
    from verify import verify as full_check
    return full_check()


def build(out):
    """Rebuild the Rust core from source: offline, sources read-only, tests and lints first.

    The old modes must give byte-identical output to the binary copied from drive D
    (hybrid.origin.bin) before the new build replaces hybrid/bin.
    """
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    steps = ("cargo test --release --offline --locked && "
             "cargo clippy --release --offline --locked -- -D warnings && "
             "cargo build --release --offline --locked && cp /tmp/t/release/veer-triada /out/ && "
             "cp /origin /tmp/shipped && chmod +x /tmp/shipped && "
             "for c in demo matrix coupled operand; do /tmp/t/release/veer-triada $c > /tmp/a && "
             "/tmp/shipped $c > /tmp/b && cmp /tmp/a /tmp/b && echo \"same output: $c\" || exit 1; done")
    done = subprocess.run(
        ["docker", "run", "--rm", "--pull=never", "--network", "none",
         "--mount", f"type=bind,src={KIT},dst=/src,readonly", "--mount", f"type=bind,src={out},dst=/out",
         "--mount", f"type=bind,src={ROOT / 'hybrid.origin.bin'},dst=/origin,readonly",
         "-e", "CARGO_TARGET_DIR=/tmp/t", "-w", "/src", IMAGE, "sh", "-c", steps],
        capture_output=True, text=True, encoding="utf-8", timeout=900)
    log = done.stdout + done.stderr
    if done.returncode:
        raise ValueError("Rust build failed:\n" + log[-3000:])
    # Every check passed: this build becomes the one `learn` and the replays use.
    shutil.copyfile(out / "veer-triada", kit.BIN)
    install = str(kit.BIN)
    return {"tests": [line for line in log.splitlines() if line.startswith("test result")],
            "same_output_as_shipped_binary": [line.split(": ")[1] for line in log.splitlines()
                                              if line.startswith("same output")],
            "binary": str(out / "veer-triada"),
            "installed_for_learn": install}
