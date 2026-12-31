"""Последовательное ядро «Триады»: исполняет систему команд модели Ф0 (isa.Machine).

Одна команда за такт: такт ядра = шаг модели. Гарвардская схема: ПЗУ программы
(вшито при сборке) и ОЗУ ячеек (32 бита, асинхронное чтение). АЛУ — блоки Ф1.

Команда — 16 бит: код операции [15:12] и аргумент [11:0] (адрес ячейки,
число поворота или свёртки, условие TST, адрес перехода).

Работа: ячейки пишутся портом загрузки (load_*), импульс start обнуляет
pc, acc и счётчик шагов и запускает ядро. Ядро останавливается на STP
(halted) или при выходе за конец программы (fault; модель в этом случае
бросает исключение). Ячейки читаются портом просмотра (peek_*).
"""

from dataclasses import dataclass

from amaranth.hdl import Module, Mux, Signal
from amaranth.lib import wiring
from amaranth.lib.memory import Memory
from amaranth.lib.wiring import In, Out

from triada.isa import Program

from .blocks import Ctz, Negator, RingAdder, Rotator, fold_expr, nfold_expr

__all__ = ["OPCODES", "CONDS", "ARG_BITS", "MAX_FOLD_K", "Image", "assemble", "Core"]

OPCODES = {"STP": 0, "LDA": 1, "STO": 2, "ADD": 3, "NEG": 4, "ROT": 5,
           "TST": 6, "JMP": 7, "CTZ": 8, "FOLD": 9, "NFOLD": 10}
CONDS = {"Z": 0, "N": 1, "L": 2}
ARG_BITS = 12
MAX_FOLD_K = 32
WORD = 32


@dataclass(frozen=True)
class Image:
    """Собранная программа: команды, ячейки по адресам, ширины свёрток."""

    words: tuple
    cells: tuple
    fold_ks: tuple
    nfold_ks: tuple

    def address(self, name: str) -> int:
        return self.cells.index(name)

    def memory(self, data: dict) -> list:
        """Начальное содержимое ОЗУ по адресам; ячейки без значения — 0."""
        unknown = set(data) - set(self.cells)
        if unknown:
            raise ValueError(f"ячеек нет в образе: {sorted(unknown)}")
        return [data.get(name, 0) for name in self.cells]


def assemble(program, cells=()) -> Image:
    """Программа модели Ф0 -> образ ПЗУ. cells — дополнительные ячейки (например, из данных)."""
    if isinstance(program, str):
        program = Program(program)
    names = sorted({ins.arg for ins in program.code if ins.op in ("LDA", "STO", "ADD")} | set(cells) | {"ANS"})
    if len(program.code) >= 1 << ARG_BITS or len(names) > 1 << ARG_BITS:
        raise ValueError("программа или память не помещаются в 12-битный аргумент")
    words, fold_ks, nfold_ks = [], set(), set()
    for ins in program.code:
        if ins.op in ("LDA", "STO", "ADD"):
            arg = names.index(ins.arg)
        elif ins.op == "ROT":
            arg = ins.arg % WORD  # как Ring.rot: k по модулю n
        elif ins.op in ("FOLD", "NFOLD"):
            if not 1 <= ins.arg <= MAX_FOLD_K:
                raise ValueError(f"строка {ins.line}: {ins.op} поддерживает 1 <= k <= {MAX_FOLD_K}")
            arg = ins.arg
            (fold_ks if ins.op == "FOLD" else nfold_ks).add(arg)
        elif ins.op == "TST":
            arg = CONDS[ins.arg]
        elif ins.op == "JMP":
            arg = program.labels[ins.arg]
        else:
            arg = 0
        words.append(OPCODES[ins.op] << ARG_BITS | arg)
    return Image(tuple(words), tuple(names), tuple(sorted(fold_ks)), tuple(sorted(nfold_ks)))


