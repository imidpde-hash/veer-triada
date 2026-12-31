"""Система остаточных классов «Триада»: каналы 2^n - 1, 2^n, 2^n + 1 и избыточный.

Три канала соответствуют трём восьмёркам из исследования: циклическое кольцо
(2^n - 1), позиционный канал с чётностью (2^n) и знакопеременное кольцо
(2^n + 1). Сложение и умножение идут в каналах независимо, без переносов
между ними. Избыточный канал 2^k - 1 (больше любого информационного модуля)
ловит любую одиночную ошибку: испорченное число выходит за законный
диапазон [0, M). Так же ловится переполнение, пока результат меньше M_all.
"""

from math import gcd, prod

__all__ = ["RNS"]


def _crt(moduli):
    total = prod(moduli)
    weights = tuple((total // m) * pow(total // m, -1, m) for m in moduli)
    return total, weights


class RNS:
    def __init__(self, n: int = 16, redundant: bool = True):
        if n < 2:
            raise ValueError("n должно быть не меньше 2")
        self.n = n
        self.info = (2**n - 1, 2**n, 2**n + 1)
        self.redundant = self._pick_redundant() if redundant else None
        self.moduli = self.info + ((self.redundant,) if redundant else ())
        self.M, self._w = _crt(self.info)
        self.M_all, self._w_all = _crt(self.moduli)

    def _pick_redundant(self) -> int:
        k = self.n + 1
        while True:
            m = 2**k - 1
            if m > max(self.info) and all(gcd(m, q) == 1 for q in self.info):
                return m
            k += 1

    def to_rns(self, x: int) -> tuple:
        if not 0 <= x < self.M:
            raise OverflowError(f"{x} вне законного диапазона [0, {self.M})")
        return tuple(x % m for m in self.moduli)

    def from_rns(self, r) -> int:
        """Восстановление по китайской теореме об остатках (информационные каналы)."""
        return sum(ri * w for ri, w in zip(r, self._w)) % self.M

    def add(self, a, b) -> tuple:
        return tuple((x + y) % m for x, y, m in zip(a, b, self.moduli))

    def sub(self, a, b) -> tuple:
        return tuple((x - y) % m for x, y, m in zip(a, b, self.moduli))

    def mul(self, a, b) -> tuple:
        return tuple((x * y) % m for x, y, m in zip(a, b, self.moduli))

    def consistent(self, r) -> bool:
        """Каналы согласованы и число в законном диапазоне [0, M)."""
        if self.redundant is None:
            raise ValueError("нет избыточного канала")
        x = sum(ri * w for ri, w in zip(r, self._w_all)) % self.M_all
        return x < self.M
