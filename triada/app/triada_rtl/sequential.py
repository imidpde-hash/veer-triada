"""Последовательное ядро «Триады» (Amaranth): исполняет систему команд.

В отличие от комбинационных блоков в blocks.py, это синхронное ядро с
регистрами PC и ACC и памятью данных, которое исполняет 11-опкодную ISA
(LDA/STO/ADD/NEG/ROT/TST/JMP/CTZ/FOLD/NFOLD/STP) за один такт на команду.

Эталон — модель Ф0: triada.isa.Machine. Ядро использует комбинационные
блоки RingAdder/Negator/Rotator/Ctz/Fold/NFold для арифметики.
"""

from amaranth import Array, Const, Mux, Module, Signal
from amaranth.lib import wiring
from amaranth.lib.wiring import In, Out

from triada.isa import Program
from triada.ring import Ring

from .blocks import Ctz, Fold, NFold, Negator, RingAdder, Rotator

__all__ = ["SequentialCore", "compile_program", "run_program", "OP", "N_OPS"]

# Порядок опкодов фиксирован (совпадает с triada.isa.OPS).
OP = {
    "LDA": 0, "STO": 1, "ADD": 2, "NEG": 3, "ROT": 4, "TST": 5,
    "JMP": 6, "CTZ": 7, "FOLD": 8, "NFOLD": 9, "STP": 10,
}
N_OPS = 11

_FOLD_K = 16  # комбинационные блоки Fold/NFold фиксированы на k=16


def compile_program(source, data, ring=None):
    """Разбирает программу в (rom, mem_init, ans_index).

    rom — список (opcode, arg); arg для LDA/STO/ADD — индекс ячейки памяти,
    для JMP — адрес (индекс команды), для ROT — величина поворота 0..31,
    для TST — 0/1/2 (Z/N/L), для FOLD/NFOLD — k (поддерживается только 16),
    для NEG/CTZ/STP — 0.
    """
    ring = ring or Ring(32)
    prog = Program(source)

    names = {}
    order = []

    def cell(name):
        if name not in names:
            names[name] = len(order)
            order.append(name)
        return names[name]

    for ins in prog.code:
        if ins.op in ("LDA", "STO", "ADD"):
            cell(ins.arg)
    if "ANS" not in names:  # STP читает ANS
        cell("ANS")

    mem_init = [0] * len(order)
    for name, val in data.items():
        mem_init[cell(name)] = int(val) & ring.mask

    rom = []
    for ins in prog.code:
        op = OP[ins.op]
        if ins.op == "JMP":
            arg = prog.labels[ins.arg]
        elif ins.op in ("LDA", "STO", "ADD"):
            arg = names[ins.arg]
        elif ins.op == "ROT":
            arg = ins.arg % 32
        elif ins.op in ("FOLD", "NFOLD"):
            if ins.arg != _FOLD_K:
                raise ValueError(f"{ins.op} с k={ins.arg}: ядро поддерживает только k={_FOLD_K}")
            arg = _FOLD_K
        elif ins.op == "TST":
            arg = ("Z", "N", "L").index(ins.arg)
        else:
            arg = 0
        rom.append((op, arg))

    return rom, mem_init, names["ANS"]


