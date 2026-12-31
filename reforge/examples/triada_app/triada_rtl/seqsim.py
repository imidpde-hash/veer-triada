"""Симуляция схемы с триггерами после синтеза (JSON-нетлист Yosys), такт за тактом.

Схема режется по триггерам: выход Q каждого триггера — источник для вентилей,
вход D (с разрешением и сбросом) — следующее состояние. Вентили считаются, как
в gatesim, побитово-параллельно: бит v провода — значение на дорожке v. Каждая
дорожка — свой прогон (свои входы), поэтому за один проход идут сотни прогонов.

Один тактовый домен, все триггеры по фронту одного входа clk. Начальное
состояние — нули (как у ядра); единичное init в нетлисте — ошибка.
Смысл ячеек — по simcells.v Yosys и cells_sim.v iCE40.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

from .gatesim import _GATES, _OUTPUT, _SKIP, _lut4, _pack, _param, _unpack

__all__ = ["SeqNetlist"]

# Триггеры Yosys: $_DFF_P_, $_DFFE_PP_, $_SDFF_PP0_, $_SDFFE_PP0P_, $_SDFFCE_PP0P_
_YOSYS_FF = re.compile(r"^\$_(DFF|DFFE|SDFF|SDFFE|SDFFCE)_([PN])([PN]?)([01]?)([PN]?)_$")


def _ff_spec(kind):
    """-> (имя пина D, пин разрешения или None, активный уровень, пин сброса или None, активный уровень, значение сброса, сброс только при разрешении)."""
    m = _YOSYS_FF.match(kind)
    if m:
        family, clk, a, b, c = m.groups()
        if clk != "P":
            raise ValueError(f"триггер по спаду: {kind}")
        if family == "DFF" and not a:
            return ("D", None, 1, None, 1, 0, False)
        if family == "DFFE":
            return ("D", "E", a == "P", None, 1, 0, False)
        if family == "SDFF":
            return ("D", None, 1, "R", a == "P", int(b), False)
        if family in ("SDFFE", "SDFFCE"):
            return ("D", "E", c == "P", "R", a == "P", int(b), family == "SDFFCE")
        raise ValueError(f"асинхронный сброс не поддержан: {kind}")
    ice40 = {  # cells_sim.v: у SB_DFFESR/SB_DFFESS сброс только при E
        "SB_DFF": ("D", None, 1, None, 1, 0, False),
        "SB_DFFE": ("D", "E", 1, None, 1, 0, False),
        "SB_DFFSR": ("D", None, 1, "R", 1, 0, False),
        "SB_DFFSS": ("D", None, 1, "S", 1, 1, False),
        "SB_DFFESR": ("D", "E", 1, "R", 1, 0, True),
        "SB_DFFESS": ("D", "E", 1, "S", 1, 1, True),
    }
    return ice40.get(kind)


class SeqNetlist:
    def __init__(self, path, top=None):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        modules = data["modules"]
        if top is None:
            tops = [name for name, mod in modules.items() if int(mod.get("attributes", {}).get("top", "0"), 2)]
            if len(tops) != 1:
                raise ValueError(f"{path}: верхний модуль не определён")
            top = tops[0]
        module = modules[top]
        ports = module["ports"]
        self.clock = ports["clk"]["bits"][0]
        self.inputs = {p: d["bits"] for p, d in ports.items() if d["direction"] == "input" and p != "clk"}
        self.outputs = {p: d["bits"] for p, d in ports.items() if d["direction"] == "output"}
        for name, net in module["netnames"].items():
            init = net.get("attributes", {}).get("init")
            if init is not None and "1" in str(init):
                raise ValueError(f"{path}: у {name} ненулевое начальное значение {init}")
        self.cell_types = defaultdict(int)
        self.flops, cells = [], []
        for name, cell in module["cells"].items():
            kind = cell["type"]
            if kind in _SKIP:
                continue
            self.cell_types[kind] += 1
            conns = cell["connections"]
            spec = _ff_spec(kind)
            if spec:
                d, e, e_level, r, r_level, value, ce = spec
                clk_pin = "C"
                if conns[clk_pin] != [self.clock]:
                    raise ValueError(f"{path}: триггер {name} не от clk")
                (q,) = conns["Q"]
                self.flops.append((q, conns[d][0], conns[e][0] if e else None, e_level,
                                   conns[r][0] if r else None, r_level, value, ce))
                continue
            if kind == "SB_LUT4":
                pins, init = ("I0", "I1", "I2", "I3"), _param(cell.get("parameters", {}).get("LUT_INIT", 0))
            elif kind in _GATES:
                pins, init = _GATES[kind][0], None
            else:
                raise ValueError(f"{path}: неизвестный тип ячейки {kind} ({name})")
            (out,) = conns[_OUTPUT.get(kind, "Y")]
            cells.append((kind, init, [conns[p][0] for p in pins], out))
        from .gatesim import Netlist
        self.cells = Netlist._order(cells)  # выходы триггеров — источники, петля только через триггер
        self.lanes = 0
        self.state = {}

    def reset(self, lanes):
        self.lanes = lanes
        self.state = {q: 0 for q, *_ in self.flops}

    def _eval(self, inputs):
        m = (1 << self.lanes) - 1
        nets = {"0": 0, "1": m, **self.state}
        for port, bits in self.inputs.items():
            values = inputs.get(port)
            columns = _pack(values, len(bits)) if values is not None else [0] * len(bits)
            for net, column in zip(bits, columns):
                nets[net] = column
        for kind, init, ins, out in self.cells:
            args = [nets[net] for net in ins]
            nets[out] = _lut4(m, init, *args) if kind == "SB_LUT4" else _GATES[kind][1](m, *args)
        return nets, m

    def peek(self, inputs) -> dict:
        """Выходы при данных входах без такта: {выход: [значение по дорожкам]}."""
        nets, _ = self._eval(inputs)
        return {p: _unpack([nets[n] for n in bits], self.lanes) for p, bits in self.outputs.items()}

    def tick(self, inputs) -> None:
        """Один фронт clk: inputs — {вход: [значение по дорожкам]}, отсутствующий вход = 0."""
        nets, m = self._eval(inputs)
        new = {}
        for q, d, e, e_level, r, r_level, value, ce in self.flops:
            nxt = nets[d]
            if r is not None:
                active = nets[r] if r_level else nets[r] ^ m
                nxt = (nxt & ~active) | (m & active if value else 0)
            else:
                active = 0
            if e is not None:
                enable = nets[e] if e_level else nets[e] ^ m
                if r is not None and not ce:
                    enable |= active  # сброс важнее разрешения
                nxt = (nxt & enable) | (self.state[q] & ~enable)
            new[q] = nxt & m
        self.state = new
