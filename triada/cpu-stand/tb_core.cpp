// Испытательная программа Verilator для последовательного ядра Триады (выпущенный Verilog artifacts/rtl/core/*.v).
// Аргументы: число ячеек, значения ячеек по адресам (ячейка 0 — ANS), ожидаемые шаги и ответ, число повторов.
// Сверяет шаги и ответ с моделью Ф0 и меряет скорость симуляции (тактов в секунду) на этом компьютере.
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <algorithm>
#include "verilated.h"
#include "Vcore.h"

double sc_time_stamp() { return 0; }  // нужна рантайму Verilator при модели без VerilatedContext

static void tick(Vcore *m) {
    m->clk = 0; m->eval();
    m->clk = 1; m->eval();
}

int main(int argc, char **argv) {
    const char *name = argv[1];
    int n = std::atoi(argv[2]);
    std::vector<uint32_t> cells(n);
    for (int i = 0; i < n; i++) cells[i] = (uint32_t)std::strtoul(argv[3 + i], nullptr, 10);
    unsigned long long want_steps = std::strtoull(argv[3 + n], nullptr, 10);
    long want_ans = std::strtol(argv[4 + n], nullptr, 10);
    int reps_min = std::atoi(argv[5 + n]);
    Verilated::commandArgs(1, argv);
    Vcore *m = new Vcore;
    std::vector<double> times;
    unsigned long long steps = 0; long ans = 0; double total = 0; bool ok = true;
    while ((int)times.size() < reps_min || (total < 1.0 && times.size() < 64)) {
        m->rst = 1; m->start = 0; m->load_en = 0; tick(m); m->rst = 0;
        m->load_en = 1;
        for (int i = 0; i < n; i++) { m->load_addr = i; m->load_data = cells[i]; tick(m); }
        m->load_en = 0; m->start = 1; tick(m); m->start = 0;
        auto t0 = std::chrono::steady_clock::now();
        while (!m->halted && !m->fault) tick(m);
        auto t1 = std::chrono::steady_clock::now();
        double s = std::chrono::duration<double>(t1 - t0).count();
        times.push_back(s); total += s;
        steps = m->steps;
        m->peek_addr = 0; m->eval();
        uint32_t raw = m->peek_data;
        ans = (raw & 0x80000000u) ? -(long)(~raw) : (long)raw;
        ok = ok && !m->fault && steps == want_steps && ans == want_ans;
    }
    std::sort(times.begin(), times.end());
    double med = times[times.size() / 2];
    std::printf("{\"engine\": \"Verilator\", \"program\": \"%s\", \"steps\": %llu, \"answer\": %ld, \"ok\": %s, \"reps\": %zu, "
                "\"median_s\": %.9f, \"min_s\": %.9f, \"max_s\": %.9f, \"cycles_per_s\": %.1f}\n",
                name, steps, ans, ok ? "true" : "false", times.size(), med, times.front(), times.back(), (double)steps / med);
    m->final();
    delete m;
    return ok ? 0 : 1;
}
