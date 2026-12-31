"""Прогон последовательного ядра в симуляторе Amaranth и эталон из модели Ф0.

Один симулятор на образ программы, много случаев подряд: загрузка ячеек,
импульс start, такты до STP, выхода за программу или предела.
Состояние модели после t шагов — isa.Machine(max_steps=t): эталон не
дублируется, берётся та же функция, что проверена в Ф0.
"""

from dataclasses import dataclass, field

from amaranth.sim import Simulator

from triada.isa import Machine
from triada.ring import Ring

from .core import Core, assemble

__all__ = ["Case", "Outcome", "image_for", "run_core", "reference"]


@dataclass
class Case:
    data: dict
    limit: int  # предел тактов; столько же шагов даётся модели
    checkpoints: tuple = ()  # такты, на которых снимается состояние (acc и все ячейки)


@dataclass
class Outcome:
    status: str  # "halted", "fault" или "hang"
    steps: int
    acc: int
    memory: dict
    snapshots: dict = field(default_factory=dict)  # такт -> (acc, memory)


def image_for(program, cases, cells=()):
    names = set(cells)
    for case in cases:
        names |= set(case.data)
    return assemble(program, names)


def run_core(program, cases, canonical_zero=True, cells=(), image=None) -> list:
    """image — готовый образ ПЗУ (для контроля с испорченной программой)."""
    image = image or image_for(program, cases, cells)
    dut = Core(image, canonical_zero)
    outcomes = []

    def read_memory(ctx):
        memory = {}
        for i, name in enumerate(image.cells):
            ctx.set(dut.peek_addr, i)
            memory[name] = ctx.get(dut.peek_data)
        return memory

    async def bench(ctx):
        for case in cases:
            ctx.set(dut.load_en, 1)
            for i, value in enumerate(image.memory(case.data)):
                ctx.set(dut.load_addr, i)
                ctx.set(dut.load_data, value)
                await ctx.tick()
            ctx.set(dut.load_en, 0)
            ctx.set(dut.start, 1)
            await ctx.tick()
            ctx.set(dut.start, 0)
            marks, snapshots, t = set(case.checkpoints), {}, 0
            while True:
                if t in marks:
                    snapshots[t] = (ctx.get(dut.acc), read_memory(ctx))
                if ctx.get(dut.halted) or ctx.get(dut.fault) or t >= case.limit:
                    break
                await ctx.tick()
                t += 1
            status = "halted" if ctx.get(dut.halted) else "fault" if ctx.get(dut.fault) else "hang"
            steps = ctx.get(dut.steps)
            if status == "fault" and t != steps + 1 or status != "fault" and t != steps:
                raise AssertionError(f"счётчик шагов {steps} не сходится с числом тактов {t}")
            outcomes.append(Outcome(status, steps, ctx.get(dut.acc), read_memory(ctx), snapshots))

    sim = Simulator(dut)
    sim.add_clock(1e-6)
    sim.add_testbench(bench)
    sim.run()
    return outcomes


def reference(program, data, steps, canonical_zero=True, cells=()):
    """Модель Ф0 после не более чем steps шагов: (status, steps, acc, memory)."""
    try:
        r = Machine(Ring(32, canonical_zero), max_steps=steps).run(program, data)
    except RuntimeError:
        return "fault", None, None, None
    memory = {name: r.memory.get(name, 0) for name in sorted(set(r.memory) | set(cells))}
    return r.status, r.steps, r.acc, memory
