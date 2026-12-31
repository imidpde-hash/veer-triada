"""Формальная проверка центра сверки (задача 005): выпущенный артефакт artifacts/rtl/center_check32.v
против определения из модели Ф0 (lpd.Engine.center_check), для всех входов.

Целиком SAT не укладывается (умножитель 32×32, Ф1). Здесь две проверки по одному и тому же артефакту:

1. Источники. Провода вычетов ra_m, rs_m, rn_m (m = 65535, 65537, 131071) выводятся наружу (`expose`)
   с сохранением логики. Доказывается ra_m = answer mod m, rs_m = spf mod m, rn_m = n mod m.
2. Потребители. Разрез `expose -cut` по тем же проводам: потребители получают свободные входы «имя.i»
   (Yosys при этом отбрасывает логику-источник — поэтому источники проверяются в шаге 1). Доказывается
   channel_ok[k] = ((ra.i · rs.i) mod m = rn.i), binary_ok = (answer · spf = n), ok = binary_ok и все каналы.
   Умножение в схеме и в спецификации — один оператор Yosys на одних входах; после `opt -full` ячейки
   склеиваются, и умножитель уходит из задачи SAT.

Склейка: подставив (1) во входы (2), получаем дословно Engine.center_check. Канал 2^16: вычет — младшие
16 бит; провода ra/rs/rn_65536 в артефакте — другие имена тех же бит входов, их не режем (иначе разрез
перерезал бы и входы двоичного умножителя — первая попытка 2026-10-31 так и опровергла binary_ok).

Запуск из app: python -m triada_rtl.center_proof. Отчёт: artifacts/center-proof-report.md.
"""

import shutil
import sys
import time

from .formal import _ports_json, _run
from .toolchain import BUILD, ROOT, run_yosys

ARTIFACT = ROOT / "artifacts" / "rtl" / "center_check32.v"
REPORT = ROOT / "artifacts" / "center-proof-report.md"
MODULI = (65535, 65536, 65537, 131071)
NAME = "center_check32"
CUT = [f"w:{k}_{m}" for k in ("ra", "rs", "rn") for m in (65535, 65537, 131071)]
PROD_WIDTH = {65535: 32, 65537: 34, 131071: 34}


def esc(name):
    """Имя порта Verilog: с точкой — экранированный идентификатор (обратная косая и пробел в конце)."""
    return f"\\{name} " if "." in name else name


def variant(cut_wires: bool, stem: str):
    """Модуль с выведенными проводами вычетов: без разреза (источники) или с разрезом (потребители). -> порты."""
    BUILD.mkdir(exist_ok=True)
    shutil.copyfile(ARTIFACT, BUILD / "cc_artifact.v")
    run_yosys(f"read_verilog /work/cc_artifact.v; hierarchy -check -top {NAME}; proc; "
              f"expose {'-cut ' if cut_wires else ''}{' '.join(CUT)}; opt_clean; check -assert; "
              f"write_verilog -noattr /work/{stem}.v; write_json /work/{stem}.json")
    return _ports_json(BUILD / f"{stem}.json", NAME)


def _header(ports):
    decl = [f"{'input' if d == 'input' else 'output'} [{w - 1}:0] {esc(p)}" for p, (d, w) in ports.items()]
    return [f"module spec({', '.join(decl)});"]


def spec_drivers(ports, wrong=None):
    """Источники: ra_m = answer mod m, rs_m = spf mod m, rn_m = n mod m. Прочие выходы здесь не проверяются."""
    lines = _header(ports)
    src = {"ra": "answer", "rs": "spf", "rn": "n"}
    for p, (d, w) in ports.items():
        if d != "output":
            continue
        kind, _, m = p.partition("_")
        if kind in src and m.isdigit():
            mm = int(m) + (1 if wrong == ("res", int(m)) else 0)
            lines.append(f"  assign {p} = {src[kind]} % 32'd{mm};")
        else:
            lines.append(f"  assign {p} = 0;")
    return "\n".join(lines + ["endmodule"]) + "\n"


def spec_consumers(ports, wrong=None):
    """Потребители: каналы по определению Ф0 от вычетов-входов «.i»; двоичный путь; ok."""
    lines = _header(ports)
    for k, m in enumerate(MODULI):
        if m == 65536:
            lines.append(f"  wire [31:0] p{m} = answer[15:0] * spf[15:0];")
            rn = "(n % 32'd65536)"
        else:
            lines.append(f"  wire [{PROD_WIDTH[m] - 1}:0] p{m} = {esc(f'ra_{m}.i')} * {esc(f'rs_{m}.i')};")
            rn = esc(f"rn_{m}.i")
        mm = m + (2 if wrong == ("chan", m) else 0)
        lines.append(f"  assign channel_ok[{k}] = (p{m} % 34'd{mm}) == {rn};")
    lines.append("  wire [63:0] full = answer * spf;")
    lines.append("  assign binary_ok = full == " + ("(n + 32'd1);" if wrong == ("bin", 0) else "n;"))
    lines.append("  assign ok = binary_ok & (&channel_ok);")
    for p, (d, w) in ports.items():
        if d == "output" and p not in ("channel_ok", "binary_ok", "ok"):
            lines.append(f"  assign {p} = 0;")
    return "\n".join(lines + ["endmodule"]) + "\n"


