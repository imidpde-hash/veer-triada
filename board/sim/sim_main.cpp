// =============================================================================
// sim_main.cpp — виртуальный стенд TRIADA: два тактовых домена с джиттером,
// host-мост (JTAG/AXI-подобный) к системной шине, физика, сценарии, журнал, PNG.
//
// Запуск: triada_board_sim [--cfg файл] [--scn сценарий] [--out папка]
//                          [--trace 0|1] [--seed N] [--set ключ=значение]...
// Вывод (stdout и журнал): строки HALT / RD / PHYS / FRAME / OK / ERR — их читает
// scripts/regress.py.
// =============================================================================
#include "Vtriada_board_top.h"
#include "verilated.h"
#include "verilated_fst_c.h"

#include "physics.hpp"
#include "png.hpp"
#include "render.hpp"

#include <algorithm>
#include <cinttypes>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <random>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

// время для $time в RTL не используется: симуляция ведётся по шагам VerilatedContext
double sc_time_stamp() { return 0.0; }

// ---- адреса шины (карта triada_pkg.sv) ----
static const uint32_t A_CORE_CTRL = 0x10200000u;   // CR_CTRL
static const uint32_t A_CORE_LIM = 0x10200018u;    // CR_LIMIT
static const uint32_t A_CORE_MAXS = 0x10200020u;   // CR_MAXSTEPS
static const uint32_t A_CORE_ANSADDR = 0x10200068u;
static const uint32_t A_CORE_STATUS = 0x10200028u;
static const uint32_t A_DMEM = 0x10000000u;
static const uint32_t A_IMEM = 0x10100000u;
static const uint32_t A_SYS_ID = 0x40000000u;
static const uint32_t A_KER_CTRL = 0x40000420u;
static const uint32_t A_KER_SEL = 0x40000430u;
static const uint32_t A_KER_PAYLOAD = 0x40000438u;
static const uint32_t A_KER_MULT = 0x40000440u;
static const uint32_t A_MEM_CTRL = 0x40000600u;
static const uint32_t A_MEM_TRET = 0x40000618u;
static const uint32_t A_MEM_TIMING = 0x40000610u;
static const uint32_t A_MEM_TREFI = 0x40000608u;
static const uint32_t A_RAM = 0x80000000u;
static const uint32_t A_VRAM = 0x90000000u;

static const char* HALT_NAMES[16] = {"NONE", "STP", "ILLEGAL", "PC_END", "STEPS", "BADADDR",
                                     "UNINIT", "PARITY", "BUSERR", "USER", "?", "?",
                                     "?", "?", "?", "?"};

// ---- параметры запуска ----
struct Options {
  std::string cfg = "config/board_default.ini";
  std::string scn;
  std::string out = "out/run";
  bool trace = false;
  uint64_t seed = 20261031;
  std::vector<std::string> sets;
};

// ---- журнал ----
struct Log {
  FILE* f = nullptr;
  void put(const char* fmt, ...) __attribute__((format(printf, 2, 3))) {
    va_list ap;
    va_start(ap, fmt);
    vprintf(fmt, ap);
    va_end(ap);
    if (f) {
      va_start(ap, fmt);
      vfprintf(f, fmt, ap);
      va_end(ap);
      fflush(f);
    }
  }
};

static std::string trim(const std::string& s) {
  size_t a = s.find_first_not_of(" \t\r\n");
  if (a == std::string::npos) return "";
  size_t b = s.find_last_not_of(" \t\r\n");
  return s.substr(a, b - a + 1);
}

static void load_ini(Params& P, const std::string& path) {
  std::ifstream in(path);
  if (!in) throw std::runtime_error("нет файла конфигурации: " + path);
  std::string line;
  while (std::getline(in, line)) {
    size_t h = line.find('#');
    if (h != std::string::npos) line = line.substr(0, h);
    line = trim(line);
    if (line.empty()) continue;
    size_t eq = line.find('=');
    if (eq == std::string::npos) continue;
    std::string k = trim(line.substr(0, eq));
    std::string v = trim(line.substr(eq + 1));
    P.set(k, std::stod(v));
  }
}

// ---- инжекции, запланированные физикой и сценарием ----
struct Inj {
  uint64_t t_ps;
  int kind;        // 0 ALU, 1 IR, 2 MEM, 3 REG, 4 RAM
  uint32_t xorv;   // маска (для ALU/IR/REG)
  uint32_t pc_xor; // для REG
  int sel;         // для MEM: 0 DMEM, 1 IMEM, 2 valid
  uint32_t idx;
  int bit;
};

