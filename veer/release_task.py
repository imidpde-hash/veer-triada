"""Stage, test, archive, restore and promote a local release. No network access."""

import json
import zipfile
from datetime import datetime

from test_task import ROOT, sha, test_task, verify_files
from veer import VERSION


def release_task():
    if ROOT.parent.name != "tasks" or ROOT.name != "veer":
        raise RuntimeError("Run from the tasks/veer working copy")
    project = ROOT.parent.parent.resolve()
    releases = project / "release"
    releases.mkdir(exist_ok=True)
    if releases.resolve().parent != project or releases.is_symlink():
        raise RuntimeError("Unexpected release directory")
    current = releases / "veer"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    stage = releases / ("stage-" + stamp)
    backup = releases / ("previous-" + stamp)
    archive = releases / ("veer-" + VERSION + "-" + stamp + ".zip")
    for path in (current, stage, backup, archive):
        if path.resolve().parent != releases or path.is_symlink() or path.resolve() != path:
            raise RuntimeError(f"Invalid target: {path}")
    if (project / "veer_mini.py").read_bytes() != (ROOT / "veer_mini.py").read_bytes():
        raise RuntimeError("The source reference differs from the original")
    test_task(ROOT, full=True)
    package = {}
    for folder in ("veer", "web", "reports", "examples", "review"):
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                if not path.resolve().is_relative_to(ROOT) or path.is_symlink():
                    raise RuntimeError("Unexpected package input")
                package[path.relative_to(ROOT).as_posix()] = path
    for path in ROOT.iterdir():
        if path.is_file() and (
            path.suffix in (".py", ".md", ".cmd", ".mmd", ".yaml")
            or path.name in (".dockerignore", "Dockerfile")
        ):
            package[path.name] = path
    sums = {name: sha(path) for name, path in sorted(package.items())}
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name in sums:
            z.write(package[name], name)
        z.writestr("SHA256SUMS.json", json.dumps(sums, indent=2, sort_keys=True))
    stage.mkdir()
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None or not all(
            (stage / n).resolve().is_relative_to(stage) for n in z.namelist()
        ):
            raise RuntimeError("Invalid archive")
        z.extractall(stage)
    test_task(stage)
    if current.exists():
        if not (current / "SHA256SUMS.json").exists():
            raise RuntimeError("The existing folder does not look like a VEER release")
        current.rename(backup)
    try:
        stage.rename(current)
        test_task(current)
    except Exception:
        if current.exists():
            current.rename(stage)
        if backup.exists():
            backup.rename(current)
        raise
    verify_files(current)
    archive.with_suffix(".sha256").write_text(f"{sha(archive)}  {archive.name}\n", encoding="ascii")
    print(f"release_task PASSED | {current}\nArchive {archive}\nSHA-256 {sha(archive)}")


if __name__ == "__main__":
    release_task()