def prove(stem, spec_text, ports, only, timeout_s, label):
    """Miter схема против спецификации; перед SAT — `opt -full` (склейка одинаковых ячеек, в том числе умножителей)."""
    (BUILD / f"{stem}.{label}.spec.v").write_text(spec_text, encoding="utf-8", newline="\n")
    pairs = []
    for p, (d, w) in ports.items():
        if d != "output" or p not in only:
            continue
        if p == "channel_ok":
            pairs += [(f"gold_{p}[{i}]", f"gate_{p}[{i}]") for i in range(w)]
        else:
            pairs.append((f"gold_{p}", f"gate_{p}"))
    script = [f"read_verilog /work/{stem}.{label}.spec.v", f"read_verilog /work/{stem}.v", "proc", "opt_clean",
              f"miter -equiv -flatten -make_outputs spec {NAME} miter", "hierarchy -top miter", "opt -full",
              *(f"sat -verify -prove {a} {b} -show-inputs miter" for a, b in pairs)]
    return _run(script, len(pairs), timeout_s, f"{stem}.{label}.log")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.perf_counter()
    drv = variant(False, "cc_drv")
    use = variant(True, "cc_use")
    residues = [p for p, (d, _) in drv.items() if d == "output" and p.split("_")[0] in ("ra", "rs", "rn")]
    outs = ["binary_ok", "channel_ok", "ok"]
    runs = [
        ("1. источники: вычеты = x mod m", "cc_drv", spec_drivers(drv), drv, residues, "proved"),
        ("2. потребители: каналы, двоичный путь, ok", "cc_use", spec_consumers(use), use, outs, "proved"),
        ("контроль: вычет answer mod 65536 вместо 65535", "cc_drv", spec_drivers(drv, ("res", 65535)), drv, residues, "fail"),
        ("контроль: канал 65537 по модулю 65539", "cc_use", spec_consumers(use, ("chan", 65537)), use, outs, "fail"),
        ("контроль: двоичный путь answer·spf = n + 1", "cc_use", spec_consumers(use, ("bin", 0)), use, outs, "fail"),
    ]
    rows = []
    for i, (label, stem, text, ports, only, want) in enumerate(runs):
        r = prove(stem, text, ports, only, 3600, f"r{i}")
        rows.append((label, r, want))
        print(f"{r['status']:8s} {label}: задач {r['proofs']}, {r['seconds']:.1f} с {r.get('detail', '')[:160]}", flush=True)
    proved = all(r["status"] == "proved" for _, r, want in rows if want == "proved")
    controls_ok = all(r["status"] == "fail" for _, r, want in rows if want == "fail")
    lines = ["# Формальная проверка центра сверки (задача 005)", "",
             f"- Дата: {time.strftime('%Y-%m-%d %H:%M')}, время {time.perf_counter() - t0:.0f} с",
             "- Объект: выпущенный артефакт `artifacts/rtl/center_check32.v` (SHA-256 — `artifacts/rtl/SHA256SUMS`).",
             "- Метод: (1) провода вычетов выведены наружу с сохранением логики — доказано «вычет = x mod m»; "
             "(2) разрез по ним — доказано, что каналы, двоичный путь и ok равны определению Ф0 от вычетов-входов. "
             "Умножение — один оператор на одних входах, `opt -full` склеивает ячейки. Подстановка (1) в (2) — дословно Engine.center_check.",
             "- Канал 2^16: вычет — младшие 16 бит входа (определение двоичной записи).", "",
             "| Прогон | Ожидалось | Исход | Задач | Секунды | Пояснение |", "|---|---|---|---|---|---|"]
    for label, r, want in rows:
        lines.append(f"| {label} | {want} | {r['status']} | {r['proofs']} | {r['seconds']:.1f} | {r.get('detail', '')[:200].replace('|', '/')} |")
    lines += ["", f"Итог: артефакт против определения — {'доказано' if proved else 'НЕ доказано'}; контроли опровергнуты: {'да' if controls_ok else 'НЕТ'}.",
              "", "Не покрыто здесь: реализация умножения в нетлистах после синтеза (вентили, iCE40) — отдельный шаг."]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Отчёт: {REPORT}")
    return 0 if proved and controls_ok else 1


if __name__ == "__main__":
    sys.exit(main())
