// =============================================================================
// render.hpp — "фотография" платы: монитор (VGA-кадр) с пылью и шумом фотонов,
// светодиоды и семисегментный индикатор с их реальной скважностью, свечение (bloom).
// Вход — линейная яркость (физика света), выход — sRGB PNG.
// =============================================================================
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <random>
#include <vector>

struct Img {
  int w = 0, h = 0;
  std::vector<float> px;   // линейный RGB, interleaved
  Img() = default;
  Img(int W, int H) : w(W), h(H), px(static_cast<size_t>(W) * H * 3, 0.0f) {}
  void add(int x, int y, float r, float g, float b) {
    if (x < 0 || y < 0 || x >= w || y >= h) return;
    size_t i = (static_cast<size_t>(y) * w + x) * 3;
    px[i] += r;
    px[i + 1] += g;
    px[i + 2] += b;
  }
};

inline float srgb_to_lin(float v) { return std::pow(std::max(0.0f, std::min(1.0f, v)), 2.2f); }

// монитор: кадр 640x480 RGB8 -> линейная яркость с пылью и шумом фотонов
inline void draw_monitor(Img& img, const std::vector<uint8_t>& fb, int ox, int oy,
                         float t_film, float gain, float exposure_photons,
                         std::mt19937_64& rng) {
  std::normal_distribution<float> nd(0.0f, 1.0f);
  for (int y = 0; y < 480; y++) {
    for (int x = 0; x < 640; x++) {
      size_t i = (static_cast<size_t>(y) * 640 + x) * 3;
      float r = srgb_to_lin(fb[i] / 255.0f), g = srgb_to_lin(fb[i + 1] / 255.0f),
            b = srgb_to_lin(fb[i + 2] / 255.0f);
      float k = gain * t_film;
      r *= k; g *= k; b *= k;
      // шум фотонов: относительная ошибка ~ 1/sqrt(N), N = яркость * экспозиция
      float lum = 0.3f * r + 0.59f * g + 0.11f * b;
      float n = nd(rng) * std::sqrt(std::max(lum, 1e-6f) * exposure_photons) / exposure_photons;
      img.add(ox + x, oy + y, std::max(0.0f, r + n * r), std::max(0.0f, g + n * g),
              std::max(0.0f, b + n * b));
    }
  }
}

// светодиод: диск с мягким краем, яркость — линейная интенсивность
inline void draw_led(Img& img, int cx, int cy, int rad, float inten, float r0, float g0, float b0) {
  for (int dy = -3 * rad; dy <= 3 * rad; dy++) {
    for (int dx = -3 * rad; dx <= 3 * rad; dx++) {
      float d = std::sqrt(static_cast<float>(dx * dx + dy * dy)) / rad;
      float core = d < 1.0f ? 1.0f : 0.0f;
      float glow = std::exp(-d * d * 0.8f) * 0.35f;
      float a = inten * (core + glow);
      img.add(cx + dx, cy + dy, a * r0, a * g0, a * b0);
    }
  }
}

// семисегментная цифра: сегменты a..g (бит 0..6), точка dp
inline void draw_digit(Img& img, int x0, int y0, int w, int h, unsigned seg, bool dp,
                       float inten, float r0, float g0, float b0) {
  const int t = std::max(3, w / 6);
  auto rect = [&](int x, int y, int rw, int rh, bool on) {
    if (!on) return;
    for (int yy = y; yy < y + rh; yy++)
      for (int xx = x; xx < x + rw; xx++) img.add(xx, yy, inten * r0, inten * g0, inten * b0);
  };
  rect(x0 + t, y0, w - 2 * t, t, seg & 0x01);                       // a
  rect(x0 + w - t, y0 + t, t, (h - 3 * t) / 2, seg & 0x02);         // b
  rect(x0 + w - t, y0 + h / 2 + t / 2, t, (h - 3 * t) / 2, seg & 0x04); // c
  rect(x0 + t, y0 + h - t, w - 2 * t, t, seg & 0x08);               // d
  rect(x0, y0 + h / 2 + t / 2, t, (h - 3 * t) / 2, seg & 0x10);     // e
  rect(x0, y0 + t, t, (h - 3 * t) / 2, seg & 0x20);                 // f
  rect(x0 + t, y0 + h / 2 - t / 2, w - 2 * t, t, seg & 0x40);       // g
  if (dp) rect(x0 + w + t / 2, y0 + h - t, t, t, 1u);
}

// свечение: размытие ярких областей и добавление к изображению
inline void bloom(Img& img, int radius, float strength, float threshold) {
  std::vector<float> bright(img.px.size());
  for (size_t i = 0; i < img.px.size(); i += 3) {
    float lum = 0.3f * img.px[i] + 0.59f * img.px[i + 1] + 0.11f * img.px[i + 2];
    float e = std::max(0.0f, lum - threshold);
    bright[i] = bright[i + 1] = bright[i + 2] = e;
  }
  // двухпроходный box-blur по строкам и столбцам
  std::vector<float> tmp(bright.size(), 0.0f), out(bright.size(), 0.0f);
  const int W = img.w, H = img.h;
  for (int y = 0; y < H; y++) {
    for (int x = 0; x < W; x++) {
      float s = 0.0f;
      int n = 0;
      for (int k = -radius; k <= radius; k++) {
        int xx = x + k;
        if (xx < 0 || xx >= W) continue;
        s += bright[(static_cast<size_t>(y) * W + xx) * 3];
        n++;
      }
      tmp[(static_cast<size_t>(y) * W + x) * 3] = s / n;
    }
  }
  for (int y = 0; y < H; y++) {
    for (int x = 0; x < W; x++) {
      float s = 0.0f;
      int n = 0;
      for (int k = -radius; k <= radius; k++) {
        int yy = y + k;
        if (yy < 0 || yy >= H) continue;
        s += tmp[(static_cast<size_t>(yy) * W + x) * 3];
        n++;
      }
      float v = s / n * strength;
      size_t i = (static_cast<size_t>(y) * W + x) * 3;
      out[i] = out[i + 1] = out[i + 2] = v;
    }
  }
  for (size_t i = 0; i < img.px.size(); i++) img.px[i] += out[i];
}

// тоновая карта и гамма: 1 - exp(-экспозиция * L), затем sRGB
inline std::vector<uint8_t> to_rgb8(const Img& img, float exposure) {
  std::vector<uint8_t> out(static_cast<size_t>(img.w) * img.h * 3);
  for (size_t i = 0; i < out.size(); i++) {
    float l = 1.0f - std::exp(-exposure * img.px[i]);
    float s = std::pow(std::max(0.0f, std::min(1.0f, l)), 1.0f / 2.2f);
    out[i] = static_cast<uint8_t>(std::lround(s * 255.0f));
  }
  return out;
}
