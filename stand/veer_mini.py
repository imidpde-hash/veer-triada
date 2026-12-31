#!/usr/bin/env python3
"""
ВЕЕР-мини: самая простая рабочая модель архитектуры ВЕЕР.

ЗАДАЧА
  Реальность: полоса из W клеток (биты 0/1). Каждый шаг она пересчитывается
  по скрытому закону: новое значение клетки = закон[5 соседних клеток].
  Закон это 32 бита (2^32 = 4 294 967 296 возможных законов).
  Модель про закон ничего не знает.

КАК РАБОТАЕТ ВЕЕР (шесть действий одного такта)
  1. Предвидеть      каждый мир (гипотеза закона) рисует следующую строку
  2. Сверить         сравнение с реальностью: удивление = число ошибочных битов
  3. Отсеять         жизненная сила падает от удивления, слабые миры умирают
  4. Обменяться      на месте умерших рождаются дети сильных: куски двух законов
  5. Прорасти        у детей случайно меняются 0-2 бита (новые варианты)
  6. Кристаллизовать бит закона, в котором 3/4 сильнейших миров согласны
                     и реальность это подтвердила 3 раза подряд, запирается:
                     его соблюдают все миры.
                     Если реальность ему противоречит, он плавится обратно.

ТОЧНОСТЬ ДО БАЙТА
  * ни одного float: только целые числа (float на разных машинах и в разном
    порядке суммирования может дать разные последние биты);
  * свой генератор случайности SplitMix64 с явным seed
    (не модуль random, не hash(): их поведение зависит от версии и настроек);
  * фиксированный порядок всех действий, сортировка с полной развязкой ничьих;
  * после каждого такта всё состояние хешируется SHA-256 в цепочку.
  Итог: один и тот же seed на любом компьютере даёт один и тот же отпечаток.
  Программа сама прогоняет всё дважды и сверяет отпечатки.

ЗАПУСК
  python veer_mini.py                  (seed модели 42, закон реальности 7)
  python veer_mini.py --seed 1         (другой путь роя, тот же итоговый закон)
  python veer_mini.py --world 2026     (другой скрытый закон)
  python veer_mini.py --quiet          (без картинки по тактам)
Нужен только Python 3.8+, без библиотек.
"""
import argparse
import hashlib

MASK64 = (1 << 64) - 1
RULE_BITS = 32                  # 5 соседей -> 2^5 = 32 бита закона
FULL = (1 << RULE_BITS) - 1


class SplitMix64:
    """Детерминированный генератор: одно и то же зерно -> та же цепочка чисел."""

    def __init__(self, seed):
        self.s = seed & MASK64

    def next(self):
        self.s = (self.s + 0x9E3779B97F4A7C15) & MASK64
        z = self.s
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return z ^ (z >> 31)

    def below(self, n):
        """Целое в [0, n) без перекоса (отбрасываем «хвост» диапазона)."""
        limit = (MASK64 + 1) - ((MASK64 + 1) % n)
        while True:
            x = self.next()
            if x < limit:
                return x % n

    def bits(self, n):
        return self.next() & ((1 << n) - 1)


def popcount(x):
    return bin(x).count("1")


def neighborhoods(row, width):
    """Для каждой клетки номер её окрестности из 5 клеток (0..31)."""
    out = []
    for i in range(width):
        n = 0
        for d in (-2, -1, 0, 1, 2):
            n = (n << 1) | ((row >> ((i + d) % width)) & 1)
        out.append(n)
    return out


def step(rule, hoods):
    """Одна строка вперёд по закону rule."""
    out = 0
    for i, n in enumerate(hoods):
        out |= ((rule >> n) & 1) << i
    return out


def show(row, width):
    return "".join("█" if (row >> i) & 1 else "·" for i in range(width))


def make_reality(world_seed, width):
    """Скрытый закон и первая строка. Берём закон с «живой» динамикой."""
    rng = SplitMix64(world_seed ^ 0xA5A5A5A5DEADBEEF)
    while True:
        rule = rng.bits(RULE_BITS)
        row = rng.bits(width)
        r, alive = row, True
        for _ in range(24):
            r = step(rule, neighborhoods(r, width))
            density = popcount(r) * 100 // width
            if density < 15 or density > 85:
                alive = False
                break
        if alive:
            return rule, row