// ---- плата ----
class Board {
 public:
  Board(Vtriada_board_top* t, VerilatedContext* c, VerilatedFstC* tfp, Params& P,
        std::mt19937_64& rng, Log& lg)
      : top_(t), ctx_(c), tfp_(tfp), P_(P), rng_(rng), log_(lg), phys_(P, rng) {
    double f = P.get("core_mhz") * 1e6;
    core_half_ps_ = 1e12 / (2.0 * f);
    pix_half_ps_ = 1e12 / (2.0 * P.get("pix_mhz") * 1e6);
    next_core_ps_ = static_cast<uint64_t>(core_half_ps_);
    pix_acc_ = pix_half_ps_;
    next_pix_ps_ = static_cast<uint64_t>(pix_acc_);
    next_phys_ps_ = static_cast<uint64_t>(P.get("phys_dt_us") * 1e6);
    fb_.assign(640 * 480 * 3, 0);
    frame_ready_ = false;
  }

  Physics& phys() { return phys_; }
  uint64_t now_ps() const { return t_ps_; }
  double now_us() const { return t_ps_ * 1e-6; }

  // доступ к состоянию платы (для сценариев и отчётов)
  double led_duty_last(int i) const { return led_last_[i]; }
  double dig_duty(int d) const { return dig_last_[d]; }
  uint8_t seg_last(int d) const { return seg_last_[d]; }
  uint64_t last_cycles_now() const { return top_->dbg_cycles; }
  int halt_code() const { return top_->dbg_halt; }
  uint32_t steps_now() const { return top_->dbg_steps; }
  uint32_t pc_now() const { return top_->dbg_pc; }
  uint32_t acc_now() const { return top_->dbg_acc; }
  bool ans_valid_now() const { return top_->dbg_ans_valid; }
  uint32_t ans_now() const { return top_->dbg_ans; }
  bool kernel_busy() const { return top_->dbg_ker_busy; }
  uint32_t ker_frames_now() const { return top_->dbg_ker_frames; }
  void set_dip(uint8_t v) { top_->dip_in = v; }

  // продвинуть время до ближайшего фронта clk_core (с обработкой фронтов clk_pix и физики)
  void to_core_rise() {
    for (;;) {
      bool core_next = next_core_ps_ <= next_pix_ps_;
      uint64_t tn = core_next ? next_core_ps_ : next_pix_ps_;
      // инъекции выставляются только перед фронтом (переход clk 0 -> 1)
      if (core_next && !core_lvl_) apply_injections(tn);
      ctx_->timeInc(tn - t_ps_);
      t_ps_ = tn;
      if (core_next) {
        core_lvl_ = !core_lvl_;
        top_->clk_core = core_lvl_;
        double jit = jitter_ps();
        next_core_ps_ = t_ps_ + static_cast<uint64_t>(std::max(1.0, core_half_ps_ + jit));
      } else {
        pix_lvl_ = !pix_lvl_;
        top_->clk_pix = pix_lvl_;
        pix_acc_ += pix_half_ps_;
        next_pix_ps_ = static_cast<uint64_t>(pix_acc_);
      }
      top_->eval();
      if (tfp_) tfp_->dump(t_ps_);

      if (!core_next && pix_lvl_) on_pix_rise();
      if (core_next && core_lvl_) {
        on_core_rise();
        if (t_ps_ >= next_phys_ps_) physics_step();
        return;
      }
    }
  }

  // продвинуть симуляцию на заданное число микросекунд
  void run_us(double us) {
    uint64_t target = t_ps_ + static_cast<uint64_t>(us * 1e6);
    while (t_ps_ < target) to_core_rise();
  }

  // транзакция host-моста: возвращает false при ошибке/таймауте
  bool host(bool we, uint32_t addr, uint64_t wdata, uint8_t be, uint64_t& rdata) {
    top_->h_req = 1;
    top_->h_we = we;
    top_->h_addr = addr;
    top_->h_wdata = wdata;
    top_->h_be = be;
    bool ok = false;
    for (int i = 0; i < 4000; i++) {
      to_core_rise();
      if (top_->h_ack) {
        rdata = top_->h_rdata;
        ok = !top_->h_err;
        break;
      }
    }
    top_->h_req = 0;
    if (ok) to_core_rise();  // фабрика уходит в покой
    return ok;
  }

  bool write32(uint32_t a, uint32_t v) {
    uint64_t r = 0;
    return host(true, a, v, 0x0F, r);
  }
  bool write64(uint32_t a, uint64_t v) {
    uint64_t r = 0;
    return host(true, a, v, 0xFF, r);
  }
  bool read64(uint32_t a, uint64_t& v) { return host(false, a, 0, 0xFF, v); }

  // сброс кнопкой: удержание и отпускание
  void press_reset() {
    top_->btn_rst = 1;
    run_us(300);
    top_->btn_rst = 0;
    run_us(200);
  }

