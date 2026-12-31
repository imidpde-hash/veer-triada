"""Запуск Yosys (сборка YoWASP) в песочнице проекта.

Yosys видит только папку build (как /work). Кэш скомпилированного Yosys и
временные файлы лежат в .cache проекта, а не в AppData.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

__all__ = ["ROOT", "BUILD", "CACHE", "yosys_executable", "run_yosys", "run_yosys_args", "run_yosys_raw"]

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"
CACHE = ROOT / ".cache"


def yosys_executable() -> Path:
    exe = Path(sys.executable).with_name("yowasp-yosys.exe")
    if not exe.exists():
        raise FileNotFoundError(f"нет {exe}: запускайте из окружения .venv проекта")
    return exe


def _kill_tree(proc: subprocess.Popen) -> None:
    """yowasp-yosys.exe запускает дочерний python: при остановке гасим всё дерево."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.kill()


def run_yosys(script: str, timeout: int = 3600) -> str:
    return run_yosys_args(["-q", "-p", script], timeout)


def run_yosys_args(args: list, timeout: int = 3600) -> str:
    code, out, err = run_yosys_raw(args, timeout)
    if code != 0:
        raise RuntimeError(f"Yosys завершился с кодом {code}: {err.strip()[-2000:]}")
    return out


def run_yosys_raw(args: list, timeout: int = 3600) -> tuple:
    """(код выхода, stdout, stderr); TimeoutError, если Yosys не уложился."""
    BUILD.mkdir(exist_ok=True)
    for path in (CACHE / "yowasp", CACHE / "tmp"):
        path.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="run_", dir=CACHE / "tmp"))  # свой каталог на запуск: параллельные запуски не мешают
    env = dict(
        os.environ,
        YOWASP_CACHE_DIR=str(CACHE / "yowasp"),
        TMP=str(tmp),
        TEMP=str(tmp),
        YOWASP_MOUNT="/work=.",
    )
    proc = subprocess.Popen(
        [str(yosys_executable()), *args],
        cwd=BUILD, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace",
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        proc.communicate()
        raise TimeoutError(f"Yosys не уложился в {timeout} с: {' '.join(args)[:200]}") from None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return proc.returncode, out, err