def run(seed, world_seed, width=64, swarm=64, replace=24, max_tacts=400,
        verbose=True):
    hidden_rule, row = make_reality(world_seed, width)
    rng = SplitMix64(seed)

    # Рой рождается из ничего: случайные законы, нулевая жизненная сила.
    worlds = [rng.bits(RULE_BITS) for _ in range(swarm)]
    vit = [0] * swarm
    # Три фазы памяти:
    #   пар       = сам рой (живые гипотезы, рабочая память)
    #   жидкость  = наблюдения реальности: окрестность -> что было, сколько раз
    #   кристалл  = биты закона, подтверждённые и запертые
    liq_mask = 0                  # какие окрестности реальность показывала
    liq_val = 0                   # что в них было
    liq_cnt = [0] * RULE_BITS     # сколько раз подтверждено
    streak = [0] * RULE_BITS      # тактов подряд рой согласен с памятью
    cmask = 0                    # какие биты закона уже кристалл
    cval = 0                      # их значения
    chain = hashlib.sha256(b"VEER-mini v2")
    clean = 0                     # тактов подряд без единой ошибки у лучшего мира
    tact = 0

    if verbose:
        print("такт ошибки кристалл  реальность")

    for tact in range(1, max_tacts + 1):
        hoods = neighborhoods(row, width)
        nxt = step(hidden_rule, hoods)                     # реальность делает шаг

        # Конденсация: увиденное оседает в жидкую память
        for i, n in enumerate(hoods):
            t = (nxt >> i) & 1
            if (liq_mask >> n) & 1 and ((liq_val >> n) & 1) != t:
                liq_cnt[n] = 0                             # память противоречит
            liq_mask |= 1 << n
            liq_val = (liq_val & ~(1 << n)) | (t << n)
            liq_cnt[n] += 1
            if (cmask >> n) & 1 and ((cval >> n) & 1) != t:
                cmask &= ~(1 << n)                         # плавление кристалла
                streak[n] = 0

        # 1-2. Предвидеть и сверить: с этим шагом и с жидкой памятью
        now_err = [popcount(step(w, hoods) ^ nxt) for w in worlds]
        mem_err = [popcount((w ^ liq_val) & liq_mask) for w in worlds]

        # 3. Отсеять: целочисленная жизненная сила, без float
        for i in range(swarm):
            surprise = now_err[i] + mem_err[i]
            vit[i] = vit[i] - (vit[i] >> 2) + (width + RULE_BITS - surprise)
        order = sorted(range(swarm),
                       key=lambda i: (-vit[i], now_err[i] + mem_err[i],
                                      worlds[i], i))
        best = order[0]
        best_err = now_err[best]
        top = order[: swarm // 4]

        # 6. Кристаллизовать («сон»): каждый такт рой переигрывает жидкую
        #    память. Бит запирается, когда 3/4 сильнейших миров согласны
        #    с памятью 3 такта подряд.
        for n in range(RULE_BITS):
            if not (liq_mask >> n) & 1 or (cmask >> n) & 1:
                continue
            t = (liq_val >> n) & 1
            votes = sum(1 for k in top if ((worlds[k] >> n) & 1) == t)
            if votes * 4 >= len(top) * 3:
                streak[n] += 1
                if streak[n] >= 3:
                    cmask |= 1 << n
                    cval = (cval & ~(1 << n)) | (t << n)
            else:
                streak[n] = 0

        # 4-5. Обменяться и прорасти: умершие заменяются детьми сильных
        dead = order[swarm - replace:]
        for d in dead:
            pa = top[rng.below(len(top))]
            pb = top[rng.below(len(top))]
            m = rng.bits(RULE_BITS)
            child = (worlds[pa] & m) | (worlds[pb] & ~m & FULL)
            for _ in range(rng.below(3)):
                child ^= 1 << rng.below(RULE_BITS)
            worlds[d] = child
            vit[d] = (vit[pa] + vit[pb]) >> 1
        # Кристалл соблюдают все миры
        for i in range(swarm):
            worlds[i] = (worlds[i] & ~cmask & FULL) | (cval & cmask)

        # Отпечаток всего состояния этого такта
        state = bytearray()
        state += tact.to_bytes(4, "big") + nxt.to_bytes(width // 8 + 1, "big")
        state += cmask.to_bytes(4, "big") + cval.to_bytes(4, "big")
        state += liq_mask.to_bytes(4, "big") + liq_val.to_bytes(4, "big")
        for w, v in zip(worlds, vit):
            state += w.to_bytes(4, "big") + v.to_bytes(4, "big")
        chain.update(bytes(state))

        if verbose:
            print("%4d  %2d/%d  %2d/32  %s"
                  % (tact, best_err, width, popcount(cmask), show(nxt, width)))

        row = nxt
        clean = clean + 1 if best_err == 0 and mem_err[best] == 0 else 0
        # Созрел: лучший мир 5 тактов без ошибок И каждый бит закона,
        # который реальность показала, уже подтверждён и стал кристаллом.
        if clean >= 5 and (liq_mask & ~cmask & FULL) == 0:
            break

    # Итог: лучший мир после созревания
    hoods = neighborhoods(row, width)
    final_err = [popcount(step(w, hoods) ^ step(hidden_rule, hoods))
                 + popcount((w ^ liq_val) & liq_mask) for w in worlds]
    order = sorted(range(swarm),
                   key=lambda i: (final_err[i], -vit[i], worlds[i], i))
    law = worlds[order[0]]

    exact = popcount(~(law ^ hidden_rule) & liq_mask & FULL)
    forks = []
    for n in range(RULE_BITS):
        if not (liq_mask >> n) & 1:
            ones = sum((w >> n) & 1 for w in worlds)
            forks.append((n, ones, swarm - ones))

    # Прогноз веером: 8 строк вперёд, сверка с реальностью бит в бит
    horizon, ok, fan_cells = 8, 0, 0
    r_true, r_pred = row, row
    preds = [row] * swarm         # каждый мир прогнозирует из текущей строки
    for _ in range(horizon):
        r_true = step(hidden_rule, neighborhoods(r_true, width))
        r_pred = step(law, neighborhoods(r_pred, width))
        ok += width - popcount(r_true ^ r_pred)
        hp = [neighborhoods(p, width) for p in preds]
        preds = [step(w, h) for w, h in zip(worlds, hp)]
        ones = [0] * width
        for p in preds:
            for i in range(width):
                ones[i] += (p >> i) & 1
        fan_cells += sum(1 for c in ones if 0 < c < swarm)

    return {
        "tacts": tact, "hidden": hidden_rule, "law": law,
        "exact": exact, "seen": popcount(liq_mask), "forks": forks,
        "forecast_ok": ok, "forecast_total": horizon * width,
        "fan_cells": fan_cells, "fingerprint": chain.hexdigest(),
    }


def main():
    ap = argparse.ArgumentParser(description="ВЕЕР-мини")
    ap.add_argument("--seed", type=int, default=42, help="зерно модели")
    ap.add_argument("--world", type=int, default=7, help="зерно скрытого закона")
    ap.add_argument("--width", type=int, default=64, help="ширина полосы")
    ap.add_argument("--quiet", action="store_true", help="без картинки")
    a = ap.parse_args()

    print("ВЕЕР-мини: seed=%d, закон реальности #%d, ширина %d"
          % (a.seed, a.world, a.width))
    print("Пространство миров: 2^32 = 4 294 967 296 законов, рой: 64 мира\n")

    res = run(a.seed, a.world, a.width, verbose=not a.quiet)

    print("\nРой остановился на такте %d." % res["tacts"])
    print("Скрытый закон: %s" % format(res["hidden"], "032b"))
    print("Закон роя:     %s" % format(res["law"], "032b"))
    print("Совпало точно: %d из %d битов, которые реальность показала"
          % (res["exact"], res["seen"]))
    if res["forks"]:
        print("Развилки (реальность эти окрестности не показывала, данных нет):")
        for n, ones, zeros in res["forks"]:
            print("  окрестность %s: %d миров за 1, %d за 0"
                  % (format(n, "05b"), ones, zeros))
    else:
        print("Развилок нет: закон восстановлен целиком.")
    print("Прогноз на 8 строк вперёд: %d/%d битов точно, клеток с разногласием в рое: %d"
          % (res["forecast_ok"], res["forecast_total"], res["fan_cells"]))

    # Самопроверка точности до байта: второй прогон с теми же зёрнами
    again = run(a.seed, a.world, a.width, verbose=False)
    same = again["fingerprint"] == res["fingerprint"]
    print("\nОтпечаток SHA-256: %s" % res["fingerprint"])
    print("Повторный прогон: %s" % ("совпал бит в бит" if same else "РАСХОЖДЕНИЕ!"))


if __name__ == "__main__":
    main()