  // кнопки RUN / STEP
  void press_btn(int idx, double us) {
    top_->btn_in = static_cast<uint8_t>(1u << idx);
    run_us(us);
    top_->btn_in = 0;
    run_us(us);
  }

  // запланировать инжекцию в интервале [from, to) — равномерно
  void schedule(Inj inj) { pending_.push_back(inj); }

  bool halted() const { return !top_->dbg_running; }

  // учёт вывода VGA для PNG
  bool frame_ready() const { return frame_ready_; }
  void clear_frame_ready() { frame_ready_ = false; }
  const std::vector<uint8_t>& fb() const { return fb_; }

  // лог параметров физики
  void snapshot(const char* label) {
    log_.put("PHYS %s t_us=%.1f T_C=%.2f Vcore=%.4f pwr=%d dust_mg=%.4f tfilm=%.4f "
             "rth=%.3f dew=%.2f cond=%d p_w=%.3f perr=%.3e slack_ns=%.4f fmhz=%.3f shut=%d\n",
             label, now_us(), last_.temp_c, last_.vcore_v, last_.pwr_good ? 1 : 0,
             last_.dust_mg, last_.t_film, last_.r_th_eff, last_.dew_c,
             last_.condensation_risk ? 1 : 0, last_.p_w, last_.p_err, last_.slack_ns,
             last_.f_eff_mhz, last_.shutdown ? 1 : 0);
  }

  // измеренные параметры развёртки VGA
  void print_vga(Log& lg) const {
    double hz = frame_period_ps_ ? 1e12 / static_cast<double>(frame_period_ps_) : 0.0;
    lg.put("VGA line_px=%" PRIu64 " frame_lines=%" PRIu64 " hs_w=%" PRIu64 " vs_w=%" PRIu64
           " act_px=%d act_lines=%d frame_us=%.2f hz=%.3f\n",
           line_period_, frame_lines_, hs_width_, vs_width_, act_px_, act_lines_,
           frame_period_ps_ * 1e-6, hz);
  }

  Out last_;
  uint64_t n_alu_faults_total_ = 0, n_seu_total_ = 0;

 private:
  double jitter_ps() {
    double s = P_.get("clk_jitter_ps");
    if (s <= 0) return 0;
    std::normal_distribution<double> nd(0.0, s);
    return nd(rng_);
  }

  void apply_injections(uint64_t t) {
    // сбрасываем прошлый импульс
    top_->inj_alu_en = 0;
    top_->inj_ir_en = 0;
    top_->seu_mem_en = 0;
    top_->seu_reg_en = 0;
    top_->seu_ram_en = 0;
    bool got[5] = {false, false, false, false, false};
    for (size_t i = 0; i < pending_.size();) {
      Inj& e = pending_[i];
      if (e.t_ps <= t && !got[e.kind]) {
        got[e.kind] = true;
        switch (e.kind) {
          case 0:
            top_->inj_alu_en = 1;
            top_->inj_alu_xor = e.xorv;
            break;
          case 1:
            top_->inj_ir_en = 1;
            top_->inj_ir_xor = e.xorv;
            break;
          case 2:
            top_->seu_mem_en = 1;
            top_->seu_mem_sel = static_cast<uint8_t>(e.sel);
            top_->seu_mem_idx = static_cast<uint16_t>(e.idx);
            top_->seu_mem_bit = static_cast<uint8_t>(e.bit);
            break;
          case 3:
            top_->seu_reg_en = 1;
            top_->seu_reg_acc = e.xorv;
            top_->seu_reg_pc = static_cast<uint16_t>(e.pc_xor);
            break;
          case 4:
            top_->seu_ram_en = 1;
            top_->seu_ram_idx = static_cast<uint16_t>(e.idx);
            top_->seu_ram_bit = static_cast<uint8_t>(e.bit);
            break;
          default:
            break;
        }
        pending_.erase(pending_.begin() + static_cast<long>(i));
      } else {
        i++;
      }
    }
  }

  void on_core_rise() {
    // свет и светодиоды: накопление скважности
    for (int i = 0; i < 8; i++) led_cnt_[i] += (top_->led >> i) & 1;
    for (int d = 0; d < 4; d++) {
      if (!((top_->dig_n >> d) & 1)) {
        dig_cnt_[d]++;
        // запоминаем сегменты цифры (активный низкий)
        seg_last_[d] = static_cast<uint8_t>(~top_->seg_n);
      }
    }
    core_samples_++;
  }

