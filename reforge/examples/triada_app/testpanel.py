"""Пульт тестов «Триады»: локальная страница, которая запускает проверки из папки app и показывает журнал.

Запуск из папки app, окружением .venv проекта:
    python testpanel.py
Открыть http://127.0.0.1:8765/. Слушает только 127.0.0.1.

Со страницы передаётся только имя задачи. Команды фиксированы в JOBS, поэтому пульт не выполняет ничего,
кроме перечисленных проверок. Одновременно идёт одна задача.
"""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import testlog

APP = Path(__file__).resolve().parent
PY = sys.executable
EMU = APP.parent / "emulator"
PORT = 8765
TAIL_LINES = 400

JOBS = {
    "f0_unit": ("Ф0: быстрые тесты", "около 1 с", [PY, "-m", "unittest", "discover", "-s", "tests", "-v"]),
    "f0_verify": ("Ф0: полная проверка", "около 20 с", [PY, "-m", "triada.verify"]),
    "f1_unit": ("Ф1: быстрые тесты схемы и ядра", "около 40 с", [PY, "-m", "unittest", "discover", "-s", "tests_rtl"]),
    "core_verify": ("Ядро: сверка с моделью и синтез", "около 7 мин", [PY, "-m", "triada_rtl.core_verify"]),
    "f1_verify": ("Ф1: полный прогон схемы", "около 16 мин", [PY, "-m", "triada_rtl.verify"]),
    "sieve_proof": ("Сито: формальная проверка по звеньям", "очень долго, часы", [PY, "-m", "triada_rtl.sieve_proof"]),
    "sieve_exhaustive": ("Сито: полный перебор 11 звеньев", "около 30 мин", [PY, "-m", "triada_rtl.exhaustive"]),
    "f0_laws": ("Наука: законы алгебры и истина по построению", "около 3 с", [PY, "-m", "unittest", "tests.test_laws", "-v"]),
    "mr_exhaustive": ("Наука: основания Миллера — Рабина, все n < 2^32", "около 25 мин",
                      ["node", str(APP / "science" / "mr_exhaustive.mjs"), "4294967296", "3",
                       str(APP.parent / "artifacts" / "testlog" / "science" / "mr_exhaustive.json")]),
    "pcb_sweep": ("Плата: свип 23 040 точек, копия emulator/", "около 2 мин", [PY, "pcb_sweep.py"]),
    "emulator_tests": ("Плата: тесты эмулятора против эталона Ф0", "около 3 с",
                       ["node", str(EMU / "node_modules" / "tsx" / "dist" / "cli.mjs"), "--test",
                        str(EMU / "src" / "engine" / "triadaRtlEngine.test.ts"), str(EMU / "src" / "engine" / "phi0.test.ts")]),
}

STATE = {"job": None, "running": False, "code": None, "lines": [], "proc": None}
LOCK = threading.Lock()


def _kill(proc):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.kill()


