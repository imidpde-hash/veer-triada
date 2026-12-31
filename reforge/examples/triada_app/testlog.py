"""Журнал тестов «Триады»: каждый запуск записывается, включая неудачные, и остаётся «открытым» до исправления.

Файлы (всё в artifacts/testlog/):
  journal.jsonl   одна строка JSON на запись, только дописывается, ничего не стирается
  logs/<id>.log   полный вывод запуска (хвост до 1 МБ)
  INDEX.md        сводка: открытые неудачи и все запуски (пересоздаётся командой index)

Запись о запуске: id, время, имя, команда, параметры, код выхода, статус (pass, fail, timeout), коммит и признак
«дерево не чистое», версии, хвост вывода. Неудача закрывается двумя способами: явной записью resolve
(`testlog.py resolve ID... --note "что исправлено"`) или более поздним успешным запуском с тем же именем и параметрами.

Команды (из папки app):
  python testlog.py run ИМЯ [--param k=v ...] [--timeout СЕК] -- команда аргументы...
  python testlog.py add --name ИМЯ --status pass|fail|info --summary "..." [--param k=v ...] [--source ...]
  python testlog.py resolve ID [ID ...] --note "..."
  python testlog.py index
"""

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "artifacts" / "testlog"
JOURNAL = DIR / "journal.jsonl"
LOGS = DIR / "logs"
TAIL_LINES = 60
LOG_LIMIT = 1_000_000

__all__ = ["run", "add", "resolve", "entries", "open_failures", "write_index"]


def _git(*args):
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _new_id():
    return time.strftime("%Y%m%d-%H%M%S") + f"-{time.perf_counter_ns() % 10000:04d}"


def _context():
    return {
        "commit": _git("rev-parse", "--short", "HEAD") or "?",
        "dirty": bool(_git("status", "--porcelain")),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD") or "?",
        "python": platform.python_version(),
        "host": platform.node(),
    }


def _append(entry):
    DIR.mkdir(parents=True, exist_ok=True)
    with JOURNAL.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def entries():
    if not JOURNAL.exists():
        return []
    return [json.loads(line) for line in JOURNAL.read_text(encoding="utf-8").splitlines() if line.strip()]


def _key(e):
    return (e.get("name"), json.dumps(e.get("params", {}), sort_keys=True, ensure_ascii=False))


def open_failures(items=None):
    """Неудачи (fail, timeout), которые ещё не закрыты ни resolve, ни поздним успешным запуском с тем же именем и параметрами."""
    items = items if items is not None else entries()
    resolved = {i for e in items if e.get("type") == "resolve" for i in e["ids"]}
    out = []
    for n, e in enumerate(items):
        if e.get("type") != "run" or e["status"] not in ("fail", "timeout") or e["id"] in resolved:
            continue
        if any(x.get("type") == "run" and x["status"] == "pass" and _key(x) == _key(e) for x in items[n + 1:]):
            continue
        out.append(e)
    return out


def add(name, status, summary, params=None, source="ручная запись", extra=None):
    entry = {"type": "run", "id": _new_id(), "ts": _stamp(), "name": name, "status": status, "summary": summary,
             "params": params or {}, "source": source, **_context(), **(extra or {})}
    _append(entry)
    return entry


def resolve(ids, note):
    entry = {"type": "resolve", "id": _new_id(), "ts": _stamp(), "ids": list(ids), "note": note, **_context()}
    _append(entry)
    return entry