  void on_pix_rise() {
    // захват кадра: de-активные строки и пиксели
    bool de = top_->vga_de;
    if (de) {
      if (!prev_de_) xcur_ = 0;
      if (xcur_ < 640 && ycur_ < 480) {
        size_t i = (static_cast<size_t>(ycur_) * 640 + xcur_) * 3;
        fb_[i] = top_->vga_r;
        fb_[i + 1] = top_->vga_g;
        fb_[i + 2] = top_->vga_b;
      }
      xcur_++;
    } else if (prev_de_) {
      act_px_ = xcur_;
      ycur_++;
      xcur_ = 0;
      if (ycur_ >= 480) {
        act_lines_ = ycur_;
        ycur_ = 0;
        frame_ready_ = true;
        frames_seen_++;
      }
    }
    prev_de_ = de;

    // измерение параметров развёртки по сигналам hs/vs (как делает монитор)
    pix_count_++;
    bool hs = top_->vga_hs_n, vs = top_->vga_vs_n;
    if (prev_hs_ && !hs) {
      if (have_hs_) line_period_ = pix_count_ - last_hs_fall_;
      have_hs_ = true;
      last_hs_fall_ = pix_count_;
      lines_in_frame_++;
      if (!vs) vs_low_lines_++;
    }
    if (!prev_hs_ && hs) hs_width_ = pix_count_ - last_hs_fall_;
    if (prev_vs_ && !vs) {
      if (have_vs_) {
        frame_lines_ = lines_in_frame_;
        frame_period_ps_ = t_ps_ - last_vs_fall_ps_;
      }
      have_vs_ = true;
      lines_in_frame_ = 0;
      last_vs_fall_ps_ = t_ps_;
      vs_low_lines_ = 0;
    }
    if (!prev_vs_ && vs) vs_width_ = vs_low_lines_;
    prev_hs_ = hs;
    prev_vs_ = vs;
  }

  void physics_step() {
    Obs o;
    double dt_s = (t_ps_ - last_phys_ps_) * 1e-12;
    if (dt_s <= 0) dt_s = P_.get("phys_dt_us") * 1e-6;
    o.dt_s = dt_s;
    uint64_t cyc = top_->dbg_cycles;
    uint32_t steps = top_->dbg_steps;
    uint32_t macc = top_->dbg_mem_acc;
    o.core_cycles = static_cast<double>(cyc - last_cycles_);
    o.alu_ops = static_cast<double>(static_cast<uint32_t>(steps - last_steps_));
    o.mem_acc = static_cast<double>(static_cast<uint32_t>(macc - last_macc_));
    double ns = std::max<uint64_t>(1, core_samples_);
    for (int i = 0; i < 8; i++) {
      o.led_duty[i] = led_cnt_[i] / ns;
      led_cnt_[i] = 0;
    }
    for (int d = 0; d < 4; d++) {
      o.dig_duty[d] = dig_cnt_[d] / ns;
      dig_cnt_[d] = 0;
    }
    for (int i = 0; i < 8; i++) led_last_[i] = o.led_duty[i];
    for (int d = 0; d < 4; d++) dig_last_[d] = o.dig_duty[d];
    core_samples_ = 0;
    last_cycles_ = cyc;
    last_steps_ = steps;
    last_macc_ = macc;

    Out out;
    phys_.step(o, out);
    last_ = out;
    last_phys_ps_ = t_ps_;
    // частота тактирования следует физике: дрейф PLL и команды set core_mhz
    core_half_ps_ = 1e12 / (2.0 * out.f_eff_mhz * 1e6);
    if (out.shutdown && !warned_shut_) {
      log_.put("WARN t_us=%.1f тепловое отключение: T=%.2f °C\n", now_us(), out.temp_c);
      warned_shut_ = true;
    }
    if (!out.shutdown) warned_shut_ = false;

    // физика -> входы платы
    top_->pwr_good = out.pwr_good ? 1 : 0;
    auto code12 = [](double x) {
      long v = std::lround(x);
      return static_cast<uint16_t>(std::clamp<long>(v, 0, 4095));
    };
    top_->adc_temp = code12((out.temp_c + 40.0) / 165.0 * 4095.0);
    top_->adc_vcc = code12(out.vcore_v / 1.0 * 4095.0);
    top_->adc_vio = code12(3.3 / 4.0 * 4095.0);

    // инжекции ошибок, равномерно по интервалу шага
    std::uniform_real_distribution<double> u(0.0, 1.0);
    for (int k = 0; k < out.n_alu_faults; k++) {
      Inj e{};
      e.t_ps = t_ps_ + static_cast<uint64_t>(u(rng_) * dt_s * 1e12);
      e.kind = 0;
      e.xorv = 1u << static_cast<int>(u(rng_) * 32.0);
      schedule(e);
      n_alu_faults_total_++;
    }
    for (int k = 0; k < out.n_seu; k++) {
      schedule_random_seu(t_ps_ + static_cast<uint64_t>(u(rng_) * dt_s * 1e12));
      n_seu_total_++;
    }
    if (out.condensation_risk && !warned_cond_) {
      log_.put("WARN t_us=%.1f конденсат: T=%.2f < точка росы+2=%.2f\n", now_us(), out.temp_c,
               out.dew_c + 2.0);
      warned_cond_ = true;
    }
    next_phys_ps_ = t_ps_ + static_cast<uint64_t>(dt_s * 1e12);
    phys_steps_++;
    if (phys_steps_ % 50 == 0) snapshot("step");
  }