class Core(wiring.Component):
    def __init__(self, image: Image, canonical_zero: bool = True):
        self.image, self.canonical_zero = image, canonical_zero
        addr = range(len(image.cells))
        super().__init__({
            "start": In(1),
            "load_en": In(1), "load_addr": In(addr), "load_data": In(WORD),
            "peek_addr": In(addr), "peek_data": Out(WORD),
            "running": Out(1), "halted": Out(1), "fault": Out(1),
            "pc": Out(ARG_BITS + 1), "acc": Out(WORD), "steps": Out(WORD),
        })

    def elaborate(self, platform):
        m = Module()
        img = self.image
        m.submodules.rom = rom = Memory(shape=16, depth=len(img.words), init=img.words)
        m.submodules.ram = ram = Memory(shape=WORD, depth=len(img.cells), init=[])
        fetch = rom.read_port(domain="comb")
        operand = ram.read_port(domain="comb")
        peek = ram.read_port(domain="comb")
        write = ram.write_port()

        m.submodules.add = add = RingAdder(WORD, self.canonical_zero)
        m.submodules.neg = neg = Negator(WORD, self.canonical_zero)
        m.submodules.rot = rot = Rotator(WORD, self.canonical_zero)
        m.submodules.ctz = ctz = Ctz(WORD)

        op, arg = Signal(4), Signal(ARG_BITS)
        in_range = Signal()
        m.d.comb += [
            in_range.eq(self.pc < len(img.words)),
            fetch.addr.eq(self.pc),
            op.eq(fetch.data[ARG_BITS:]), arg.eq(fetch.data[:ARG_BITS]),
            operand.addr.eq(arg),
            peek.addr.eq(self.peek_addr), self.peek_data.eq(peek.data),
            add.a.eq(self.acc), add.b.eq(operand.data),
            neg.a.eq(self.acc),
            rot.a.eq(self.acc), rot.k.eq(arg),
            ctz.a.eq(self.acc),
        ]

        folded = Signal(WORD)  # FOLD k / NFOLD k только для тех k, что есть в программе
        value = 0
        for k in img.fold_ks:
            value = Mux((op == OPCODES["FOLD"]) & (arg == k), fold_expr(self.acc, WORD, k), value)
        for k in img.nfold_ks:
            value = Mux((op == OPCODES["NFOLD"]) & (arg == k), nfold_expr(self.acc, WORD, k), value)
        m.d.comb += folded.eq(value)

        cond = Signal()
        m.d.comb += cond.eq(
            ((arg == CONDS["Z"]) & (self.acc == 0))
            | ((arg == CONDS["N"]) & self.acc[WORD - 1])
            | ((arg == CONDS["L"]) & self.acc[0])
        )

        active = Signal()
        execute = Signal()
        m.d.comb += [
            active.eq(self.running & ~self.halted & ~self.fault),
            execute.eq(active & ~self.start & in_range),
            write.en.eq(self.load_en | (execute & (op == OPCODES["STO"]))),
            write.addr.eq(Mux(self.load_en, self.load_addr, arg)),
            write.data.eq(Mux(self.load_en, self.load_data, self.acc)),
        ]

        with m.If(self.start):
            m.d.sync += [self.pc.eq(0), self.acc.eq(0), self.steps.eq(0),
                         self.running.eq(1), self.halted.eq(0), self.fault.eq(0)]
        with m.Elif(active & ~in_range):
            m.d.sync += self.fault.eq(1)  # модель: «выполнение вышло за конец программы»
        with m.Elif(execute):
            m.d.sync += [self.steps.eq(self.steps + 1), self.pc.eq(self.pc + 1)]
            with m.Switch(op):
                with m.Case(OPCODES["STP"]):
                    m.d.sync += self.halted.eq(1)
                with m.Case(OPCODES["LDA"]):
                    m.d.sync += self.acc.eq(operand.data)
                with m.Case(OPCODES["ADD"]):
                    m.d.sync += self.acc.eq(add.s)
                with m.Case(OPCODES["NEG"]):
                    m.d.sync += self.acc.eq(neg.s)
                with m.Case(OPCODES["ROT"]):
                    m.d.sync += self.acc.eq(rot.s)
                with m.Case(OPCODES["CTZ"]):
                    m.d.sync += self.acc.eq(ctz.count)
                with m.Case(OPCODES["FOLD"], OPCODES["NFOLD"]):
                    m.d.sync += self.acc.eq(folded)
                with m.Case(OPCODES["TST"]):
                    with m.If(cond):
                        m.d.sync += self.pc.eq(self.pc + 2)
                with m.Case(OPCODES["JMP"]):
                    m.d.sync += self.pc.eq(arg)
                with m.Case(OPCODES["STO"]):
                    pass  # запись — через порт ОЗУ выше
                with m.Default():
                    m.d.sync += self.fault.eq(1)  # неизвестный код: в ПЗУ из assemble не бывает
        return m
