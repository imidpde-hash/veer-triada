"""The clean-room barrier: the only document allowed to pass from analyst to builder.

It carries Function and Behaviour. Structure (names, code, layout) must not cross.
The check is mechanical and catches obvious leaks only; it is not a legal review.
"""
import re

REQUIRED = ("goal", "interface", "functions", "behaviour", "constraints", "excluded", "examples")
CODE = re.compile(r"```|\bdef \w+\(|\bfn \w+\(|\bclass \w+[\(:{]|\bimport \w+|;\s*$|=>|\breturn \w+", re.M)


# Too common to identify a name: a name needs two other words before its words count as a trace.
COMMON = set("a all an and any are as at be by for from has have in is it no not of on or per the to with".split())


def _words(text):
    """Lower-case words; order_of_two, orderOfTwo and "Order of two" give the same list."""
    return [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|[^\W\da-zA-Z_]+", text)]


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _internal_names(atoms):
    """Names that identify the original's structure: snake_case, camelCase, or private."""
    names = set()
    for item in atoms["files"]:
        for name in item.get("identifiers", []):
            if len(name) >= 4 and not name.startswith("__") and ("_" in name or re.search(r"[a-z][A-Z]", name)):
                names.add(name)
    return names


def _public_names(spec):
    """Names the interface allows. "Ring.add" allows Ring and add too: callers must write both."""
    names = {i.get("name") for i in spec.get("interface", []) if isinstance(i, dict)}
    return names | {part for name in names if isinstance(name, str) for part in name.split(".")}


def names_unknown(atoms):
    """Files whose internal names this tool cannot see, so the leak check cannot cover them."""
    return [f["path"] for f in atoms["files"] if f["language"] == "binary"
            or (f["language"] not in ("text", "other") and "identifiers" not in f)]


def check(spec, atoms):
    """Return a list of problems; an empty list means the spec may cross the barrier."""
    if not isinstance(spec, dict):
        return ["spec must be a JSON object"]
    problems = [f"missing field: {key}" for key in REQUIRED if key not in spec]
    text = "\n".join(_strings(spec))
    for name in sorted(_internal_names(atoms) - _public_names(spec)):
        if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text):
            problems.append(f"internal name leaked: {name}")
    if CODE.search(text):
        problems.append("text looks like source code")
    if not spec.get("examples"):
        problems.append("no input/output examples, so the oracle cannot prove anything")
    return problems


def warnings(spec, atoms):
    """Original names whose words stand together in the spec, as in "Order of two" for order_of_two.

    The builder may pick the same name again. Ordinary prose can match too, so a person decides;
    a warning does not close the barrier.
    """
    if not isinstance(spec, dict):
        return []
    # Words on two sides of a full stop, comma or bracket do not stand together.
    phrases = [f" {' '.join(_words(part))} " for text in _strings(spec) for part in re.split(r"[^\w\s-]+", text)]
    found = []
    for name in sorted(_internal_names(atoms) - _public_names(spec)):
        words = _words(name)
        if len(set(words) - COMMON) >= 2 and any(f" {' '.join(words)} " in phrase for phrase in phrases):
            found.append(f"original name in ordinary words: {name}")
    return found