class SequentialCore(wiring.Component):
    """Синхронное ядро. После сигнала start исполняет rom до STP."""

    def __init__(self, rom, mem_init, ans_index, n=32, max_steps=1 << 20):
        self.rom = list(rom)
        self.mem_init = list(mem_init)
        self.ans_index = ans_index
        self.n = n
        self.max_steps = max_steps
        super().__init__({
            "start": In(1),
            "done": Out(1),
            "answer": Out(n),
            "steps": Out(24),
            "dbg_pc": Out(range(len(rom) + 1)),
            "dbg_acc": Out(n),
            "dbg_op": Out(range(N_OPS)),
        })

    def elaborate(self, platform):
        m = Module()
        n = self.n
        rom = self.rom
        pc = Signal(range(len(rom) + 1))
        acc = Signal(n)
        done = Signal()          # выполнена STP
        steps = Signal(24)

        # --- Декодер ROM: комбинационный мультиплексор (Python-цепочка Mux) ---
        op = Signal(range(N_OPS))
        arg = Signal(24)
        op_array = Array([Const(o) for o, _ in rom])
        arg_array = Array([Const(a) for _, a in rom])
        m.d.comb += [op.eq(op_array[pc]), arg.eq(arg_array[pc])]

        # --- Память данных: регистровый файл ---
        cells = [Signal(n, name=f"mem_{i}", init=v) for i, v in enumerate(self.mem_init)]
        mem_val = Signal(n)
        mem_expr = cells[0]
        for i, cell in enumerate(cells):
            mem_expr = Mux(arg == i, cell, mem_expr)
        m.d.comb += mem_val.eq(mem_expr)
        is_sto = op == OP["STO"]
        for i, cell in enumerate(cells):
            m.d.sync += cell.eq(Mux(is_sto & (arg == i), acc, cell))

        # --- АЛУ: используем комбинационные блоки ---
        m.submodules.adder = adder = RingAdder(n)
        m.submodules.neg = neg = Negator(n)
        m.submodules.rot = rot = Rotator(n)
        m.submodules.ctz = ctz = Ctz(n)
        m.submodules.fold = fold = Fold(width=n, k=_FOLD_K)
        m.submodules.nfold = nfold = NFold(width=n, k=_FOLD_K)
        m.d.comb += [
            adder.a.eq(acc), adder.b.eq(mem_val),
            neg.a.eq(acc),
            rot.a.eq(acc), rot.k.eq(arg[:5]),
            ctz.a.eq(acc),
            fold.x.eq(acc),
            nfold.x.eq(acc),
        ]

        # --- Следующий аккумулятор (Switch + Default) ---
        next_acc = Signal(n)
        with m.Switch(op):
            with m.Case(OP["LDA"]):
                m.d.comb += next_acc.eq(mem_val)
            with m.Case(OP["ADD"]):
                m.d.comb += next_acc.eq(adder.s)
            with m.Case(OP["NEG"]):
                m.d.comb += next_acc.eq(neg.s)
            with m.Case(OP["ROT"]):
                m.d.comb += next_acc.eq(rot.s)
            with m.Case(OP["CTZ"]):
                m.d.comb += next_acc.eq(ctz.count)
            with m.Case(OP["FOLD"]):
                m.d.comb += next_acc.eq(fold.r)
            with m.Case(OP["NFOLD"]):
                m.d.comb += next_acc.eq(nfold.r)
            with m.Default():
                m.d.comb += next_acc.eq(acc)

        # --- Управление ---
        is_stp = op == OP["STP"]
        is_jmp = op == OP["JMP"]
        is_tst = op == OP["TST"]
        tst_take = Signal()
        m.d.comb += tst_take.eq(
            Mux(arg[:2] == 0, acc == 0, Mux(arg[:2] == 1, acc[n - 1], acc[0]))
        )
        skip = is_tst & tst_take

        next_pc = Signal(range(len(rom) + 1))
        with m.If(is_jmp):
            m.d.comb += next_pc.eq(arg)
        with m.Elif(skip):
            m.d.comb += next_pc.eq(pc + 2)
        with m.Elif(is_stp):
            m.d.comb += next_pc.eq(pc)
        with m.Else():
            m.d.comb += next_pc.eq(pc + 1)

        past_end = pc == len(rom)
        m.d.comb += self.done.eq(done | past_end)
        m.d.comb += self.answer.eq(cells[self.ans_index])
        m.d.comb += self.steps.eq(steps)
        m.d.comb += [self.dbg_pc.eq(pc), self.dbg_acc.eq(acc), self.dbg_op.eq(op)]

        with m.If(self.start):
            m.d.sync += [pc.eq(0), acc.eq(0), done.eq(0), steps.eq(0)]
        with m.Elif(~done & ~past_end & (steps < self.max_steps)):
            m.d.sync += [
                pc.eq(next_pc),
                acc.eq(next_acc),
                steps.eq(steps + 1),
                done.eq(is_stp),
            ]

        return m


def run_program(source, data, ring=None, max_steps=100_000):
    """Исполняет программу на RTL-ядре и возвращает (status, answer).

    status — "halted" (выполнена STP) или "hang" (ядер не остановилось).
    answer — целое (декодированное кольцо) или None при зависании.
    """
    from amaranth.sim import Simulator

    ring = ring or Ring(32)
    rom, mem_init, ans_index = compile_program(source, data, ring)
    core = SequentialCore(rom, mem_init, ans_index, max_steps=max_steps)

    captured = {}

    def bench():
        yield core.start.eq(1)
        yield
        yield core.start.eq(0)
        steps = 0
        while steps < max_steps:
            yield
            steps += 1
            if (yield core.done):
                break
        captured["done"] = (yield core.done)
        captured["steps"] = (yield core.steps)
        captured["answer"] = (yield core.answer)

    sim = Simulator(core)
    sim.add_clock(1e-6)
    sim.add_sync_process(bench)
    sim.run()

    if captured["done"]:
        return "halted", ring.decode(captured["answer"] & ring.mask)
    return "hang", None
