"""Эталон пиксельных ядер (побитово) — формулы из прототипа triada_systemverilog_verilator_digital_twin.tsx
(функция executeDpiCKernel) и их реализация в rtl/video/pixel_engine.sv."""
M64 = (1 << 64) - 1
M32 = (1 << 32) - 1


def kernel_rgba(sel, raw, mul, cyc, x, y):
    if sel == 0:  # triada_hash
        st = (raw * mul + 0x14057B7EF767814F) & M64
        st ^= ((cyc & M32) << 16) | (x << 8) | y
        st &= M64
        r = ((st >> 24) & 0xFF) ^ ((x * 4) & 0xFF)
        g = ((st >> 16) & 0xFF) ^ ((y * 7) & 0xFF)
        b = (((st >> 8) & 0xFF) + ((cyc * 3) & 0xFF)) & 0xFF
        return (r << 24) | (g << 16) | (b << 8) | 0xFF
    if sel == 1:  # interference wave
        dx = x - 32
        dy = y - 18
        dsq = dx * dx + dy * dy
        phase = (dsq * 4 - cyc * 9 + (raw & 0xFF)) & M32
        r = (phase & 0xFF) ^ ((x * 3) & 0xFF)
        g = ((phase >> 2) ^ (dsq & 0xFF)) & 0xFF
        b = (255 - (phase & 0xFF)) & 0xFF
        return (r << 24) | (g << 16) | (b << 8) | 0xFF
    # sbox: лавинное перемешивание SplitMix64
    idx = x + 64 * y
    seed = (raw ^ ((idx * mul) & M64) ^ (cyc & M32)) & M64
    z = (seed + 0x9E3779B97F4A7C15) & M64
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & M64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & M64
    z = z ^ (z >> 31)
    return (z & 0xFFFFFF00) | 0xFF


def frame(sel, payload, mul, cyc=0):
    """Кадр 64x36: список из 2304 значений RGBA32 в порядке индекса idx = y*64 + x."""
    out = []
    for idx in range(2304):
        x = idx % 64
        y = idx // 64
        out.append(kernel_rgba(sel, payload ^ cyc, mul, cyc, x, y))
    return out
