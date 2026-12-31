// tb_gate.cpp - the same randomized tests on the synthesized FPGA netlist (gate level).
// The netlist consists of the vendor primitives (LUT4, carry, flip-flops, block RAM)
// that would be programmed into the chip, simulated with Yosys' cell models.
#include "Vfpga_top.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <random>

#ifndef P_K
#error "define P_K, P_AW, P_CHECK"
#endif

static const uint64_t MOD = 0xFFFFFFFFull;
static Vfpga_top* top;

static void tick() {
    top->clk = 0; top->eval();
    top->clk = 1; top->eval();
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    const int tests = argc > 1 ? atoi(argv[1]) : 1000;
    const uint32_t seed = argc > 2 ? (uint32_t)atoi(argv[2]) : 20261128u;
    const int maxL = argc > 3 ? atoi(argv[3]) : (1 << P_AW);
    const int K = P_K, DEPTH = 1 << P_AW, CHECK = P_CHECK;
    top = new Vfpga_top;
    std::mt19937_64 rng(seed);
    top->rst = 1; top->start = 0; top->wr_en = 0;
    for (int i = 0; i < 8; i++) tick();
    top->rst = 0; tick();
    int pass = 0, fail = 0;
    uint64_t words = 0;
    for (int t = 0; t < tests; t++) {
        int L;
        const int edgeL[4] = {0, 1, 2, maxL};
        if (t < 4) L = edgeL[t]; else L = (int)(rng() % (uint64_t)(maxL + 1));
        int pattern = (t < 40) ? (t % 5) : ((rng() % 10) < 7 ? 0 : 1 + (int)(rng() % 4));
        uint64_t exact = 0;
        int fill = L + 2 < DEPTH ? L + 2 : DEPTH;
        for (int lane = 0; lane < K; lane++)
            for (int a = 0; a < fill; a++) {
                uint32_t x = (uint32_t)rng(), v;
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
        top->wr_en = 0;
        const uint64_t golden = exact % MOD;
        words += (uint64_t)K * L;
        top->len = L; top->start = 1; tick(); top->start = 0;
        int c = 0;
        while (!top->done) { tick(); if (++c > 4 * DEPTH + 8 * K + 400) { printf("TIMEOUT %d\n", t); return 2; } }
        bool ok = (top->result == golden) && (top->check_ok || !CHECK);
        if (ok) pass++; else { fail++; if (fail <= 10) printf("FAIL t=%d L=%d golden=%08llx got=%08x chk=%d\n", t, L, (unsigned long long)golden, top->result, top->check_ok); }
        tick();
    }
    printf("GATE-LEVEL RESULT K=%d AW=%d CHECK=%d tests=%d pass=%d fail=%d words=%llu\n", K, P_AW, CHECK, tests, pass, fail, (unsigned long long)words);
    delete top;
    return fail == 0 ? 0 : 1;
}
