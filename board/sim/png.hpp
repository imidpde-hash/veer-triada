// =============================================================================
// png.hpp — минимальный кодировщик PNG (RGB, 8 бит, фильтр 0) на zlib.
// =============================================================================
#pragma once
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
#include <zlib.h>

namespace pngw {

inline void put_be32(std::vector<uint8_t>& v, uint32_t x) {
  v.push_back(static_cast<uint8_t>(x >> 24));
  v.push_back(static_cast<uint8_t>(x >> 16));
  v.push_back(static_cast<uint8_t>(x >> 8));
  v.push_back(static_cast<uint8_t>(x));
}

inline void write_chunk(FILE* f, const char* type, const std::vector<uint8_t>& data) {
  std::vector<uint8_t> len;
  put_be32(len, static_cast<uint32_t>(data.size()));
  fwrite(len.data(), 1, len.size(), f);
  std::vector<uint8_t> buf;
  buf.insert(buf.end(), reinterpret_cast<const uint8_t*>(type),
             reinterpret_cast<const uint8_t*>(type) + 4);
  buf.insert(buf.end(), data.begin(), data.end());
  fwrite(buf.data(), 1, buf.size(), f);
  std::vector<uint8_t> crc;
  put_be32(crc, static_cast<uint32_t>(crc32(0L, buf.data(), static_cast<uInt>(buf.size()))));
  fwrite(crc.data(), 1, crc.size(), f);
}

// rgb — w*h*3 байт, построчно
inline bool write_png(const std::string& path, int w, int h, const std::vector<uint8_t>& rgb) {
  std::vector<uint8_t> raw;
  raw.reserve(static_cast<size_t>(h) * (static_cast<size_t>(w) * 3 + 1));
  for (int y = 0; y < h; y++) {
    raw.push_back(0);  // фильтр "None"
    const auto* row = rgb.data() + static_cast<size_t>(y) * w * 3;
    raw.insert(raw.end(), row, row + static_cast<size_t>(w) * 3);
  }
  uLongf clen = compressBound(static_cast<uLong>(raw.size()));
  std::vector<uint8_t> comp(clen);
  if (compress2(comp.data(), &clen, raw.data(), static_cast<uLong>(raw.size()), 6) != Z_OK)
    return false;
  comp.resize(clen);
  FILE* f = fopen(path.c_str(), "wb");
  if (!f) return false;
  const uint8_t sig[8] = {137, 80, 78, 71, 13, 10, 26, 10};
  fwrite(sig, 1, 8, f);
  std::vector<uint8_t> ihdr;
  put_be32(ihdr, static_cast<uint32_t>(w));
  put_be32(ihdr, static_cast<uint32_t>(h));
  ihdr.push_back(8);   // глубина
  ihdr.push_back(2);   // RGB
  ihdr.push_back(0);   // сжатие
  ihdr.push_back(0);   // фильтр
  ihdr.push_back(0);   // чересстрочность
  write_chunk(f, "IHDR", ihdr);
  write_chunk(f, "IDAT", comp);
  write_chunk(f, "IEND", std::vector<uint8_t>());
  fclose(f);
  return true;
}

}  // namespace pngw