 public:
  // SEU в случайное слово: DMEM (39 бит), IMEM (39 бит), RAM (64 бита)
  void schedule_random_seu(uint64_t t) {
    std::uniform_real_distribution<double> u(0.0, 1.0);
    double w = u(rng_) * (4096.0 * 39 * 2 + 8192.0 * 64);
    Inj e{};
    e.t_ps = t;
    if (w < 4096.0 * 39) {
      e.kind = 2;
      e.sel = 0;
      e.idx = static_cast<uint32_t>(u(rng_) * 4096.0);
      e.bit = static_cast<int>(u(rng_) * 39.0);
    } else if (w < 4096.0 * 39 * 2) {
      e.kind = 2;
      e.sel = 1;
      e.idx = static_cast<uint32_t>(u(rng_) * 4096.0);
      e.bit = static_cast<int>(u(rng_) * 39.0);
    } else {
      e.kind = 4;
      e.idx = static_cast<uint32_t>(u(rng_) * 8192.0);
      e.bit = static_cast<int>(u(rng_) * 64.0);
    }
    schedule(e);
  }

 private:
  Vtriada_board_top* top_;
  VerilatedContext* ctx_;
  VerilatedFstC* tfp_;
  Params& P_;
  std::mt19937_64& rng_;
  Log& log_;
  Physics phys_;

  double core_half_ps_ = 2500, pix_half_ps_ = 19861, pix_acc_ = 0;
  uint64_t t_ps_ = 0, next_core_ps_ = 0, next_pix_ps_ = 0, next_phys_ps_ = 0;
  uint64_t last_phys_ps_ = 0;
  bool core_lvl_ = false, pix_lvl_ = false;
  std::vector<Inj> pending_;

  // VGA
  std::vector<uint8_t> fb_;
  bool frame_ready_ = false, prev_de_ = false;
  int xcur_ = 0, ycur_ = 0;
  uint64_t frames_seen_ = 0;
  // измеренные параметры развёртки
  uint64_t pix_count_ = 0, last_hs_fall_ = 0, line_period_ = 0, hs_width_ = 0;
  uint64_t lines_in_frame_ = 0, frame_lines_ = 0, vs_low_lines_ = 0, vs_width_ = 0;
  uint64_t last_vs_fall_ps_ = 0, frame_period_ps_ = 0;
  int act_px_ = 0, act_lines_ = 0;
  bool have_hs_ = false, have_vs_ = false, prev_hs_ = true, prev_vs_ = true;
  bool warned_shut_ = false;

  // свет
  uint64_t led_cnt_[8] = {0, 0, 0, 0, 0, 0, 0, 0};
  uint64_t dig_cnt_[4] = {0, 0, 0, 0};
  double led_last_[8] = {0, 0, 0, 0, 0, 0, 0, 0};
  double dig_last_[4] = {0, 0, 0, 0};
  uint8_t seg_last_[4] = {0, 0, 0, 0};
  uint64_t core_samples_ = 0;
  uint64_t last_cycles_ = 0, last_macc_ = 0;
  uint32_t last_steps_ = 0;
  uint64_t phys_steps_ = 0;
  bool warned_cond_ = false;

 public:
  uint64_t frames_seen() const { return frames_seen_; }
};

// ---- фотография платы ----
static void save_photo(Board& b, Params& P, Log& lg, const std::string& path) {
  const int W = 800, H = 640;
  Img img(W, H);
  // фон: тёмная текстолитовая плата
  for (int y = 0; y < H; y++)
    for (int x = 0; x < W; x++) img.add(x, y, 0.010f, 0.016f, 0.012f);
  float tfilm = static_cast<float>(b.last_.t_film);
  float gain = static_cast<float>(P.get("monitor_gain"));
  std::mt19937_64 rng(12345);
  draw_monitor(img, b.fb(), 80, 40, tfilm, gain, static_cast<float>(P.get("exposure_photons")), rng);

  // светодиоды: скважность * ток * пыль * тепло
  float eff = static_cast<float>(1.0 - 0.004 * (b.last_.temp_c - 25.0));
  for (int i = 0; i < 8; i++) {
    float duty = static_cast<float>(b.led_duty_last(i));
    float inten = duty * tfilm * eff * 2.5f;
    draw_led(img, 130 + i * 60, 600, 9, inten, 1.0f, 0.22f, 0.10f);
  }
  // семисегментный индикатор
  for (int d = 0; d < 4; d++) {
    float duty = static_cast<float>(b.dig_duty(d));
    float inten = duty * tfilm * eff * 2.0f;
    draw_digit(img, 430 + d * 80, 560, 50, 80, b.seg_last(d) & 0x7Fu, false, inten, 1.0f, 0.2f, 0.12f);
  }
  bloom(img, 6, 0.35f, 0.25f);
  auto rgb = to_rgb8(img, static_cast<float>(P.get("tonemap_exposure")));
  if (!pngw::write_png(path, W, H, rgb)) lg.put("ERR не записан PNG: %s\n", path.c_str());
  else lg.put("FRAME %s\n", path.c_str());
}

