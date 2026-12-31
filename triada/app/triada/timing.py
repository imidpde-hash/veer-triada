"""Модели тактов из исследования. Это расчёт внутри модели, а не физика."""

from dataclasses import dataclass

__all__ = ["Timing", "SSEM_1948", "RING_1948", "RING_X1E6", "TRIADA_X1E6", "nuclear_trigger_budget"]


@dataclass(frozen=True)
class Timing:
    name: str
    bit_s: float
    bits_per_beat: int
    beats_per_instr: int

    @property
    def beat_s(self) -> float:
        return self.bit_s * self.bits_per_beat

    @property
    def instr_s(self) -> float:
        return self.beat_s * self.beats_per_instr

    def time(self, instructions: int) -> float:
        return instructions * self.instr_s


SSEM_1948 = Timing("SSEM 1948: 36 бит-тактов на строку, 4 такта на команду", 8.5e-6, 36, 4)
RING_1948 = Timing("Кольцо 1948: без обратного хода, 32 бит-такта", 8.5e-6, 32, 4)
RING_X1E6 = Timing("Кольцо ×10^6", 8.5e-12, 32, 4)
TRIADA_X1E6 = Timing("Три восьмёрки ×10^6, конвейер: 1 такт на команду", 8.5e-12, 32, 1)


def nuclear_trigger_budget(bit_s: float = 8.5e-12, word_bits: int = 32, eights: int = 3) -> dict:
    """Бюджет «распад ядра → проверенный ответ» для 2^18 в сценарии ×10^6."""
    period = word_bits * bit_s
    parts = {
        "sync": period / eights / 2,  # ждём ближайшую метку из eights со сдвигом фаз
        "execute": (word_bits + 1) * bit_s,  # проход + 1 бит сдвига фазы (поворот)
        "vote": bit_s,  # голосование 2 из 3 в центре
        "verify": period,  # проверочный проход
    }
    parts["total"] = sum(parts.values())
    return parts