def run(name, cmd, params=None, timeout=None, cwd=None, echo=True):
    """Запускает команду, пишет вывод в logs/<id>.log и запись в журнал. Возвращает (запись, код выхода)."""
    run_id = _new_id()
    LOGS.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    t0, started = time.perf_counter(), _stamp()
    proc = subprocess.Popen(cmd, cwd=cwd or Path(__file__).resolve().parent, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    lines, size, timed_out = [], 0, False
    import threading

    def kill():
        nonlocal timed_out
        timed_out = True
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        else:
            proc.kill()

    timer = threading.Timer(timeout, kill) if timeout else None
    if timer:
        timer.start()
    for line in proc.stdout:
        if echo:
            print(line, end="", flush=True)
        lines.append(line.rstrip("\n"))
        size += len(line)
        while size > LOG_LIMIT and len(lines) > TAIL_LINES:
            size -= len(lines.pop(0)) + 1
    code = proc.wait()
    if timer:
        timer.cancel()
    status = "timeout" if timed_out else "pass" if code == 0 else "fail"
    log_path = LOGS / f"{run_id}.log"
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    entry = {"type": "run", "id": run_id, "ts": started, "name": name, "status": status, "params": params or {},
             "cmd": [str(c) for c in cmd], "exit_code": code, "seconds": round(time.perf_counter() - t0, 1),
             "log": log_path.relative_to(ROOT).as_posix(), "tail": lines[-TAIL_LINES:], "source": "запуск", **_context()}
    _append(entry)
    return entry, code


def write_index():
    items = entries()
    runs = [e for e in items if e.get("type") == "run"]
    opened = open_failures(items)
    counts = {s: sum(1 for e in runs if e["status"] == s) for s in ("pass", "fail", "timeout", "info")}
    lines = ["# Журнал тестов", "",
             "Все запуски записываются, включая неудачные. Неудача остаётся открытой, пока её не закрыла запись resolve "
             "или более поздний успешный запуск с тем же именем и параметрами. Источник правды — `journal.jsonl`.", "",
             f"Записей о запусках: {len(runs)} (успешных {counts['pass']}, неудачных {counts['fail']}, по времени {counts['timeout']}, "
             f"справочных {counts['info']}). Открытых неудач: {len(opened)}.", "",
             "## Открытые неудачи", ""]
    if opened:
        lines += ["| ID | Время | Имя | Статус | Параметры | Итог |", "|---|---|---|---|---|---|"]
        for e in opened:
            lines.append(f"| `{e['id']}` | {e['ts']} | {e['name']} | {e['status']} | {_params(e)} | {_cell(e)} |")
    else:
        lines.append("Нет.")
    resolves = [e for e in items if e.get("type") == "resolve"]
    if resolves:
        lines += ["", "## Закрытия", "", "| Время | Закрыты | Что исправлено |", "|---|---|---|"]
        lines += [f"| {e['ts']} | {', '.join('`' + i + '`' for i in e['ids'])} | {e['note']} |" for e in resolves]
    lines += ["", "## Все запуски", "", "| ID | Время | Имя | Статус | Коммит | Параметры | Итог |", "|---|---|---|---|---|---|---|"]
    for e in runs:
        commit = e["commit"] + ("*" if e.get("dirty") else "")
        lines.append(f"| `{e['id']}` | {e['ts']} | {e['name']} | {e['status']} | {commit} | {_params(e)} | {_cell(e)} |")
    lines += ["", "`*` у коммита — дерево на момент запуска содержало несохранённые изменения."]
    (DIR / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def _params(e):
    return ", ".join(f"{k}={v}" for k, v in e.get("params", {}).items()) or "—"


def _cell(e):
    text = e.get("summary") or (f"код {e.get('exit_code')}, {e.get('seconds')} с" + (f"; {e['tail'][-1]}" if e.get("tail") else ""))
    return text.replace("|", "/").replace("\n", " ")[:220]


def _params_arg(items):
    out = {}
    for item in items or []:
        k, _, v = item.partition("=")
        out[k] = v
    return out


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("name")
    p.add_argument("--param", action="append")
    p.add_argument("--timeout", type=float)
    p = sub.add_parser("add")
    p.add_argument("--name", required=True)
    p.add_argument("--status", required=True, choices=("pass", "fail", "timeout", "info"))
    p.add_argument("--summary", required=True)
    p.add_argument("--param", action="append")
    p.add_argument("--source", default="ручная запись")
    p = sub.add_parser("resolve")
    p.add_argument("ids", nargs="+")
    p.add_argument("--note", required=True)
    sub.add_parser("index")
    argv = sys.argv[1:] if argv is None else list(argv)
    command = []
    if "--" in argv:  # всё после первого «--» — запускаемая команда, argparse её не разбирает
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1:]
    args = parser.parse_args(argv)
    if args.cmd == "run":
        if not command:
            parser.error("после -- нужна команда")
        entry, code = run(args.name, command, _params_arg(args.param), args.timeout)
        write_index()
        print(f"\n[журнал] {entry['id']} {entry['status']} ({entry['seconds']} с)", flush=True)
        return code
    if args.cmd == "add":
        entry = add(args.name, args.status, args.summary, _params_arg(args.param), args.source)
        print(entry["id"])
    elif args.cmd == "resolve":
        resolve(args.ids, args.note)
    write_index()
    return 0


if __name__ == "__main__":
    sys.exit(main())