// ---- сценарии ----
static void run_scenario(Board& b, Params& P, Log& lg, const std::string& scn_path,
                         const std::string& out_dir, std::mt19937_64& rng) {
  std::ifstream in(scn_path);
  if (!in) throw std::runtime_error("нет сценария: " + scn_path);
  std::string line;
  int lineno = 0;
  auto hex = [](const std::string& s) { return static_cast<uint64_t>(std::stoull(s, nullptr, 0)); };
  while (std::getline(in, line)) {
    lineno++;
    size_t h = line.find('#');
    if (h != std::string::npos) line = line.substr(0, h);
    line = trim(line);
    if (line.empty()) continue;
    std::istringstream ss(line);
    std::string cmd;
    ss >> cmd;
    std::vector<std::string> a;
    std::string t;
    while (ss >> t) a.push_back(t);
    lg.put("CMD %d %s\n", lineno, line.c_str());

    if (cmd == "power") {
      bool on = !a.empty() && a[0] == "on";
      b.phys().power(on);
      lg.put("OK power %s\n", on ? "on" : "off");
    } else if (cmd == "wait") {
      b.run_us(std::stod(a.at(0)));
      lg.put("OK wait t_us=%.1f\n", b.now_us());
    } else if (cmd == "reset") {
      b.press_reset();
      lg.put("OK reset t_us=%.1f\n", b.now_us());
    } else if (cmd == "write") {
      uint64_t v = hex(a.at(1));
      bool ok = b.write64(static_cast<uint32_t>(hex(a.at(0))), v);
      if (!ok) lg.put("ERR write %s\n", a[0].c_str());
    } else if (cmd == "write32") {
      bool ok = b.write32(static_cast<uint32_t>(hex(a.at(0))), static_cast<uint32_t>(hex(a.at(1))));
      if (!ok) lg.put("ERR write32 %s\n", a[0].c_str());
    } else if (cmd == "read") {
      uint64_t v = 0;
      uint32_t ad = static_cast<uint32_t>(hex(a.at(0)));
      if (b.read64(ad, v)) lg.put("RD 0x%08X 0x%016" PRIX64 "\n", ad, v);
      else lg.put("RDERR 0x%08X\n", ad);
    } else if (cmd == "run" || cmd == "step" || cmd == "halt") {
      uint32_t v = cmd == "run" ? 1u : (cmd == "step" ? 2u : 4u);
      if (!b.write32(A_CORE_CTRL, v)) lg.put("ERR ctrl %s\n", cmd.c_str());
    } else if (cmd == "waithalt") {
      double max_us = a.empty() ? 1e6 : std::stod(a[0]);
      double t0 = b.now_us();
      while (!b.halted() && b.now_us() - t0 < max_us) b.run_us(10.0);
      uint64_t cyc = b.last_cycles_now();
      int code = b.halt_code();
      lg.put("HALT code=%d name=%s steps=%u pc=%u acc=0x%08X ans=%s ans_valid=%d "
             "cycles=%" PRIu64 " t_us=%.1f running=%d\n",
             code, HALT_NAMES[code & 15], b.steps_now(), b.pc_now(), b.acc_now(),
             b.ans_valid_now() ? "ok" : "none", b.ans_valid_now() ? 1 : 0, cyc, b.now_us(),
             b.halted() ? 0 : 1);
      lg.put("ANS 0x%08X\n", b.ans_now());
    } else if (cmd == "kernel") {
      uint32_t sel = static_cast<uint32_t>(hex(a.at(0)));
      uint64_t pay = hex(a.at(1));
      uint64_t mul = hex(a.at(2));
      uint32_t cont = a.size() > 3 ? static_cast<uint32_t>(hex(a[3])) : 0;
      b.write32(A_KER_SEL, sel);
      b.write64(A_KER_PAYLOAD, pay);
      b.write64(A_KER_MULT, mul);
      b.write32(A_KER_CTRL, 1u | (cont << 1));
      lg.put("OK kernel sel=%u\n", sel);
    } else if (cmd == "renderwait") {
      double max_us = a.empty() ? 200000.0 : std::stod(a[0]);
      double t0 = b.now_us();
      while (b.kernel_busy() && b.now_us() - t0 < max_us) b.run_us(20.0);
      lg.put("OK render busy=%d frames=%u t_us=%.1f\n", b.kernel_busy() ? 1 : 0,
             b.ker_frames_now(), b.now_us());
    } else if (cmd == "frame") {
      std::string name = a.empty() ? "frame" : a[0];
      b.clear_frame_ready();
      double t0 = b.now_us();
      while (!b.frame_ready() && b.now_us() - t0 < 40000.0) b.run_us(100.0);
      if (!b.frame_ready()) {
        lg.put("ERR кадр не получен: %s\n", name.c_str());
      } else {
        fs::create_directories(out_dir + "/frames");
        save_photo(b, P, lg, out_dir + "/frames/" + name + ".png");
      }
    } else if (cmd == "vgacheck") {
      // ждём три кадра развёртки и печатаем измеренные параметры
      uint64_t f0 = b.frames_seen();
      double t0 = b.now_us();
      while (b.frames_seen() < f0 + 3 && b.now_us() - t0 < 80000.0) b.run_us(200.0);
      b.print_vga(lg);
    } else if (cmd == "dumpfb") {
      // сохранить захваченный кадр 640x480 RGB8 в файл (для сверки с видеопамятью)
      std::string name = a.empty() ? "fb" : a[0];
      b.clear_frame_ready();
      double t0 = b.now_us();
      while (!b.frame_ready() && b.now_us() - t0 < 60000.0) b.run_us(100.0);
      if (!b.frame_ready()) {
        lg.put("ERR кадр не получен: %s\n", name.c_str());
      } else {
        fs::create_directories(out_dir);
        FILE* fo = fopen((out_dir + "/" + name + ".rgb").c_str(), "wb");
        if (fo) {
          fwrite(b.fb().data(), 1, b.fb().size(), fo);
          fclose(fo);
          lg.put("OK dumpfb %s\n", name.c_str());
        } else {
          lg.put("ERR не записан файл кадра\n");
        }
      }
    } else if (cmd == "dust") {
      b.phys().set_dust(std::stod(a.at(0)));
      lg.put("OK dust=%.4f\n", b.phys().dust());
    } else if (cmd == "humidity") {
      b.phys().set_rh(std::stod(a.at(0)));
      lg.put("OK rh=%s\n", a.at(0).c_str());
    } else if (cmd == "set") {
      P.set(a.at(0), std::stod(a.at(1)));
      lg.put("OK set %s=%s\n", a[0].c_str(), a[1].c_str());
    } else if (cmd == "seu") {
      int n = std::stoi(a.at(0));
      for (int i = 0; i < n; i++) b.schedule_random_seu(b.now_ps() + 1000 + i * 1000);
      lg.put("OK seu n=%d\n", n);
    } else if (cmd == "alu_fault") {
      Inj e{};
      e.t_ps = b.now_ps() + 1;
      e.kind = 0;
      e.xorv = static_cast<uint32_t>(hex(a.at(0)));
      b.schedule(e);
      lg.put("OK alu_fault xor=0x%08X\n", e.xorv);
    } else if (cmd == "dip") {
      b.set_dip(static_cast<uint8_t>(hex(a.at(0))));
      lg.put("OK dip=0x%02X\n", static_cast<unsigned>(hex(a.at(0))));
    } else if (cmd == "btn") {
      int idx = a.at(0) == "run" ? 0 : (a.at(0) == "step" ? 1 : 2);
      b.press_btn(idx, std::stod(a.at(1)));
      lg.put("OK btn %s\n", a[0].c_str());
    } else if (cmd == "flip") {
      // точечный переворот бита: flip dmem|imem|ram <индекс> <бит>
      Inj e{};
      e.t_ps = b.now_ps() + 1;
      std::string sel = a.at(0);
      e.idx = static_cast<uint32_t>(hex(a.at(1)));
      e.bit = static_cast<int>(hex(a.at(2)));
      if (sel == "ram") {
        e.kind = 4;
      } else {
        e.kind = 2;
        e.sel = sel == "imem" ? 1 : 0;
      }
      b.schedule(e);
      b.run_us(1.0);
      lg.put("OK flip %s idx=%u bit=%d\n", sel.c_str(), e.idx, e.bit);
    } else if (cmd == "dumpvram") {
      // дамп видеопамяти: n 64-битных слов, строки "VW <i> <hex>"
      uint32_t n = static_cast<uint32_t>(hex(a.at(0)));
      for (uint32_t i = 0; i < n; i++) {
        uint64_t v = 0;
        if (!b.read64(A_VRAM + 8 * i, v)) {
          lg.put("VWERR %u\n", i);
          break;
        }
        lg.put("VW %u 0x%016" PRIX64 "\n", i, v);
      }
    } else if (cmd == "sysid") {
      uint64_t v = 0;
      b.read64(A_SYS_ID, v);
      lg.put("SYSID 0x%016" PRIX64 "\n", v);
    } else if (cmd == "print") {
      b.snapshot(a.empty() ? "print" : a[0].c_str());
    } else if (cmd == "snapshot_phys") {
      b.snapshot("snap");
    } else {
      lg.put("ERR неизвестная команда (строка %d): %s\n", lineno, cmd.c_str());
    }
  }
  (void)out_dir;
}

