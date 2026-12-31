"""Эмулятор системы команд кольцевой машины (восьмёрка, Триада).

Слово — Ring(32). Команда TST пропускает следующую команду, если условие
выполнено. Метка — строка «ИМЯ:». Комментарий начинается с «;».
Счётчик шагов включает команду STP.
"""

from dataclasses import dataclass

from .ring import Ring, fold, nfold

__all__ = ["OPS", "Instruction", "Program", "RunResult", "Machine"]

# Тип аргумента: None — без аргумента, "name" — ячейка памяти, "int" — число,
# "cond" — условие TST, "label" — метка перехода.
OPS = {
    "LDA": "name", "STO": "name", "ADD": "name", "NEG": None, "ROT": "int",
    "TST": "cond", "JMP": "label", "CTZ": None, "FOLD": "int", "NFOLD": "int",
    "STP": None,
}
CONDS = ("Z", "N", "L")


@dataclass(frozen=True)
class Instruction:
    op: str
    arg: object = None
    line: int = 0


class Program:
    def __init__(self, source: str):
        self.labels = {}
        self.code = []
        for lineno, raw in enumerate(source.splitlines(), 1):
            text = raw.split(";", 1)[0].strip()
            if not text:
                continue
            if text.endswith(":"):
                name = text[:-1].strip()
                if not name or name in self.labels:
                    raise SyntaxError(f"строка {lineno}: пустая или повторная метка {name!r}")
                self.labels[name] = len(self.code)
                continue
            op, *args = text.split()
            op = op.upper()
            if op not in OPS:
                raise SyntaxError(f"строка {lineno}: неизвестная команда {op}")
            kind = OPS[op]
            if kind is None:
                if args:
                    raise SyntaxError(f"строка {lineno}: {op} без аргумента")
                arg = None
            else:
                if len(args) != 1:
                    raise SyntaxError(f"строка {lineno}: {op} требует один аргумент")
                arg = args[0]
                if kind == "int":
                    arg = int(arg)
                elif kind == "cond":
                    arg = arg.upper()
                    if arg not in CONDS:
                        raise SyntaxError(f"строка {lineno}: условие TST — Z, N или L")
            self.code.append(Instruction(op, arg, lineno))
        for ins in self.code:
            if ins.op == "JMP" and ins.arg not in self.labels:
                raise SyntaxError(f"строка {ins.line}: нет метки {ins.arg}")


@dataclass
class RunResult:
    status: str  # "halted" или "hang"
    steps: int
    answer: object
    memory: dict
    acc: int


class Machine:
    def __init__(self, ring: Ring = None, max_steps: int = 50_000_000):
        self.ring = ring or Ring(32)
        self.max_steps = max_steps

    def run(self, program, data: dict) -> RunResult:
        if isinstance(program, str):
            program = Program(program)
        ring = self.ring
        add, neg, rot, ctz = ring.add, ring.neg, ring.rot, ring.ctz
        sign = ring.sign_bit
        code = [
            (ins.op, program.labels[ins.arg] if ins.op == "JMP" else ins.arg, ins.line)
            for ins in program.code
        ]
        size = len(code)
        mem = dict(data)
        acc = pc = steps = 0
        limit = self.max_steps
        try:
            while True:
                if steps >= limit:
                    return RunResult("hang", steps, None, mem, acc)
                if pc >= size:
                    raise RuntimeError("выполнение вышло за конец программы")
                op, arg, line = code[pc]
                pc += 1
                steps += 1
                if op == "ADD":
                    acc = add(acc, mem[arg])
                elif op == "TST":
                    if (arg == "Z" and acc == 0) or (arg == "N" and acc & sign) or (arg == "L" and acc & 1):
                        pc += 1
                elif op == "JMP":
                    pc = arg
                elif op == "LDA":
                    acc = mem[arg]
                elif op == "STO":
                    mem[arg] = acc
                elif op == "NEG":
                    acc = neg(acc)
                elif op == "ROT":
                    acc = rot(acc, arg)
                elif op == "CTZ":
                    acc = ctz(acc)
                elif op == "FOLD":
                    acc = fold(acc, arg)
                elif op == "NFOLD":
                    acc = nfold(acc, arg)
                elif op == "STP":
                    answer = ring.decode(mem["ANS"]) if "ANS" in mem else None
                    return RunResult("halted", steps, answer, mem, acc)
        except KeyError as exc:
            raise RuntimeError(f"строка {line}: нет ячейки памяти {exc.args[0]}") from None
