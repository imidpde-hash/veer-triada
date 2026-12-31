// =============================================================================
// physics.hpp — модели физики виртуальной платы (шаг dt, обратная связь с RTL).
//   Тепло:    C dT/dt = P - (T - T_amb)/R_th_eff,  R_th_eff = R_th (1 + k_dust_th * m_пыли)
//   Мощность: P = P_dyn(f, активность) + P_leak(T) + P_LED + P_disp,
//             P_leak удваивается каждые 14 °C (положительная обратная связь: нагрев -> утечка)
//   Питание:  V_core = V_цель - I * R_pdn; потеря питания (гистерезис) -> сброс платы
//   Защита:   T >= t_shutdown_c -> отключение питания (защёлка), возврат после остывания и
//             перезапуска питания (T <= t_resume_c)
//   Тайминг:  t_path(T, V) = t0 (1 + tc (T-25)) (V_nom / V)^1.3
//             запас = T_clk - t_path; шум задержки sigma = sqrt(джиттер^2 + шум_задержки^2)
//             вероятность ошибки на операцию p = 0.5 erfc(запас / (sqrt(2) sigma))  (гауссов хвост)
//             ошибки вносятся в результат ALU (XOR одного бита)
//   Радиация: SEU по битам памяти, Пуассон с интенсивностью seu_rate * scale * bits * dt
//   Пыль:     накопление мг/см²; T_film = exp(-k_abs * m); R_th растёт
//   Влажность: точка росы (формула Магнуса); риск конденсата при T < T_dew + 2
// Все параметры — в config/board_default.ini (ключ = значение).
// =============================================================================
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <map>
#include <random>
#include <stdexcept>
#include <string>

struct Params {
  std::map<std::string, double> v;
  double get(const std::string& k) const {
    auto it = v.find(k);
    if (it == v.end()) throw std::runtime_error("нет параметра: " + k);
    return it->second;
  }
  void set(const std::string& k, double x) { v[k] = x; }
  bool has(const std::string& k) const { return v.count(k) != 0; }
};

// что физика получает от RTL за шаг
struct Obs {
  double dt_s = 0;
  double core_cycles = 0;   // тактов ядра выполнено (ядро работает)
  double alu_ops = 0;       // выполнено команд (ALU-операций)
  double mem_acc = 0;       // обращений к памяти за шаг
  double led_duty[8] = {0, 0, 0, 0, 0, 0, 0, 0};   // доля времени включённого светодиода
  double dig_duty[4] = {0, 0, 0, 0};               // доля времени включённой цифры
};

// решения физики для RTL и наблюдателя
struct Out {
  bool pwr_good = false;
  bool shutdown = false;       // сработала тепловая защита
  double temp_c = 25, vcore_v = 0, p_w = 0, dust_mg = 0, t_film = 1, r_th_eff = 0;
  double dew_c = 0;
  bool condensation_risk = false;
  int n_alu_faults = 0;        // запланировано инжекций в ALU на шаг
  int n_seu = 0;               // запланировано SEU на шаг
  double p_err = 0;            // вероятность ошибки на операцию
  double slack_ns = 0;
  double t_path_ns = 0;
  double f_eff_mhz = 0;
};

// распределение Пуассона: Кнут для малых λ, нормальное приближение для больших
inline int poisson(std::mt19937_64& rng, double lam) {
  if (lam <= 0) return 0;
  if (lam > 40) {
    std::normal_distribution<double> nd(lam, std::sqrt(lam));
    double x = nd(rng);
    return x < 0 ? 0 : static_cast<int>(std::llround(x));
  }
  double l = std::exp(-lam), p = 1.0;
  int k = 0;
  std::uniform_real_distribution<double> u(0.0, 1.0);
  do {
    k++;
    p *= u(rng);
  } while (p > l);
  return k - 1;
}

class Physics {
 public:
  Physics(const Params& p, std::mt19937_64& rng) : P(p), rng_(rng) {
    T_ = P.get("t_amb_c");
    dust_ = 0.0;
  }

  // включение / выключение питания (плавное нарастание / спад)
  void power(bool on) { power_on_ = on; }
  bool power_on() const { return power_on_; }
  void set_dust(double mg_cm2) { dust_ = mg_cm2; }
  double dust() const { return dust_; }
  void set_rh(double pct) { rh_ = pct; }
  double temp() const { return T_; }
  double vtgt() const { return Vt_; }
  bool shutdown() const { return shutdown_; }

