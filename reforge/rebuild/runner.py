"""Runs units of the original program inside the offline container: JSON line in, JSON line out.

A worker process does the calculating, so that a case over 5 seconds can be stopped whatever it is doing.
Such a case is marked as skipped and the next one goes to a new worker.
"""
import importlib
import json
import math
import os
import select
import signal
import sys
import time

sys.path.insert(0, "/app")
sys.set_int_max_str_digits(0)


def plain(value):
    """Tuples and sets become lists; a value JSON cannot carry is refused loudly, not guessed."""
    if isinstance(value, (set, frozenset)):
        return sorted(plain(v) for v in value)
    if isinstance(value, (list, tuple, bytes, bytearray)):
        return [plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if value is None or isinstance(value, (bool, int, str)) or isinstance(value, float) and math.isfinite(value):
        return value
    raise SystemExit(f"answer of type {type(value).__name__} cannot be compared")


def load(unit):
    thing = importlib.import_module(unit["module"])
    owner, _, name = unit["name"].rpartition(".")
    if not owner:
        return getattr(thing, name)
    cls, count = getattr(thing, owner), unit["init"]
    if isinstance(cls.__dict__[name], staticmethod):
        return getattr(cls, name)
    made = {}

    def call(*args):
        key = repr(args[:count])
        if key not in made:
            if len(made) > 64:
                made.clear()
            made[key] = cls(*args[:count])
        found = getattr(made[key], name)
        return found if isinstance(cls.__dict__[name], property) else found(*args[count:])
    return call


units = {}
for key, unit in json.loads(sys.argv[1]).items():
    try:
        units[key] = load(unit)
    except Exception as error:
        raise SystemExit(f"cannot load {key} ({unit['module']}.{unit['name']}): {type(error).__name__}: {error}")
budget = float(sys.argv[2])


def work(asked, answers):
    for line in asked:
        case = json.loads(line)
        try:
            answer = {"value": plain(units[case["unit"]](*case["args"]))}
        except Exception:
            answer = {"error": True}
        answers.write(json.dumps(answer) + "\n")
        answers.flush()


def start():
    """A copy of this process with the program already loaded. Returns its id and both pipes."""
    sys.stdout.flush()
    (ask_out, ask_in), (answer_out, answer_in) = os.pipe(), os.pipe()
    pid = os.fork()
    if pid:
        os.close(ask_out), os.close(answer_in)
        return pid, ask_in, answer_out
    try:
        os.close(ask_in), os.close(answer_out)
        work(os.fdopen(ask_out, encoding="utf-8"), os.fdopen(answer_in, "w", encoding="utf-8"))
    except BaseException as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr, flush=True)
    finally:
        os._exit(1)


def stop(worker):
    pid, *pipes = worker
    os.kill(pid, signal.SIGKILL)
    os.waitpid(pid, 0)
    for pipe in pipes:
        os.close(pipe)


def ask(worker, line, seconds):
    """The answer line, or None when it takes too long."""
    _, ask_in, answer_out = worker
    end, found = time.monotonic() + seconds, b""
    data = line.encode()
    while data:
        data = data[os.write(ask_in, data):]
    while not found.endswith(b"\n"):
        if not select.select([answer_out], [], [], max(0, end - time.monotonic()))[0]:
            return None
        part = os.read(answer_out, 1 << 16)
        if not part:
            raise SystemExit(f"the program stopped at: {line[:300]}")
        found += part
    return found.decode()


end, worker = time.monotonic() + budget, start()
for line in sys.stdin:
    if time.monotonic() > end:
        print('{"skipped": "time ran out"}')
        continue
    answer = ask(worker, line, 5)
    if answer is None:
        stop(worker)
        worker = start()
        answer = '{"skipped": "over 5 seconds"}\n'
    sys.stdout.write(answer)
stop(worker)
