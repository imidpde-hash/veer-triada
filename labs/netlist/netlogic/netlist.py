"""Read a synthesized iCE40 netlist and rebuild it as readable Verilog, cell by cell."""

import json

from .device import BlackBox
from .recover import recover_cell
from .verilog import expression, table_expression


def load(path, name):
    return json.loads(path.read_text(encoding="utf-8"))["modules"][name]


def _pin(net):
    if net in ("0", "1", "x", "z"):
        return "1'b1" if net == "1" else "1'b0"
    return f"n{net}"


def _constant(net):
    return None if type(net) is int else int(net == "1")


def lut_cells(module):
    """(cell name, truth table, input nets, output net) for every LUT4."""
    for cell, body in sorted(module["cells"].items()):
        if body["type"] == "SB_LUT4":
            c = body["connections"]
            truth = int(body["parameters"]["LUT_INIT"].replace("x", "0"), 2)
            yield cell, truth, [c[f"I{i}"][0] for i in range(4)], c["O"][0]


def rebuild(module, name, *, sabotage=None, cache=None):
    """-> (Verilog text, statistics). sabotage=k inverts the k-th recovered cell (control)."""
    cache = {} if cache is None else cache
    nets, body = set(), []
    stats = {"luts": 0, "carries": 0, "formulas": 0, "tables": 0, "library_exact": 0, "nodes": 0}
    for i, (_, truth, inputs, out) in enumerate(lut_cells(module)):
        constants = tuple(_constant(n) for n in inputs)
        key = (truth, constants)
        if key not in cache:
            cache[key] = recover_cell(BlackBox(truth, constants))
        got = cache[key]
        pins = [_pin(n) for n in inputs]
        if got["program"]:
            text = expression(got["program"], pins)
            stats["formulas"] += 1
            stats["nodes"] += len(got["program"])
        else:
            text = table_expression(got["table"], pins)
            stats["tables"] += 1
        if sabotage == i:
            text = f"~({text})"
        stats["luts"] += 1
        stats["library_exact"] += got["library_exact"]
        nets.update(n for n in [*inputs, out] if type(n) is int)
        body.append(f"  assign n{out} = {text};")
    for _, cell in sorted(module["cells"].items()):
        if cell["type"] == "SB_LUT4":
            continue
        if cell["type"] != "SB_CARRY":
            raise ValueError(f"Unsupported cell {cell['type']}: combinational blocks only")
        c = {k: v[0] for k, v in cell["connections"].items()}
        a, b, ci = (_pin(c[k]) for k in ("I0", "I1", "CI"))
        nets.update(n for n in c.values() if type(n) is int)
        body.append(f"  assign n{c['CO']} = ({a} & {b}) | (({a} | {b}) & {ci});")
        stats["carries"] += 1
    ports, wiring = [], []
    for port, info in module["ports"].items():
        width = len(info["bits"])
        ports.append(f"  {info['direction']} wire [{width - 1}:0] {port}")
        for k, net in enumerate(info["bits"]):
            if info["direction"] == "input":
                wiring.append(f"  assign n{net} = {port}[{k}];")
            else:
                wiring.append(f"  assign {port}[{k}] = {_pin(net)};")
            if type(net) is int:
                nets.add(net)
    stats["distinct"] = len({(t, tuple(_constant(n) for n in i)) for _, t, i, _ in lut_cells(module)})
    text = "\n".join([
        f"// Recovered by netlogic (VEER + Triada) from the synthesized iCE40 netlist of {name}.",
        "// Every LUT was treated as a black box; formulas were found by VEER.",
        f"module {name} (", ",\n".join(ports), ");",
        *(f"  wire n{n};" for n in sorted(nets)), *wiring, *body, "endmodule", "",
    ])
    return text, stats
