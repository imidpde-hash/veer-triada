"""Large programs: find the pure logic and calculations, leave the rest out.

A function counts as logic when nothing but its arguments can influence it and it changes nothing
outside itself. Methods count too when their class only sets its own data while it is created; its
creation arguments then come first. Everything else (files, screens, network, clocks) is listed with
the reason. The check reads the source and is cautious, not a proof: `observe` runs the code offline.
Python only. This is team A's side of the clean room: names in the map must not cross the barrier.
"""
import ast
import json
import random
import subprocess
import sys
import time
import uuid
from pathlib import Path

from .fuzz import vary_text

BUILTINS = {"abs", "all", "any", "bin", "bool", "dict", "divmod", "enumerate", "float", "frozenset", "int",
            "isinstance", "len", "list", "map", "max", "min", "ord", "chr", "pow", "range", "reversed", "round",
            "set", "sorted", "str", "sum", "tuple", "zip", "filter", "type", "repr", "format", "hash", "iter", "next",
            "ValueError", "TypeError", "ArithmeticError", "OverflowError", "ZeroDivisionError", "IndexError",
            "KeyError", "AssertionError", "RuntimeError", "Exception", "bytearray", "bytes", "slice"} - {"hash"}
PURE_MODULES = {"math", "itertools", "functools", "operator", "fractions", "re", "json"}
NOT_PURE = {("json", "load"), ("json", "dump")}  # these two work on open files
PATTERN = {"sub", "subn", "findall", "finditer", "search", "match", "fullmatch", "split"}
READS = {"bit_length", "bit_count", "get", "items", "keys", "values", "copy", "count", "index", "split", "join", "strip",
         "lstrip", "rstrip", "startswith", "endswith", "replace", "upper", "lower", "zfill", "rjust", "ljust", "format",
         "isdigit", "union", "intersection", "difference", "issubset", "is_integer", "as_integer_ratio", "partition",
         "rpartition", "splitlines", "removeprefix", "removesuffix", "isdisjoint", "to_bytes", "from_bytes", "hex",
         "fromkeys", "group", "groups", "groupdict", "start", "end", "span"}
CHANGES = {"append", "extend", "add", "update", "setdefault", "pop", "insert", "remove", "sort", "discard", "clear",
           "popitem", "reverse"}
SKIP = {".git", "node_modules", "target", "venv", ".venv", "__pycache__", "tests", "test"}
CONSTANT = (ast.Constant, ast.Tuple, ast.UnaryOp, ast.BinOp, ast.Name, ast.operator, ast.unaryop, ast.Load)


def _files(root):
    root = Path(root).resolve()
    if root.is_file():
        return root.parent, [root]
    found = [p for p in sorted(root.rglob("*.py")) if not SKIP & set(p.relative_to(root).parts[:-1])
             and not p.name.startswith("test")]
    return root, found


def _constant(node):
    """An expression that can never change: numbers, text, and tuples or sums of them."""
    return all(isinstance(n, CONSTANT) for n in ast.walk(node))


def _pattern(node, names):
    """A search pattern built once from fixed text: re.compile(r"...", re.I)."""
    return isinstance(node, ast.Call) and ast.unparse(node.func) == "re.compile" and names.get("re") == ("module", "re") \
        and not node.keywords and all(_constant(a) or ast.unparse(a).startswith("re.") and not isinstance(a, ast.Call)
                                      for a in node.args)