int main(int argc, char** argv) {
  Verilated::commandArgs(argc, argv);
  Options opt;
  for (int i = 1; i < argc; i++) {
    std::string s = argv[i];
    auto next = [&]() -> std::string {
      if (i + 1 >= argc) throw std::runtime_error("нет значения для " + s);
      return argv[++i];
    };
    if (s == "--cfg") opt.cfg = next();
    else if (s == "--scn") opt.scn = next();
    else if (s == "--out") opt.out = next();
    else if (s == "--trace") opt.trace = next() != "0";
    else if (s == "--seed") opt.seed = std::stoull(next());
    else if (s == "--set") opt.sets.push_back(next());
    else { fprintf(stderr, "неизвестный параметр: %s\n", s.c_str()); return 2; }
  }

  fs::create_directories(opt.out);
  Log lg;
  std::string logp = opt.out + "/log.txt";
  lg.f = fopen(logp.c_str(), "w");

  Params P;
  try {
    load_ini(P, opt.cfg);
  } catch (const std::exception& e) {
    lg.put("ERR %s\n", e.what());
    return 2;
  }
  for (const auto& kv : opt.sets) {
    size_t eq = kv.find('=');
    if (eq != std::string::npos) P.set(kv.substr(0, eq), std::stod(kv.substr(eq + 1)));
  }

  std::mt19937_64 rng(opt.seed);

  VerilatedContext* ctx = new VerilatedContext;
  ctx->commandArgs(argc, argv);
  ctx->randSeed(static_cast<int>(opt.seed & 0x7FFFFFFF));
  ctx->randReset(2);
  if (opt.trace) ctx->traceEverOn(true);
  Vtriada_board_top* top = new Vtriada_board_top{ctx};
  VerilatedFstC* tfp = nullptr;
  if (opt.trace) {
    tfp = new VerilatedFstC;
    top->trace(tfp, 99);
    tfp->open((opt.out + "/trace.fst").c_str());
  }

  // исходные уровни входов: питание выключено, кнопки отпущены
  top->clk_core = 0;
  top->clk_pix = 0;
  top->pwr_good = 0;
  top->btn_rst = 0;
  top->btn_in = 0;
  top->dip_in = 0;
  top->adc_temp = 0;
  top->adc_vcc = 0;
  top->adc_vio = 0;
  top->gpio_pins_in = 0;
  top->h_req = 0;
  top->h_we = 0;
  top->h_addr = 0;
  top->h_wdata = 0;
  top->h_be = 0;
  top->inj_alu_en = 0;
  top->inj_alu_xor = 0;
  top->inj_ir_en = 0;
  top->inj_ir_xor = 0;
  top->seu_mem_en = 0;
  top->seu_mem_sel = 0;
  top->seu_mem_idx = 0;
  top->seu_mem_bit = 0;
  top->seu_reg_en = 0;
  top->seu_reg_acc = 0;
  top->seu_reg_pc = 0;
  top->seu_ram_en = 0;
  top->seu_ram_idx = 0;
  top->seu_ram_bit = 0;
  top->eval();

  Board board(top, ctx, tfp, P, rng, lg);
  lg.put("START cfg=%s seed=%" PRIu64 " trace=%d\n", opt.cfg.c_str(), opt.seed, opt.trace ? 1 : 0);

  int rc = 0;
  try {
    if (!opt.scn.empty()) run_scenario(board, P, lg, opt.scn, opt.out, rng);
    lg.put("DONE t_us=%.1f alu_faults=%" PRIu64 " seu=%" PRIu64 "\n", board.now_us(),
           board.n_alu_faults_total_, board.n_seu_total_);
  } catch (const std::exception& e) {
    lg.put("ERR %s\n", e.what());
    rc = 1;
  }

  if (tfp) {
    tfp->close();
    delete tfp;
  }
  top->final();
  delete top;
  delete ctx;
  if (lg.f) fclose(lg.f);
  return rc;
}
