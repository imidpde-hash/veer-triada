"""Turn a prefix program into a Verilog expression."""

from veer.formula import OPS, TERNARY, evaluate


def expression(program: str, pins) -> str:
    """pins: four Verilog names for inputs a, b, c, d. Input e is constant 0."""
    evaluate(program)  # validates the program
    names = dict(zip("abcde", [*pins, "1'b0"]))
    stack = []
    for token in reversed(program):
        if token in OPS:
            x, y = stack.pop(), stack.pop()
            stack.append(f"({x} {token} {y})")
        elif token in TERNARY:
            x, y, z = stack.pop(), stack.pop(), stack.pop()
            if token == "?":
                stack.append(f"({x} ? {y} : {z})")
            else:
                stack.append(f"(({x} & {y}) | ({x} & {z}) | ({y} & {z}))")
        elif token in "01":
            stack.append(f"1'b{token}")
        else:
            name = names[token.lower()]
            stack.append(f"~{name}" if token.isupper() else name)
    return stack[0]


def table_expression(table, pins) -> str:
    """Fallback for a cell without a short law: the observed table as a constant."""
    bits = sum(v << r for r, v in table.items())
    return f"16'h{bits:04x} >> {{{pins[3]}, {pins[2]}, {pins[1]}, {pins[0]}}}"
