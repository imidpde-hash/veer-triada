/* Скомпилированный интерпретатор системы команд Ф0 (isa.Machine) — честная база CPU для сравнения с ядром Триады.
   Команды закодированы так же, как ПЗУ ядра (triada_rtl.core.assemble): код [15:12], аргумент [11:0].
   Программы, данные и эталон (шаги, ответ из модели Ф0) — в bench_data.h, его пишет app/bench_cpu.py.
   Каждый случай сначала сверяется с эталоном; время — QueryPerformanceCounter, медиана по повторам. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>
#include "bench_data.h"

static inline uint32_t norm(uint32_t x) { return x == 0xFFFFFFFFu ? 0u : x; }
static inline uint32_t radd(uint32_t a, uint32_t b) {
    uint64_t s = (uint64_t)a + b;
    if (s > 0xFFFFFFFFull) s = (s & 0xFFFFFFFFull) + 1; /* кольцевой перенос */
    return norm((uint32_t)s);
}
static inline uint32_t rrot(uint32_t a, unsigned k) {
    k &= 31u;
    return norm(k ? (a << k) | (a >> (32u - k)) : a);
}
static uint32_t fold(uint32_t x, unsigned k) {
    uint64_t m = (k >= 64) ? ~0ull : ((1ull << k) - 1), s = 0, v = x;
    while (v) { s += v & m; v >>= k; }
    while (s > m) s = (s & m) + (s >> k);
    return (uint32_t)(s == m ? 0 : s);
}
static uint32_t nfold(uint32_t x, unsigned k) {
    int64_t m = (int64_t)((1ull << k) - 1), mod = m + 2, s = 0, sign = 1;
    uint64_t v = x;
    while (v) { s += sign * (int64_t)(v & (uint64_t)m); v >>= k; sign = -sign; }
    return (uint32_t)(((s % mod) + mod) % mod);
}

/* -> 0 остановка по STP, 1 предел шагов, 2 выход за конец программы */
static int run(const uint16_t *code, int size, uint32_t *mem, uint64_t limit, uint64_t *steps_out, uint32_t *acc_out) {
    uint32_t acc = 0;
    int pc = 0;
    uint64_t steps = 0;
    for (;;) {
        if (steps >= limit) { *steps_out = steps; *acc_out = acc; return 1; }
        if (pc >= size) { *steps_out = steps; *acc_out = acc; return 2; }
        uint16_t w = code[pc++];
        unsigned op = w >> 12, arg = w & 0xFFFu;
        steps++;
        switch (op) {
            case 0: *steps_out = steps; *acc_out = acc; return 0;          /* STP */
            case 1: acc = mem[arg]; break;                                 /* LDA */
            case 2: mem[arg] = acc; break;                                 /* STO */
            case 3: acc = radd(acc, mem[arg]); break;                      /* ADD */
            case 4: acc = norm(~acc); break;                               /* NEG */
            case 5: acc = rrot(acc, arg); break;                           /* ROT */
            case 6:                                                        /* TST */
                if ((arg == 0 && acc == 0) || (arg == 1 && (acc >> 31)) || (arg == 2 && (acc & 1u))) pc++;
                break;
            case 7: pc = (int)arg; break;                                  /* JMP */
            case 8: acc = acc ? (uint32_t)__builtin_ctz(acc) : 32u; break; /* CTZ */
            case 9: acc = fold(acc, arg); break;                           /* FOLD */
            case 10: acc = nfold(acc, arg); break;                         /* NFOLD */
            default: *steps_out = steps; *acc_out = acc; return 2;
        }
    }
}

static int cmp_d(const void *a, const void *b) {
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

int main(void) {
    LARGE_INTEGER f;
    QueryPerformanceFrequency(&f);
    for (int c = 0; c < N_CASES; c++) {
        const bench_case_t *bc = &CASES[c];
        uint32_t mem[64];
        uint64_t steps; uint32_t acc;
        memcpy(mem, bc->mem, sizeof(uint32_t) * bc->ncells);
        int st = run(bc->code, bc->size, mem, 100000000ull, &steps, &acc);
        int32_t ans = (int32_t)(mem[0] & 0x80000000u ? -(int32_t)(~mem[0]) : (int32_t)mem[0]); /* ячейка 0 — ANS */
        int ok = st == 0 && steps == bc->steps && ans == bc->answer;
        /* короткие программы повторяются внутри одного замера, чтобы замер длился не меньше 2 мс */
        int inner = 1;
        for (;;) {
            LARGE_INTEGER t0, t1;
            QueryPerformanceCounter(&t0);
            for (int i = 0; i < inner; i++) {
                memcpy(mem, bc->mem, sizeof(uint32_t) * bc->ncells);
                run(bc->code, bc->size, mem, 100000000ull, &steps, &acc);
            }
            QueryPerformanceCounter(&t1);
            if ((double)(t1.QuadPart - t0.QuadPart) / (double)f.QuadPart >= 0.002 || inner >= (1 << 24)) break;
            inner *= 4;
        }
        double times[64]; int reps = 0; double total = 0;
        while (reps < 64 && (reps < 5 || total < 1.0)) {
            LARGE_INTEGER t0, t1;
            QueryPerformanceCounter(&t0);
            for (int i = 0; i < inner; i++) {
                memcpy(mem, bc->mem, sizeof(uint32_t) * bc->ncells);
                run(bc->code, bc->size, mem, 100000000ull, &steps, &acc);
            }
            QueryPerformanceCounter(&t1);
            double s = (double)(t1.QuadPart - t0.QuadPart) / (double)f.QuadPart;
            total += s;
            times[reps++] = s / inner;
        }
        qsort(times, reps, sizeof(double), cmp_d);
        double med = times[reps / 2];
        printf("{\"engine\": \"C\", \"program\": \"%s\", \"N\": %u, \"steps\": %llu, \"answer\": %d, \"ok\": %s, \"reps\": %d, "
               "\"median_s\": %.9f, \"min_s\": %.9f, \"max_s\": %.9f, \"steps_per_s\": %.1f}\n",
               bc->program, bc->n, (unsigned long long)steps, ans, ok ? "true" : "false", reps, med, times[0], times[reps - 1],
               (double)steps / med);
        if (!ok) return 1;
    }
    return 0;
}