def _module(root, path):
    tree = ast.parse(path.read_text("utf-8-sig"))
    name = ".".join(path.relative_to(root).with_suffix("").parts).removesuffix(".__init__")
    package = name if path.name == "__init__.py" else name.rpartition(".")[0]
    names, assigned = {}, {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for a in node.names:
                names[a.asname or a.name.split(".")[0]] = ("module", a.name if a.asname else a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            base = package.split(".")[:len(package.split(".")) - node.level + 1] if node.level else []
            source = ".".join([*filter(None, base), *filter(None, [node.module])])
            for a in node.names:
                names[a.asname or a.name] = ("from", source, a.name)
        elif isinstance(node, ast.FunctionDef):
            names[node.name] = ("function", node)
        elif isinstance(node, ast.ClassDef):
            names[node.name] = ("class", node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                for leaf in ast.walk(target):
                    if isinstance(leaf, ast.Name):
                        assigned[leaf.id] = assigned.get(leaf.id, 0) + 1
                        names[leaf.id] = ("constant", node.value)
    for key, times in assigned.items():
        if times == 1 and _pattern(names[key][1], names):
            names[key] = ("pattern",)
        elif times > 1 or not _constant(names[key][1]):
            names[key] = ("variable",)
    return name, names


def _packages(module, modules):
    """Outside packages that loading this module needs, also through other modules of the program."""
    needed, seen, todo = set(), set(), [module]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        if "." in name:
            todo.append(name.rpartition(".")[0])  # loading a.b loads a first
        for entry in modules.get(name, {}).values():
            if entry[0] in ("module", "from"):
                source = entry[1]
                inside = [m for m in (source, f"{source}.{entry[2]}" if entry[0] == "from" else source) if m in modules]
                if inside:
                    todo += inside
                elif source and source.split(".")[0] not in sys.stdlib_module_names \
                        and not any(m.startswith(source + ".") for m in modules):
                    needed.add(source.split(".")[0])
    return sorted(needed)


def _root(node):
    while isinstance(node, (ast.Attribute, ast.Subscript, ast.Call)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.id if isinstance(node, ast.Name) else None


def _methods(cls):
    return {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}


def _dataclass(cls):
    return any("dataclass" in ast.unparse(d) for d in cls.decorator_list)


def _kind(node):
    return {ast.unparse(d) for d in node.decorator_list}


def _why_not(node, module, modules, owner=None):
    """(reason it is not pure or None, project functions it calls). owner: the class of a method."""
    if _kind(node) - ({"staticmethod", "property"} if owner else set()):
        return "has a decorator", set()
    if node.args.vararg or node.args.kwarg:
        return "takes any number of arguments", set()
    params = {a.arg for a in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]}
    me = node.args.args[0].arg if owner and "staticmethod" not in _kind(node) and node.args.args else None
    inside = [n for part in [*node.body, node.args] for n in ast.walk(part)]
    local, calls = set(params), set()
    for n in inside:
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            local.add(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.ExceptHandler)) and n is not node and n.name:
            local.add(n.name)
        elif isinstance(n, ast.arg):
            local.add(n.arg)
    fixed = params - {me} if node.name == "__init__" else params
    by_method = {}
    for m, names in modules.items():
        for c, entry in names.items():
            if entry[0] == "class":
                for method in _methods(entry[1]):
                    by_method.setdefault(method, set()).add((m, f"{c}.{method}"))
    for n in inside:
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            return "changes a shared variable", set()
        if isinstance(n, (ast.Yield, ast.YieldFrom, ast.Await, ast.AsyncFunctionDef)):
            return "gives results step by step", set()
        if isinstance(n, (ast.Import, ast.ImportFrom, ast.ClassDef, ast.With)):
            return "loads or opens something inside", set()
        if isinstance(n, (ast.Attribute, ast.Subscript)) and isinstance(n.ctx, (ast.Store, ast.Del)):
            if _root(n) in fixed or _root(n) not in local:
                return "changes an argument or object", set()
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load) and me and isinstance(n.value, ast.Name) \
                and n.value.id == me and n.attr in _methods(owner):
            calls.add((module, f"{owner.name}.{n.attr}"))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            base, attr = _root(n.func), n.func.attr
            entry = modules[module].get(base) if base not in local else None
            if entry and entry[0] == "from" and entry[1] in modules:
                entry = modules[entry[1]].get(entry[2])
            if entry and entry[0] == "module" and entry[1] in PURE_MODULES and (entry[1], attr) not in NOT_PURE \
                    or me and base == me and attr in _methods(owner):
                pass
            elif entry and entry[0] == "pattern" and attr in PATTERN and isinstance(n.func.value, ast.Name):
                pass
            elif attr in by_method:  # before the harmless names: the program may define its own get or add
                calls |= by_method[attr]
            elif attr in CHANGES and base in local - fixed or attr in READS:
                pass
            else:
                return f"calls .{attr}() on something unknown", set()
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in local:
            entry, target = modules[module].get(n.id), (module, n.id)
            if entry and entry[0] == "from" and entry[1] in modules:
                target = (entry[1], entry[2])
                entry = modules[entry[1]].get(entry[2], ("unknown",))
            if entry is None:
                if n.id not in BUILTINS:
                    return f"uses {n.id}", set()
            elif entry[0] == "function":
                calls.add(target)
            elif entry[0] == "class":
                if not _dataclass(entry[1]):
                    calls.add((target[0], target[1] + ".__init__"))
            elif entry[0] in ("from", "module") and entry[1] in PURE_MODULES:
                pass
            elif entry[0] not in ("constant", "pattern"):
                return f"uses {entry[0]} {n.id}", set()
    return None, calls


def _params(node, skip=0):
    args = [*node.args.posonlyargs, *node.args.args][skip:]
    return [{"name": a.arg, "type": ast.unparse(a.annotation) if a.annotation else None} for a in args]


def survey(target):
    """Every function and method of the program, split into logic and the rest."""
    root, files = _files(target)
    modules, unreadable, lines = {}, [], 0
    for path in files:
        try:
            name, names = _module(root, path)
            modules[name] = names
            lines += len(path.read_text("utf-8-sig").splitlines())
        except (SyntaxError, UnicodeDecodeError) as error:
            unreadable.append({"file": path.relative_to(root).as_posix(), "why": str(error)})
    found = {}
    for m, names in modules.items():
        for k, v in names.items():
            if v[0] == "function":
                found[m, k] = (v[1], None)
            elif v[0] == "class":
                found.update({(m, f"{k}.{n}"): (f, v[1]) for n, f in _methods(v[1]).items()})
    checked = {key: _why_not(node, key[0], modules, owner) for key, (node, owner) in found.items()}
    for key, (_, owner) in found.items():  # a method depends on how its object is created
        maker = (key[0], f"{owner.name}.__init__") if owner else None
        if maker in found and key != maker:
            checked[key][1].add(maker)
    reasons = {key: why for key, (why, _) in checked.items() if why}
    while True:  # a function that calls impure code is impure too
        more = {key: "calls " + ".".join(bad) for key, (_, calls) in checked.items() if key not in reasons
                for bad in sorted(calls) if bad in reasons or bad not in found}
        if not more:
            break
        reasons.update(more)
    packages = {m: _packages(m, modules) for m in modules}
    logic = []
    for key in sorted(set(found) - set(reasons)):
        node, owner = found[key]
        if node.name == "__init__":
            continue
        makes = []
        if owner:
            maker = found.get((key[0], f"{owner.name}.__init__"))
            if maker:
                makes = _params(maker[0], 1)
            elif _dataclass(owner):
                makes = [{"name": n.target.id, "type": ast.unparse(n.annotation)} for n in owner.body
                         if isinstance(n, ast.AnnAssign)]
        static = "staticmethod" in _kind(node)
        logic.append({"module": key[0], "name": key[1], "init": 0 if static else len(makes),
                      "params": ([] if static else makes) + _params(node, 1 if owner and not static else 0),
                      "needs_packages": packages[key[0]], "lines": node.end_lineno - node.lineno + 1,
                      "calls": sorted(".".join(c) for c in checked[key][1])})
    return {"root": str(root), "files": len(files), "lines": lines,
            "functions": sum(1 for _, name in found if not name.endswith("__init__")), "logic": logic,
            "left_out": [{"module": m, "name": n, "why": reasons[m, n]} for m, n in sorted(reasons)],
            "unreadable": unreadable}


# --- running: original in a container, rebuild in a container, both answer JSON lines ---------------

ROOT = Path(__file__).resolve().parents[2]
RUST, PYTHON = "veer-trace-hybrid:dev", "python:3.12-slim"


def _stop(name, tries=60):
    """End a container and wait until it is gone. `docker kill` can return while it still runs, and with `--rm`
    the removal happens later, so ask again until the list is empty. False means it could not be stopped."""
    for _ in range(tries):
        subprocess.run(["docker", "rm", "--force", name], capture_output=True)
        left = subprocess.run(["docker", "ps", "--all", "--quiet", "--filter", f"name={name}"], capture_output=True, text=True)
        if left.returncode == 0 and not left.stdout.strip():
            return True
        time.sleep(0.25)
    return False


def _docker(image, mounts, command, text=None, timeout=300):
    name = f"reforge-{uuid.uuid4().hex}"
    args = ["docker", "run", "--rm", "-i", "--name", name, "--pull=never", "--network", "none", "--memory", "1g", "--pids-limit", "256"]
    for source, inside, writable in mounts:
        args += ["--mount", f"type=bind,src={Path(source).resolve()},dst={inside}" + ("" if writable else ",readonly")]
    try:
        done = subprocess.run([*args, image, *command], input=text, capture_output=True, text=True, encoding="utf-8",
                              timeout=timeout)
    except subprocess.TimeoutExpired:  # this ends only the docker command; the container would run on
        note = "" if _stop(name) else f"; the container {name} could not be stopped, please end it by hand"
        raise ValueError(f"no answer within {timeout} seconds from the container running {command[0]}{note}") from None
    if done.returncode:
        raise ValueError("container failed:\n" + (done.stdout + done.stderr)[-3000:])
    return done.stdout


def _answers(text, cases):
    rows = [json.loads(line) for line in text.split("\n") if line]
    if len(rows) != len(cases):
        raise ValueError(f"{len(rows)} answers for {len(cases)} cases")
    return rows


def _ask(cases):
    return "".join(json.dumps({"unit": c["unit"], "args": c["args"]}) + "\n" for c in cases)


def observe(target, units, cases, budget=240):
    """What the original answers. units: {"U01": {"module", "name", "init"}}; cases: [{"unit", "args"}].

    A case over 5 seconds is marked {"skipped": "over 5 seconds"}. After `budget` seconds the cases still open
    are marked {"skipped": "time ran out"}. Skipped is neither an answer nor a refusal.
    """
    out = _docker(PYTHON, [(target, "/app", False), (ROOT / "rebuild" / "runner.py", "/runner.py", False)],
                  ["python", "-B", "/runner.py", json.dumps(units), str(budget)], _ask(cases),
                  timeout=budget + 60)
    return _answers(out, cases)


def rebuilt(program, cases):
    return _answers(_docker(RUST, [(program, "/rebuilt", False)], ["/rebuilt"], _ask(cases)), cases)


def build(folder):
    """Test, lint and build a Rust rebuild. It may use only the host crate, which carries the guards."""
    folder = Path(folder).resolve()
    _docker(RUST, [(ROOT / "rebuild" / "host", "/src/host", False), (ROOT / "hybrid", "/src/hybrid", False),
                   (folder, "/src/new", True)],
            ["sh", "-c", "mkdir /tmp/w && cp -r /src/host /src/hybrid /tmp/w/ && mkdir /tmp/w/new && "
             "cp -r /src/new/Cargo.toml /src/new/src /tmp/w/new/ && cd /tmp/w/new && "
             "cargo test --release --offline && cargo clippy --release --offline -- -D warnings && "
             "cargo build --release --offline && cp target/release/rebuilt /src/new/rebuilt"], timeout=600)
    return folder / "rebuilt"


def _same(a, b):
    """Equal including type: 1, 1.0 and true are three different answers."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def compare(target, units, cases, program):
    """Ask the original first, then the rebuild only what the original answered."""
    answers = list(zip(cases, observe(target, units, cases)))
    skipped = [{"unit": c["unit"], "args": c["args"], **a} for c, a in answers if "skipped" in a]
    answers = [(c, a) for c, a in answers if "skipped" not in a]
    rows = [(c, a, b) for (c, a), b in zip(answers, rebuilt(program, [c for c, _ in answers]))]
    wrong = [{"unit": c["unit"], "args": c["args"], "original": a, "rebuilt": b} for c, a, b in rows if not _same(a, b)]
    per = {}
    for unit, kind in [(c["unit"], "refused" if "error" in a else "values") for c, a, _ in rows] + \
            [(c["unit"], "skipped") for c in skipped]:
        per.setdefault(unit, {"values": 0, "refused": 0, "skipped": 0})[kind] += 1
    return {"cases": len(cases), "compared": len(rows), "skipped": len(skipped), "first_skipped": skipped[:5],
            "disagreements": len(wrong), "first": wrong[:5],
            "units_never_giving_a_value": sorted(u for u in units if not per.get(u, {}).get("values")),
            "per_unit": per}


def _number(old, low, high, rng):
    if isinstance(old, float):
        return min(high, max(low, old * 10 ** rng.uniform(-3, 3)))
    bits = max(1, int(high).bit_length())
    value = rng.choice((low, high, low + 1, high - 1, old + 1, old - 1, rng.randint(low, high),
                        (1 << rng.randrange(bits + 1)) + rng.randint(-2, 2), rng.getrandbits(rng.randint(1, bits))))
    return min(high, max(low, value))


def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for inner in value.values() if isinstance(value, dict) else value:
            yield from _texts(inner)


def _vary(value, limits, rng, pool=None):
    if isinstance(value, bool):
        return rng.random() < 0.5
    if isinstance(value, (int, float)) and limits:
        return _number(value, *limits, rng) if rng.random() < 0.7 else value
    if isinstance(value, str) and pool and rng.random() < 0.7:
        return vary_text(value, pool, rng)
    if isinstance(value, list):
        return [_vary(v, limits, rng, pool) if limits or not isinstance(v, bool) else v for v in value]
    if isinstance(value, dict) and pool:
        return {k: _vary(v, None, rng, pool) if not isinstance(v, bool) else v for k, v in value.items()}
    return value


def _varied(args, limits, rng, pool=None):
    """pool: known texts of the unit; without it texts stay as they are. An argument marked "fixed" never changes."""
    return [v if m == "fixed" else _vary(v, m, rng, pool) for v, m in zip(args, limits)]


def fuzz(target, units, cases, program, seconds=30, seed=1, batch=12000):
    """Vary recorded cases. "limits" has one entry per argument: [low, high] for numbers, null, or "fixed".

    Texts are varied too, unless the argument is "fixed": right for a text that is only a choice from a list.
    """
    rng, end, total, skipped = random.Random(seed), time.monotonic() + seconds, 0, 0
    pools = {}
    for c in cases:
        pools.setdefault(c["unit"], []).extend(_texts(c["args"]))
    while True:
        tries = []
        for _ in range(batch):
            c = rng.choice(cases)
            limits = units[c["unit"]]["limits"]
            tries.append({"unit": c["unit"], "args": _varied(c["args"], limits, rng, pools[c["unit"]])})
        result = compare(target, units, tries, program)
        total, skipped = total + result["compared"], skipped + result["skipped"]
        if result["disagreements"] or time.monotonic() > end:
            return {"inputs_tried": total, "skipped": skipped, "seed": seed,
                    "disagreements": result["disagreements"], "first": result["first"]}


def _inputs(units, cases, seed, tries=2000, each=20):
    """Inputs for units that state their "facts": all recorded ones, and new ones for every combination.

    New inputs mix the recorded arguments of a unit and vary numbers inside its limits. Texts are mixed,
    never invented. Several inputs per combination: one alone could not show that a fact is missing.
    """
    rng, tried = random.Random(seed), [c for c in cases if c["unit"] in units]
    recorded = len(tried)
    for unit in units:
        own = [c["args"] for c in tried[:recorded] if c["unit"] == unit]
        for _ in range(tries if own else 0):
            args = [rng.choice([other[i] for other in own if len(other) > i]) for i in range(len(rng.choice(own)))]
            tried.append({"unit": unit, "args": _varied(args, units[unit]["limits"], rng)})
    facts = json.dumps({unit: {"facts": about["facts"]} for unit, about in units.items()})
    rows = _answers(_docker(PYTHON, [(ROOT / "rebuild" / "facts.py", "/facts.py", False)],
                            ["python", "-B", "/facts.py", facts], _ask(tried)), tried)
    kept, count, seen = [], {}, set()
    for number, (case, bits) in enumerate(zip(tried, rows)):
        if number < recorded and case.get("bits", bits) != bits:
            raise ValueError(f"{case['unit']}: noted {case['bits']}, but the facts give {bits} for {case['args']}")
        same, key = json.dumps([case["unit"], case["args"]]), (case["unit"], str(bits))
        if bits is None or same in seen or number >= recorded and count.get(key, 0) >= each:
            continue
        seen.add(same)
        count[key] = count.get(key, 0) + 1
        kept.append({"unit": case["unit"], "args": case["args"], "bits": bits, "recorded": number < recorded})
    return kept


def decisions(target, units, cases, seed=1):
    """VEER learns every yes/no unit from at most five facts.

    A unit with "facts" (Python expressions over the arguments `a`) gets its missing cases from Reforge, asked
    on the original. For other units the facts are the "bits" noted with each case. A rule is confirmed only
    when every combination of facts was seen on the original. Open combinations are listed: find a case for
    them, or explain in the spec why they cannot happen.
    """
    from . import hybrid
    stated = {unit: about for unit, about in units.items() if about.get("facts")}
    marked = [c for c in cases if "bits" in c and c["unit"] not in stated]
    marked += _inputs(stated, cases, seed) if stated else []
    rows, refused, skipped = ({unit: [] for unit in stated} for _ in range(3))
    for case, answer in zip(marked, observe(target, units, marked)):
        if isinstance(answer.get("value"), bool):
            rows.setdefault(case["unit"], []).append({**case, "in": case["bits"], "out": int(answer["value"])})
        elif case["unit"] in stated:
            (skipped if "skipped" in answer else refused)[case["unit"]].append(case["bits"])
    result = {}
    for unit, seen in sorted(rows.items()):
        try:
            rule, _ = hybrid.learn(seen)
        except ValueError as error:
            result[unit] = {"does_not_fit_veer": str(error)}
            clash = next(([a["args"], b["args"]] for a in seen for b in seen
                          if a["in"] == b["in"] and a["out"] != b["out"]), None)
            if clash:
                result[unit]["same_facts_other_answer"] = clash
            continue
        result[unit] = {k: rule[k] for k in ("formula", "formula_alone_fits", "fits_observations", "confirmed",
                                             "observed_cases", "possible_cases", "unknown_cases",
                                             "rust_and_python_identical", "rust_not_run")}
        if unit in stated:
            first = {}
            for row in seen:  # recorded inputs come first
                first.setdefault(tuple(row["in"]), row)
            missing = [u["in"] for u in rule["unknown_cases"]]
            result[unit] |= {
                "inputs_asked": len(seen),
                "found_cases": [{k: r[k] for k in ("args", "bits", "out")} for r in first.values() if not r["recorded"]],
                "always_refused": [bits for bits in missing if bits in refused[unit] and bits not in skipped[unit]],
                "skipped": [bits for bits in missing if bits in skipped[unit]],
                "no_input_found": [bits for bits in missing if bits not in refused[unit] + skipped[unit]]}
    return result