  // шаг физики
  void step(const Obs& o, Out& out) {
    const double dt = o.dt_s;
    const double ln2 = std::log(2.0);
    const double T_amb = P.get("t_amb_c");
    const double f0 = P.get("core_mhz");
    const double v_nom = P.get("v_nom");
    const double r_pdn = P.get("r_pdn_ohm");

    // частота с дрейфом PLL от температуры
    double f_eff = f0 * (1.0 + P.get("clk_tc_ppm_per_c") * 1e-6 * (T_ - 25.0));
    // тепло и мощность
    double act = o.core_cycles / std::max(1e-12, dt * f0 * 1e6);
    if (act > 1.0) act = 1.0;
    double p_dyn = P.get("p_dyn_w_per_mhz") * f_eff * (0.2 + 0.8 * act);
    double p_leak = P.get("p_leak0_w") * std::exp(ln2 * (T_ - 25.0) / 14.0);
    double p_led = 0;
    for (int i = 0; i < 8; i++) p_led += o.led_duty[i];
    p_led *= P.get("led_i_max_ma") * 1e-3 * P.get("led_vf_v");
    double p_disp = 0;
    for (int i = 0; i < 4; i++) p_disp += o.dig_duty[i];
    p_disp *= 0.02;
    double p = p_dyn + p_leak + p_led + p_disp;

    double r_eff = P.get("r_th_c_per_w") * (1.0 + P.get("k_dust_th") * dust_);
    double dTdt = (p - (T_ - T_amb) / r_eff) / P.get("c_th_j_per_c");
    T_ += dTdt * dt;

    // тепловая защита: защёлка, снимается остыванием при выключенном питании
    if (!shutdown_ && T_ >= P.get("t_shutdown_c")) shutdown_ = true;
    if (shutdown_ && !power_on_ && T_ <= P.get("t_resume_c")) shutdown_ = false;

    // питание: цель нарастает или спадает, на шине — падение I*R
    double ramp_s = P.get("ramp_us") * 1e-6;
    if (power_on_) Vt_ = std::min(v_nom, Vt_ + v_nom * dt / ramp_s);
    else           Vt_ = std::max(0.0, Vt_ - v_nom * dt / (ramp_s * 0.5));
    double I = p / std::max(0.3, Vt_);
    Vcore_ = std::max(0.0, Vt_ - I * r_pdn);
    if (pwr_good_ && Vcore_ < P.get("v_off")) pwr_good_ = false;
    if (!pwr_good_ && power_on_ && !shutdown_ && Vcore_ >= P.get("v_on")) pwr_good_ = true;
    if (!power_on_ || shutdown_) pwr_good_ = false;

    // тайминг: гауссов хвост вероятности нарушения установки
    double t_path = P.get("t0_path_ns") * (1.0 + P.get("tc_path_per_c") * (T_ - 25.0)) *
                    std::pow(v_nom / std::max(0.3, Vcore_), 1.3);
    double t_clk = 1e3 / f_eff;
    double jit_ns = P.get("clk_jitter_ps") * 1e-3;
    double noise_ns = P.get("delay_noise_ps") * 1e-3;
    double sigma_ns = std::sqrt(jit_ns * jit_ns + noise_ns * noise_ns);
    double slack = t_clk - t_path;
    double p_err = 0.5 * std::erfc(slack / (std::sqrt(2.0) * sigma_ns));

    int n_alu = 0, n_seu = 0;
    if (pwr_good_ && P.get("fault_enable") > 0.5) {
      n_alu = poisson(rng_, p_err * o.alu_ops);
    }
    if (pwr_good_) {
      const double bits = 4096.0 * 39 * 2 + 8192.0 * 64;   // DMEM + IMEM (с ECC) + RAM
      double lam = P.get("seu_rate_bit_s") * P.get("seu_scale") * bits * dt;
      n_seu = poisson(rng_, lam);
    }

    // пыль и влажность
    dust_ += P.get("dust_rate_mg_cm2_day") * dt / 86400.0;
    double a = 17.62, b = 243.12;
    double alpha = std::log(std::max(1.0, rh_) / 100.0) + a * T_amb / (b + T_amb);
    double t_dew = b * alpha / (a - alpha);

    out.pwr_good = pwr_good_;
    out.shutdown = shutdown_;
    out.temp_c = T_;
    out.vcore_v = Vcore_;
    out.p_w = p;
    out.dust_mg = dust_;
    out.t_film = std::exp(-P.get("k_abs_cm2_mg") * dust_);
    out.r_th_eff = r_eff;
    out.dew_c = t_dew;
    out.condensation_risk = (T_ < t_dew + 2.0);
    out.n_alu_faults = n_alu;
    out.n_seu = n_seu;
    out.p_err = p_err;
    out.slack_ns = slack;
    out.t_path_ns = t_path;
    out.f_eff_mhz = f_eff;
  }

 private:
  const Params& P;
  std::mt19937_64& rng_;
  double T_ = 25, Vt_ = 0, Vcore_ = 0, dust_ = 0, rh_ = 45;
  bool power_on_ = false, pwr_good_ = false, shutdown_ = false;
};
