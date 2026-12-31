"""Clean-room distance: how much of the original's structure shows up in the rebuild.

Equality of behaviour is the oracle's job. This measures the other half of the
clean-room claim: that the code itself was not copied. It reports numbers, not a
verdict, because short programs that do the same thing can share some shape by
necessity (NEC v. Intel). Python files only.
"""
import ast
import builtins
import io
import json
import keyword
import re
import tokenize
from pathlib import Path

N = 4  # length of the node-type sequences that are compared
RUN = 3  # shortest run of identical normalized lines that counts as copied


def _files(path):
    path = Path(path)
    return sorted(path.rglob("*.py")) if path.is_dir() else [path]


def _shape(tree):
    """Node types in walk order, without names or constants."""
    return [type(node).__name__ for node in ast.walk(tree)]


def _grams(sequence):
    return {tuple(sequence[i:i + N]) for i in range(len(sequence) - N + 1)}


def _names(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
    return names


def _lines(text):
    """Code lines with comments, strings and blank lines removed, identifiers kept."""
    kept, line = [], []
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type in (tokenize.COMMENT, tokenize.STRING, tokenize.NL, tokenize.NEWLINE,
                              tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING, tokenize.ENDMARKER):
                if token.type in (tokenize.NEWLINE, tokenize.NL) and line:
                    kept.append(" ".join(line))
                    line = []
                continue
            line.append(token.string)
    except (tokenize.TokenError, SyntaxError):
        pass
    if line:
        kept.append(" ".join(line))
    return kept


def _longest_run(a, b):
    best, previous = 0, [0] * (len(b) + 1)
    for x in a:
        row = [0]
        for j, y in enumerate(b):
            row.append(previous[j] + 1 if x == y else 0)
        best = max(best, row[-1])
        previous = row
    return best


def _load(path):
    shape, names, lines = [], set(), []
    for file in _files(path):
        text = file.read_text("utf-8", "replace")
        try:
            tree = ast.parse(text)
        except SyntaxError as error:
            raise ValueError(f"distance reads Python source only; {file} is not valid Python") from error
        shape += _shape(tree)
        names |= _names(tree)
        lines += _lines(text)
    return shape, names, lines


def measure(original, rebuilt, spec=None):
    """spec: names in its interface are public; other words it uses explain a shared name."""
    spec = spec or {}
    allowed = {i.get("name") for i in spec.get("interface", [])}
    words = set(re.findall(r"\w+", json.dumps(spec, ensure_ascii=False).lower()))
    a_shape, a_names, a_lines = _load(original)
    b_shape, b_names, b_lines = _load(rebuilt)
    a_grams, b_grams = _grams(a_shape), _grams(b_shape)
    union = a_grams | b_grams
    expected = set(dir(builtins)) | {"self", "cls"} | allowed
    for kind in (int, float, str, bytes, list, dict, set, tuple):
        expected |= set(dir(kind))
    common = sorted(n for n in a_names & b_names
                    if len(n) > 3 and n not in expected and not keyword.iskeyword(n) and not n.startswith("__"))
    run = _longest_run(a_lines, b_lines)
    return {"shape_similarity": round(len(a_grams & b_grams) / len(union), 3) if union else 0.0,
            "shared_distinctive_names": [n for n in common if n.lower() not in words],
            "shared_names_explained_by_spec": [n for n in common if n.lower() in words],
            "longest_identical_code_run": run,
            "copied_run_found": run >= RUN,
            "note": "shape_similarity compares node-type sequences only; programs doing the same task "
                    "share some shape by necessity. Read it together with the names and the run."}
