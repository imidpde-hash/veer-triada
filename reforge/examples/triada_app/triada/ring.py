"""Кольцевая арифметика: обратный код с кольцевым переносом (по модулю 2^n - 1).

Замкнутая строка (кольцо, восьмёрка) не теряет перенос из старшего разряда:
он возвращается в младший. Это и есть сложение по модулю 2^n - 1.
У такого кода два нуля: +0 (все нули) и -0 (все единицы). Режим
canonical_zero=True гасит -0 аппаратно; canonical_zero=False оставляет
ловушку, на которой программа Килберна зависает.
"""

__all__ = ["Ring", "fold", "nfold"]


class Ring:
    """Слово из n бит в обратном коде, знак в старшем бите."""

    def __init__(self, n: int = 32, canonical_zero: bool = True):
        if n < 2:
            raise ValueError("n должно быть не меньше 2")
        self.n = n
        self.mask = (1 << n) - 1
        self.sign_bit = 1 << (n - 1)
        self.canonical_zero = canonical_zero

    def norm(self, x: int) -> int:
        x &= self.mask
        if self.canonical_zero and x == self.mask:
            return 0
        return x

    def add(self, a: int, b: int) -> int:
        s = (a & self.mask) + (b & self.mask)
        if s > self.mask:  # кольцевой перенос
            s = (s & self.mask) + 1
        return self.norm(s)

    def neg(self, a: int) -> int:
        """Минус: инверсия каждого бита, без «+1»."""
        return self.norm(~a & self.mask)

    def sub(self, a: int, b: int) -> int:
        return self.add(a, self.neg(b))

    def rot(self, a: int, k: int) -> int:
        """Поворот на k позиций: умножение на 2^k по модулю 2^n - 1."""
        k %= self.n
        a &= self.mask
        return self.norm(((a << k) | (a >> (self.n - k))) & self.mask)

    def ctz(self, a: int) -> int:
        """Число нулей в конце слова; для нуля — n."""
        a &= self.mask
        if a == 0:
            return self.n
        return (a & -a).bit_length() - 1

    def is_negative(self, a: int) -> bool:
        return bool(a & self.sign_bit)

    def encode(self, v: int) -> int:
        limit = self.sign_bit - 1
        if not -limit <= v <= limit:
            raise OverflowError(f"{v} не помещается в {self.n}-битный обратный код")
        return v if v >= 0 else self.neg(-v)

    def decode(self, a: int) -> int:
        a &= self.mask
        return -(~a & self.mask) if a & self.sign_bit else a

    def residue(self, a: int) -> int:
        """Класс вычетов слова по модулю 2^n - 1."""
        return (a & self.mask) % self.mask


def fold(x: int, k: int) -> int:
    """x mod (2^k - 1): сумма k-битных кусков с кольцевым переносом (кольцо)."""
    if k < 1 or x < 0:
        raise ValueError("нужно k >= 1 и x >= 0")
    m = (1 << k) - 1
    s = 0
    while x:
        s += x & m
        x >>= k
    while s > m:
        s = (s & m) + (s >> k)
    return 0 if s == m else s


def nfold(x: int, k: int) -> int:
    """x mod (2^k + 1): знакопеременная сумма k-битных кусков (вторая петля восьмёрки)."""
    if k < 1 or x < 0:
        raise ValueError("нужно k >= 1 и x >= 0")
    m = (1 << k) - 1
    s = 0
    sign = 1
    while x:
        s += sign * (x & m)
        x >>= k
        sign = -sign
    return s % (m + 2)
