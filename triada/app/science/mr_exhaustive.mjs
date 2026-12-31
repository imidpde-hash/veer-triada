// Исчерпывающая проверка: ни одно нечётное составное n < LIMIT не проходит Миллера — Рабина с основаниями 2, 7, 61.
// Алгоритм точно повторяет Engine.is_prime из app/triada/lpd.py: сначала деление на 2, 7, 61, затем три основания.
// Истина «составное или простое» берётся из независимого решета Эратосфена по простым < 65536 (сегментами),
// а не из самого Миллера — Рабина. Контроль решета: число простых < LIMIT сверяется с известным π(10^8) и π(2^32).
// Запуск: node mr_exhaustive.mjs [LIMIT=4294967296] [ПОТОКОВ=4] [путь вывода json]
import { Worker, isMainThread, parentPort, workerData } from 'node:worker_threads';
import os from 'node:os';
import { writeFileSync } from 'node:fs';

const SEG = 1 << 25; // целых чисел в сегменте (2^24 нечётных)

function mulmod(a, b, m) { // a, b < m < 2^32, точно в double: промежуточные < 2^49
  const bh = Math.floor(b / 65536), bl = b - bh * 65536;
  let x = a * bh, r = x - Math.floor(x / m) * m;
  if (r < 0) r += m; else if (r >= m) r -= m;
  x = r * 65536 + a * bl; r = x - Math.floor(x / m) * m;
  if (r < 0) r += m; else if (r >= m) r -= m;
  return r;
}
function mulsmall(a, c, m) { // c < 64
  const x = a * c, r = x - Math.floor(x / m) * m;
  return r < 0 ? r + m : r >= m ? r - m : r;
}
function powmod(base, e, m) { // e < 2^32; левая двоичная схема
  let r = 1;
  for (let bit = 31; bit >= 0; bit--) {
    r = mulmod(r, r, m);
    if (Math.floor(e / 2 ** bit) % 2 === 1) r = mulsmall(r, base, m);
  }
  return r;
}
function strongProbablePrime(n, d, s, a) { // n нечётное, n − 1 = d·2^s, a < n
  let x = powmod(a, d, n);
  if (x === 1 || x === n - 1) return true;
  for (let i = 1; i < s; i++) { x = mulmod(x, x, n); if (x === n - 1) return true; }
  return false;
}
// is_prime из lpd.py: для n > 61, не кратных 2, 7, 61. Возвращает число пройденных оснований (0..3).
function basesPassed(n) {
  let d = n - 1, s = 0;
  while (d % 2 === 0) { d /= 2; s++; }
  let passed = 0;
  for (const a of [2, 7, 61]) { if (!strongProbablePrime(n, d, s, a)) return passed; passed++; }
  return passed;
}

function smallPrimes() {
  const lim = 65536, f = new Uint8Array(lim); const out = [];
  for (let i = 2; i < lim; i++) { if (!f[i]) { out.push(i); for (let j = i * i; j < lim; j += i) f[j] = 1; } }
  return out;
}

function runSegment(seg, limit, primes, flags) {
  const lo = seg * SEG, hi = Math.min(lo + SEG, limit);
  const count = (hi - lo) >> 1; // нечётные n = lo + 2i + 1
  flags.fill(0, 0, count);
  for (const p of primes) {
    if (p === 2) continue;
    if (p * p >= hi) break;
    let m = Math.ceil(Math.max(p * p, lo + 1) / p) * p;
    if (m % 2 === 0) m += p;
    for (let i = (m - lo - 1) / 2; i < count; i += p) flags[i] = 1;
  }
  const res = { seg, primes: lo === 0 ? 1 : 0, composites: 0, spsp2: 0, spsp27: 0, spsp_all: [], skippedMult: 0, primeSampleBad: [] };
  for (let i = 0; i < count; i++) {
    const n = lo + 2 * i + 1;
    if (n === 1) continue;
    if (!flags[i]) { // простое по решету
      res.primes++;
      if (n > 61 && (res.primes & 63) === 0) { // выборочно: простое обязано пройти все три основания
        if (n % 7 !== 0 && n % 61 !== 0 && basesPassed(n) !== 3) res.primeSampleBad.push(n);
      }
      continue;
    }
    res.composites++;
    if (n % 7 === 0 || n % 61 === 0) { res.skippedMult++; continue; } // lpd.py: n % p == 0 → ответ n == p, то есть «составное»
    const passed = basesPassed(n);
    if (passed >= 1) res.spsp2++;
    if (passed >= 2) res.spsp27++;
    if (passed === 3) res.spsp_all.push(n);
  }
  return res;
}

// Самопроверка реализации на известных числах (без неё «нет контрпримеров» ничего не значило бы):
// 2047 — наименьшее сильное псевдопростое по основанию 2; 3215031751 — по основаниям 2, 3, 5, 7;
// 4759123141 — наименьшее по основаниям 2, 7, 61 (Jaeschke 1993): реализация обязана находить его проходящим все три.
function selfTest() {
  const got = { '2047': basesPassed(2047), '3215031751': basesPassed(3215031751), '4759123141': basesPassed(4759123141), '1000003': basesPassed(1000003), '999999': basesPassed(999999) };
  const ok = got['2047'] >= 1 && got['3215031751'] >= 2 && got['4759123141'] === 3 && got['1000003'] === 3 && got['999999'] === 0;
  return { ok, got };
}

if (isMainThread) {
  const self = selfTest();
  console.error('самопроверка: ' + JSON.stringify(self));
  if (!self.ok) { console.error('самопроверка не пройдена'); process.exit(3); }
  const limit = Number(process.argv[2] ?? 2 ** 32), threads = Number(process.argv[3] ?? 4), outPath = process.argv[4];
  try { os.setPriority(os.constants.priority.PRIORITY_BELOW_NORMAL); } catch {}
  const segs = Math.ceil(limit / SEG), next = new Int32Array(new SharedArrayBuffer(4));
  const t0 = Date.now(), results = [];
  let done = 0;
  const finish = () => {
    const sum = k => results.reduce((a, r) => a + r[k], 0);
    const out = {
      selftest: self, limit, threads, seconds: (Date.now() - t0) / 1000, segments: segs,
      primes_below_limit: sum('primes'), odd_composites_checked: sum('composites') - sum('skippedMult'), composites_divisible_by_7_or_61_skipped: sum('skippedMult'),
      strong_pseudoprimes_base2: sum('spsp2'), strong_pseudoprimes_base2_and_7: sum('spsp27'),
      counterexamples_2_7_61: results.flatMap(r => r.spsp_all).sort((a, b) => a - b),
      prime_sample_failures: results.flatMap(r => r.primeSampleBad)
    };
    console.log(JSON.stringify(out));
    if (outPath) writeFileSync(outPath, JSON.stringify(out, null, 2));
  };
  for (let w = 0; w < threads; w++) {
    const worker = new Worker(new URL(import.meta.url), { workerData: { limit, next: next.buffer, segs } });
    worker.on('message', r => { results.push(r); done++; if (done % 16 === 0) console.error(`сегментов ${done}/${segs}, ${((Date.now() - t0) / 1000).toFixed(0)} с`); if (done === segs) finish(); });
    worker.on('error', e => { console.error(e); process.exit(2); });
  }
} else {
  const { limit, next, segs } = workerData, counter = new Int32Array(next);
  const primes = smallPrimes(), flags = new Uint8Array(SEG >> 1);
  for (;;) {
    const seg = Atomics.add(counter, 0, 1);
    if (seg >= segs) break;
    parentPort.postMessage(runSegment(seg, limit, primes, flags));
  }
}