def _pump(job_id, cmd):
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen(cmd, cwd=APP, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")
    with LOCK:
        STATE["proc"] = proc
    for line in proc.stdout:
        with LOCK:
            STATE["lines"].append(line.rstrip("\n"))
            del STATE["lines"][:-5000]
    code = proc.wait()
    with LOCK:
        STATE["running"] = False
        STATE["code"] = code
        STATE["proc"] = None
        STATE["lines"].append(f"--- конец: код выхода {code}")


def start(job_id):
    if job_id not in JOBS:
        return False, "нет такой задачи"
    with LOCK:
        if STATE["running"]:
            return False, "уже идёт задача " + str(STATE["job"])
        STATE.update(job=job_id, running=True, code=None, lines=[f"--- запуск: {JOBS[job_id][0]}"])
    # через журнал: запуск записывается в artifacts/testlog, в том числе неудачный
    cmd = [PY, "testlog.py", "run", job_id, "--", *JOBS[job_id][2]]
    threading.Thread(target=_pump, args=(job_id, cmd), daemon=True).start()
    return True, ""


def cancel():
    with LOCK:
        proc = STATE["proc"]
    if proc is None:
        return False
    _kill(proc)
    testlog.add(str(STATE["job"]), "info", "остановлено вручную из пульта, результат не получен", source="пульт")
    return True


def snapshot():
    with LOCK:
        return {
            "jobs": [{"id": k, "title": v[0], "estimate": v[1]} for k, v in JOBS.items()],
            "job": STATE["job"],
            "running": STATE["running"],
            "code": STATE["code"],
            "log": "\n".join(STATE["lines"][-TAIL_LINES:]),
        }


PAGE = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><title>Триада: пульт тестов</title>
<style>
 body{font-family:Segoe UI,Arial,sans-serif;background:#0b1410;color:#cfe9d8;margin:0;padding:20px}
 h1{font-size:20px;margin:0 0 4px} .sub{color:#7aa58a;font-size:13px;margin-bottom:16px}
 .jobs{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:10px;margin-bottom:16px}
 button{background:#133022;color:#cfe9d8;border:1px solid #2c7a52;border-radius:6px;padding:10px;text-align:left;cursor:pointer;font-size:14px}
 button:hover:not(:disabled){background:#1b4430} button:disabled{opacity:.4;cursor:default}
 .est{display:block;color:#7aa58a;font-size:12px;margin-top:4px}
 #bar{margin-bottom:8px;font-size:14px} #cancel{background:#3a1a1a;border-color:#8a3a3a;padding:6px 12px;margin-left:12px}
 pre{background:#060c09;border:1px solid #1f3a2c;border-radius:6px;padding:12px;height:60vh;overflow:auto;font-size:12px;white-space:pre-wrap}
 .ok{color:#6fd392} .bad{color:#ff7b7b}
</style></head><body>
<h1>Триада: пульт тестов</h1>
<div class="sub">Запускает проверки из папки app. Одна задача за раз. Отчёты пишутся в artifacts/.</div>
<div class="jobs" id="jobs"></div>
<div id="bar"></div>
<pre id="log"></pre>
<script>
let last = null;
async function api(path, method){ const r = await fetch(path, {method: method||'GET'}); return r.json(); }
async function run(id){ await api('/api/run?job='+encodeURIComponent(id), 'POST'); refresh(); }
async function cancel(){ await api('/api/cancel', 'POST'); refresh(); }
function render(s){
  const jobs = document.getElementById('jobs');
  if(!jobs.childElementCount){
    for(const j of s.jobs){
      const b = document.createElement('button'); b.dataset.id = j.id;
      b.innerHTML = j.title + '<span class="est">' + j.estimate + '</span>';
      b.onclick = () => run(j.id); jobs.appendChild(b);
    }
  }
  for(const b of jobs.children) b.disabled = s.running;
  const bar = document.getElementById('bar');
  if(s.running){ bar.innerHTML = 'Идёт: ' + s.job + ' <button id="cancel" onclick="cancel()">Остановить</button>'; }
  else if(s.code === null){ bar.textContent = 'Выберите проверку.'; }
  else { bar.innerHTML = (s.code === 0 ? '<span class="ok">Готово, код выхода 0</span>' : '<span class="bad">Завершено с кодом ' + s.code + '</span>'); }
  const log = document.getElementById('log');
  const atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
  log.textContent = s.log;
  if(atBottom) log.scrollTop = log.scrollHeight;
}
async function refresh(){ const s = await api('/api/state'); render(s); last = s; }
refresh(); setInterval(refresh, 1000);
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif url.path == "/api/state":
            self._json(snapshot())
        else:
            self._json({"error": "нет такого адреса"}, 404)

    def do_POST(self):
        url = urlparse(self.path)
        if url.path == "/api/run":
            job = parse_qs(url.query).get("job", [""])[0]
            ok, why = start(job)
            self._json({"ok": ok, "why": why}, 200 if ok else 409)
        elif url.path == "/api/cancel":
            self._json({"ok": cancel()})
        else:
            self._json({"error": "нет такого адреса"}, 404)

    def log_message(self, fmt, *args):
        return  # страница опрашивает состояние раз в секунду: журнал HTTP не нужен


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Пульт тестов: http://127.0.0.1:{PORT}/  (Ctrl+C — выход)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        cancel()
        server.server_close()


if __name__ == "__main__":
    main()
