// tb_main.cpp - 1000 randomized tests of triada_bank_reduce (Verilator).
// Golden model: exact 64-bit sum of the words each lane reads, then % (2^32-1).
// Every 4th test (CHECK builds) injects a 1- or 2-bit fault into lane 0's accumulator
// and expects: corrupted result + check_ok == 0, or an unchanged result if the fault is
// a multiple of 2^32-1 (benign).
#include "Vtriada_bank_reduce.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <vector>

#ifndef P_K
#error "define P_K, P_AW, P_LAZY, P_CHECK"
#endif

static const uint64_t MOD = 0xFFFFFFFFull;
static Vtriada_bank_reduce* top;
static uint64_t cycles = 0;

static void tick() {
    top->clk = 0; top->eval();
    top->clk = 1; top->eval();
    cycles++;
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    const int tests = argc > 1 ? atoi(argv[1]) : 1000;
    const uint32_t seed = argc > 2 ? (uint32_t)atoi(argv[2]) : 20261127u;
    const int K = P_K, AW = P_AW, LAZY = P_LAZY, CHECK = P_CHECK;
    const int DEPTH = 1 << AW;
    const int ACCW = LAZY ? (32 + AW + 1) : 32;
    top = new Vtriada_bank_reduce;
    std::mt19937_64 rng(seed);

    top->rst = 1; top->start = 0; top->wr_en = 0; top->inj_en = 0; top->inj_mask = 0;
    for (int i = 0; i < 4; i++) tick();
    top->rst = 0; tick();

    int pass = 0, fail = 0, inj_tests = 0, detected = 0, benign = 0, missed = 0;
    uint64_t words = 0;
    for (int t = 0; t < tests; t++) {
        int L;
        const int edgeL[5] = {0, 1, 2, DEPTH - 1, DEPTH};
        if (t < 5) L = edgeL[t]; else L = (int)(rng() % (uint64_t)(DEPTH + 1));
        int pattern = (t < 50) ? (t % 5) : ((rng() % 10) < 7 ? 0 : 1 + (int)(rng() % 4));

        // fill the banks: the first L words matter, a few words beyond L must be ignored
        uint64_t exact = 0;
        int fill = L + 3 < DEPTH ? L + 3 : DEPTH;
        for (int lane = 0; lane < K; lane++) {
            for (int a = 0; a < fill; a++) {
                uint32_t x = (uint32_t)rng();
                uint32_t v;
                switch (pattern) {
                    case 1: v = 0xFFFFFFFFu; break;
                    case 2: v = x & 0xFFu; break;
                    case 3: v = 0xFFFFFFFFu - (x & 0xFFu); break;
                    case 4: v = (a & 1) ? 0u : 0xFFFFFFFFu; break;
                    default: v = x; break;
                }
                top->wr_en = 1; top->wr_lane = lane; top->wr_addr = a; top->wr_data = v;
                tick();
                if (a < L) exact += v;
            }
        }
        top->wr_en = 0;
        const uint64_t golden = exact % MOD;
        words += (uint64_t)K * L;

        // optional fault injection
        bool inject = CHECK && (t % 4 == 3) && L >= 2;
        int inj_cycle = inject ? 1 + (int)(rng() % (uint64_t)L) : -1;
        uint64_t mask = 0;
        if (inject) {
            int maxbit = LAZY ? ACCW - 2 : 31;          // keep the wide accumulator from wrapping
            int b1 = (int)(rng() % (uint64_t)(maxbit + 1));
            mask = 1ull << b1;
            if (rng() & 1) {
                int b2;
                do { b2 = (int)(rng() % (uint64_t)(maxbit + 1)); } while (b2 == b1);
                mask |= 1ull << b2;
            }
        }

        top->len = L; top->start = 1; tick(); top->start = 0;
        int64_t err = 0;
        int c = 0;
        while (!top->done) {
            c++;
            if (c == inj_cycle) {
                uint64_t before = (uint64_t)top->dbg_acc0;
                top->inj_en = 1; top->inj_mask = mask;
                err = (int64_t)((before ^ mask)) - (int64_t)before;
                tick();
                top->inj_en = 0; top->inj_mask = 0;
            } else {
                tick();
            }
            if (c > 4 * DEPTH + 8 * K + 400) { printf("TIMEOUT test %d\n", t); return 2; }
        }
        // expected result with the injected error (err may be negative)
        __int128 corrupted = ((__int128)golden + (__int128)err) % (__int128)MOD;
        if (corrupted < 0) corrupted += MOD;
        const uint64_t expect = (uint64_t)corrupted;
        bool ok;
        if (inject) {
            inj_tests++;
            if (expect == golden) { ok = (top->result == golden) && top->check_ok; benign += ok; }
            else {
                ok = (top->result == expect) && !top->check_ok;
                if (ok) detected++;
                else if (top->result != golden && top->check_ok) missed++;
            }
        } else {
            ok = (top->result == golden) && (top->check_ok || !CHECK);
        }
        if (ok) pass++;
        else {
            fail++;
            if (fail <= 10)
                printf("FAIL t=%d L=%d pattern=%d golden=%08llx got=%08x check_ok=%d inject=%d\n", t, L, pattern,
                       (unsigned long long)golden, top->result, top->check_ok, (int)inject);
        }
        tick();
    }
    printf("RESULT K=%d AW=%d LAZY=%d CHECK=%d tests=%d pass=%d fail=%d words=%llu cycles=%llu "
           "injected=%d detected=%d benign=%d missed=%d\n",
           K, AW, LAZY, CHECK, tests, pass, fail, (unsigned long long)words, (unsigned long long)cycles,
           inj_tests, detected, benign, missed);
    delete top;
    return fail == 0 ? 0 : 1;
}
