"""Take a file or folder apart into "molecules": files, hashes, functions, types, names, imports.

Python is parsed exactly. Other languages are read with patterns, which can miss unusual code.

Static only: nothing in the target is imported or executed.
"""
import ast
import hashlib
import os
import re
from pathlib import Path

from .binary import detect

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "objects", "dist", "target"}
# Never opened, only listed as skipped.
SECRET = re.compile(r"(^\.env)|\.env\.|secret|credential|password|\.pem$|\.key$|\.pfx$|переменных среды", re.I)
MAX_BYTES = 2_000_000
LANG = {".py": "python", ".rs": "rust", ".c": "c", ".cpp": "cpp", ".h": "c", ".js": "javascript",
        ".ts": "typescript", ".tsx": "typescript", ".v": "verilog", ".sv": "verilog", ".md": "text",
        ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript", ".hpp": "cpp", ".cc": "cpp",
        ".go": "go", ".java": "java", ".cs": "csharp", ".kt": "kotlin", ".swift": "swift"}
_C = r"^[ \t]*(?:[\w:<>,\[\]*&~]+[ \t*&]+)+(\w+)[ \t]*\([^;{}]*\)[^;{}()]*\{"
_JS = (r"\bfunction\s*\*?\s*(\w+)|\b(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:function\b|\([^()]*\)"
       r"\s*(?::\s*[\w<>\[\]| ]+)?=>|\w+\s*=>)")
FUNCTIONS = {"rust": r"\bfn\s+(\w+)", "go": r"\bfunc\s+(?:\([^)]*\)\s*)?(\w+)", "kotlin": r"\bfun\s+(?:<[^>]*>\s*)?(\w+)",
             "swift": r"\bfunc\s+(\w+)", "verilog": r"\b(?:function|task)\b[^;(]*?(\w+)\s*[;(]",
             "javascript": _JS, "typescript": _JS, "c": _C, "cpp": _C, "java": _C, "csharp": _C}
TYPES = r"\b(?:struct|enum|trait|union|class|interface|module|object|protocol)\s+(\w+)"
NOT_FUNCTIONS = {"if", "for", "while", "switch", "catch", "return", "else", "do", "using", "lock", "foreach"}


def _pattern_atoms(text, language):
    code = re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`',
                  lambda m: "\n" * m.group().count("\n") or " ", text, flags=re.S)

    def find(pattern):
        return [{"name": name, "line": code.count("\n", 0, m.start()) + 1}
                for m in re.finditer(pattern, code, re.M)
                if (name := next(filter(None, m.groups()), None)) and name not in NOT_FUNCTIONS]
    return {"functions": find(FUNCTIONS[language]), "classes": find(TYPES), "imports": [],
            "identifiers": sorted(set(re.findall(r"[A-Za-z_]\w{3,}", code))), "method": "patterns"}


def _python_atoms(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError) as error:
        return {"parse_error": str(error), "identifiers": sorted(set(re.findall(r"[A-Za-z_]\w{3,}", text)))}
    functions, classes, imports, names = [], [], [], set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = [a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs]
            functions.append({"name": node.name, "args": args, "line": node.lineno})
            names.update(args)
        elif isinstance(node, ast.ClassDef):
            classes.append({"name": node.name, "line": node.lineno})
        elif isinstance(node, ast.Import):
            imports += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = "." * node.level + (node.module or "")
            imports.append(base)
            if not node.module:
                imports += [base + a.name for a in node.names]
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
    names.update(f["name"] for f in functions)
    names.update(c["name"] for c in classes)
    return {"functions": functions, "classes": classes, "imports": sorted(set(imports)),
            "identifiers": sorted(names)}


def decompose(root):
    root = Path(root).resolve()
    if not root.exists():
        raise FileNotFoundError(str(root))
    files, skipped = [], []
    base = root if root.is_dir() else root.parent
    walk = os.walk(root, followlinks=False) if root.is_dir() else [(str(base), [], [root.name])]
    for current, dirs, names in walk:
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not SECRET.search(d))
        for name in sorted(names):
            path = Path(current) / name
            rel = path.relative_to(base).as_posix()
            if SECRET.search(name):
                skipped.append({"path": rel, "why": "possible secret, not opened"})
                continue
            if path.is_symlink() or not path.is_file():
                skipped.append({"path": rel, "why": "link or special file"})
                continue
            with open(path, "rb") as handle:
                kind = detect(handle.read(16))
                handle.seek(0)
                sha = hashlib.file_digest(handle, "sha256").hexdigest()
            item = {"path": rel, "bytes": path.stat().st_size, "sha256": sha,
                    "language": "binary" if kind else LANG.get(path.suffix.lower(), "other")}
            if kind:
                item["format"] = kind
            elif item["bytes"] > MAX_BYTES:
                item["not_parsed"] = "over 2 MB"
            elif item["language"] == "python":
                item.update(_python_atoms(path.read_bytes().decode("utf-8", "replace")))
            elif item["language"] in FUNCTIONS:
                item.update(_pattern_atoms(path.read_bytes().decode("utf-8", "replace"), item["language"]))
            files.append(item)
    return {"root": root.name, "files": files, "skipped": skipped}


def module_edges(atoms):
    """(importer, imported) pairs between Python files of the same target."""
    modules = {f["path"][:-3].replace("/", "."): f for f in atoms["files"] if f["language"] == "python"}
    edges = set()
    for name, item in modules.items():
        package = name.split(".")[:-1]
        for imp in item.get("imports", []):
            level = len(imp) - len(imp.lstrip("."))
            tail = imp.lstrip(".")
            wanted = ".".join(package[: len(package) - level + 1] + ([tail] if tail else [])) if level else imp
            for other in modules:
                if other != name and (other == wanted or (not level and other.endswith("." + wanted))):
                    edges.add((name, other))
    return sorted(edges)
