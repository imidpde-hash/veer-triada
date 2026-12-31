"""Checks the repository itself: checksums, links, private data. No packages needed.

Run from anywhere:  python tools/check_repo.py
"""
import csv
import hashlib
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
IGNORED = {".git", ".venv", ".cache", "__pycache__", "target", "node_modules", "obj_dir"}
PRIVATE = re.compile(rb"(?i)[a-z]:[\\/]{1,2}(?:users|ai|privat)[\\/]|/c/ai/|desktop-[a-z0-9]{7}|100\.93\.\d+\.\d+|"
                     rb"-----BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9_-]{30,}|id_ed25519_\w+")
MAIL = re.compile(rb"(?<![\w.%+-])[\w.+-]+@(?:gmail|gmx|outlook|yahoo|icloud|proton\w*|web)\.\w{2,}", re.I)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tracked():
    """Files that belong to the repository; without git every file that is not a build product."""
    done = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-co", "--exclude-standard", "-z"], capture_output=True)
    if done.returncode == 0 and done.stdout:
        return [ROOT / name for name in done.stdout.decode().split("\0") if name]
    return [p for p in ROOT.rglob("*") if p.is_file() and not IGNORED & set(p.relative_to(ROOT).parts)]


def provenance():
    with open(ROOT / "docs" / "provenance.csv", encoding="utf-8", newline="") as table:
        rows = list(csv.DictReader(table))
    bad = [r["path"] for r in rows if not (ROOT / r["path"]).is_file() or sha(ROOT / r["path"]) != r["sha256_here"]]
    same = sum(r["state"] == "same" for r in rows)
    print(f"provenance: {len(rows)} files, {same} identical to the original, {len(rows) - same} cleaned")
    return bad


def stamped():
    """Files of the time-stamped first version that still have exactly the same content."""
    hashes = (ROOT / "evidence" / "timestamps" / "HASHES.sha256").read_text("utf-8")
    manifest = ROOT / "evidence" / "timestamps" / "MANIFEST.sha256"
    if sha(manifest) not in hashes:
        return ["MANIFEST.sha256 is not the stamped one"]
    same = 0
    for line in manifest.read_text("utf-8").splitlines():
        value, name = line.split(" *", 1)
        path = ROOT / "triada" / name
        same += path.is_file() and value in (sha(path), hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest())
    print(f"time stamp: {same} files of triada/ unchanged since 2026-10-29")
    return [] if same >= 14 else [f"only {same} stamped files unchanged"]


def verilog():
    bad = []
    for listing in (ROOT / "triada" / "artifacts" / "rtl").rglob("SHA256SUMS"):
        for line in listing.read_text("utf-8").splitlines():
            value, name = line.split(maxsplit=1)
            if sha(listing.parent / name.lstrip("*")) != value:
                bad.append(name)
    return bad


def links(files):
    bad = []
    for path in files:
        if path.suffix != ".md" or "out" in path.relative_to(ROOT).parts:
            continue
        for target in re.findall(r"\]\(([^)\s]+)\)", path.read_text("utf-8")):
            target = unquote(target.split("#")[0])
            if target and not re.match(r"[a-z]+:", target) and not (path.parent / target).exists():
                bad.append(f"{path.relative_to(ROOT)} -> {target}")
    return bad


def private(files):
    own = Path(__file__).resolve()
    return [str(p.relative_to(ROOT)) for p in files if p.resolve() != own and p.is_file()
            and (PRIVATE.search(p.read_bytes()) or MAIL.search(p.read_bytes()))]


def main():
    files, failed = tracked(), False
    for name, bad in (("provenance", provenance()), ("time stamp", stamped()), ("Verilog checksums", verilog()),
                      ("links", links(files)), ("private data", private(files))):
        print(f"{'FAIL' if bad else 'ok  '} {name}" + "".join(f"\n       {b}" for b in bad[:40]))
        failed |= bool(bad)
    return failed


if __name__ == "__main__":
    sys.exit(main())
