// TriadaBench.cs
// Real-hardware benchmark for the "eights + collector" reduction:
// sum of 32-bit words modulo 2^32-1 (one's-complement, end-around carry).
//
// Variants
//   RING_EAC        one ring, fold (end-around carry) after every addition
//   RING_LAZY       one ring, wide accumulator, fold once at the end ("spiral at the end")
//   RING_4          one core, four inner accumulators (four tiny eights inside one core)
//   EIGHTS_STATIC   K independent eights (threads, fixed memory regions) + collector ring
//   EIGHTS_DYNAMIC  K eights that share only a work counter + collector ring
//   EIGHTS_CHECKED  K self-checking eights (main sum + residues 255, 257, 65537) + collector
//   TREE            literal binary tree, level by level through memory
//
// Correctness: randomized tests against an independent reference
// (exact 64-bit sum, then the % operator, no folding logic).
// Compatible with C# 5 / .NET Framework 4.x (Windows PowerShell 5.1 Add-Type) and Mono.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

public static class TriadaBench
{
    public const ulong M = 0xFFFFFFFFUL; // modulus 2^32 - 1

    public delegate ulong Job();

    // Fold a 64-bit value modulo 2^32-1: high part goes back into the low part.
    public static ulong Fold(ulong s)
    {
        s = (s & M) + (s >> 32);
        s = (s & M) + (s >> 32);
        return s == M ? 0UL : s;
    }

    // Data live in chunks; a chunk is the memory region of one small eight.
    public static uint[][] MakeData(long n, int chunkWords, uint seed, int pattern)
    {
        int nChunks = (int)((n + chunkWords - 1) / chunkWords);
        uint[][] data = new uint[nChunks][];
        Parallel.For(0, nChunks, delegate (int c)
        {
            long start = (long)c * chunkWords;
            int len = (int)Math.Min((long)chunkWords, n - start);
            uint[] a = new uint[len];
            uint x = seed ^ ((uint)c * 0x9E3779B9u) ^ 0xA5A5A5A5u;
            if (x == 0) x = 0x12345678u;
            for (int i = 0; i < len; i++)
            {
                x ^= x << 13; x ^= x >> 17; x ^= x << 5;
                uint v;
                switch (pattern)
                {
                    case 1: v = 0xFFFFFFFFu; break;                        // all ones: "negative zero" stress
                    case 2: v = x & 0xFFu; break;                          // small values
                    case 3: v = 0xFFFFFFFFu - (x & 0xFFu); break;          // just below the modulus
                    case 4: v = ((i & 1) == 0) ? 0xFFFFFFFFu : 0u; break;  // alternating
                    default: v = x; break;                                 // uniform random
                }
                a[i] = v;
            }
            data[c] = a;
        });
        return data;
    }

    public static long Count(uint[][] d)
    {
        long n = 0;
        for (int c = 0; c < d.Length; c++) n += d[c].Length;
        return n;
    }

    // Independent reference: exact 64-bit sum, then %.
    public static ulong Golden(uint[][] d)
    {
        ulong s = 0;
        for (int c = 0; c < d.Length; c++)
        {
            uint[] a = d[c];
            for (int i = 0; i < a.Length; i++) s += a[i];
        }
        return s % M;
    }

    public static ulong RingEac(uint[][] d)
    {
        ulong acc = 0;
        for (int c = 0; c < d.Length; c++)
        {
            uint[] a = d[c];
            for (int i = 0; i < a.Length; i++)
            {
                ulong s = acc + a[i];
                acc = (s & M) + (s >> 32);
            }
        }
        return acc == M ? 0UL : acc;
    }

    public static ulong RingLazy(uint[][] d)
    {
        ulong acc = 0;
        for (int c = 0; c < d.Length; c++)
        {
            uint[] a = d[c];
            for (int i = 0; i < a.Length; i++) acc += a[i];
        }
        return Fold(acc);
    }

    static ulong Sum4(uint[][] d, int c0, int c1)
    {
        ulong s0 = 0, s1 = 0, s2 = 0, s3 = 0;
        for (int c = c0; c < c1; c++)
        {
            uint[] a = d[c];
            int n = a.Length, i = 0;
            for (; i + 3 < n; i += 4)
            {
                s0 += a[i]; s1 += a[i + 1]; s2 += a[i + 2]; s3 += a[i + 3];
            }
            for (; i < n; i++) s0 += a[i];
        }
        return Fold(Fold(s0) + Fold(s1) + Fold(s2) + Fold(s3));
    }

    public static ulong Ring4(uint[][] d)
    {
        return Sum4(d, 0, d.Length);
    }

    static ulong Collect(ulong[] partial, int k, int stride)
    {
        ulong acc = 0;                       // collector ring with end-around carry
        for (int t = 0; t < k; t++)
        {
            ulong s = acc + partial[t * stride];
            acc = (s & M) + (s >> 32);
        }
        return acc == M ? 0UL : acc;
    }

    // K eights with fixed memory regions: they never communicate.
    public static ulong Eights(uint[][] d, int k)
    {
        ulong[] partial = new ulong[k * 8];  // stride 8 avoids false sharing
        int nc = d.Length;
        ParallelOptions po = new ParallelOptions();
        po.MaxDegreeOfParallelism = k;
        Parallel.For(0, k, po, delegate (int id)
        {
            int c0 = (int)((long)nc * id / k);
            int c1 = (int)((long)nc * (id + 1) / k);
            partial[id * 8] = Sum4(d, c0, c1);
        });
        return Collect(partial, k, 8);
    }

    // K eights that share only one work counter (who takes the next chunk).
    public static ulong EightsDynamic(uint[][] d, int k)
    {
        ulong[] partial = new ulong[k * 8];
        int[] next = new int[16];
        next[0] = -1;
        int nc = d.Length;
        ParallelOptions po = new ParallelOptions();
        po.MaxDegreeOfParallelism = k;
        Parallel.For(0, k, po, delegate (int id)
        {
            ulong acc = 0;
            while (true)
            {
                int c = Interlocked.Increment(ref next[0]);
                if (c >= nc) break;
                acc += Sum4(d, c, c + 1);
            }
            partial[id * 8] = Fold(acc);
        });
        return Collect(partial, k, 8);
    }

    // Self-checking eight: main sum plus three independent residue paths.
    // 2^32-1 = 255 * 257 * 65537, so the three residues pin the result down completely (CRT).
    static void SumChecked(uint[][] d, int c0, int c1, ulong[] o, int slot)
    {
        ulong s = 0, a255 = 0, p257 = 0, n257 = 0, p65537 = 0, n65537 = 0;
        for (int c = c0; c < c1; c++)
        {
            uint[] a = d[c];
            for (int i = 0; i < a.Length; i++)
            {
                uint x = a[i];
                s += x;
                uint b0 = x & 0xFFu, b1 = (x >> 8) & 0xFFu, b2 = (x >> 16) & 0xFFu, b3 = x >> 24;
                a255 += b0 + b1 + b2 + b3;          // 256 = 1  (mod 255)
                p257 += b0 + b2; n257 += b1 + b3;   // 256 = -1 (mod 257)
                p65537 += x & 0xFFFFu; n65537 += x >> 16;  // 65536 = -1 (mod 65537)
            }
        }
        o[slot] = s; o[slot + 1] = a255; o[slot + 2] = p257; o[slot + 3] = n257;
        o[slot + 4] = p65537; o[slot + 5] = n65537;
    }

    public static ulong EightsChecked(uint[][] d, int k, out bool checkOk)
    {
        ulong[] v = new ulong[k * 8];
        int nc = d.Length;
        ParallelOptions po = new ParallelOptions();
        po.MaxDegreeOfParallelism = k;
        Parallel.For(0, k, po, delegate (int id)
        {
            int c0 = (int)((long)nc * id / k);
            int c1 = (int)((long)nc * (id + 1) / k);
            SumChecked(d, c0, c1, v, id * 8);
        });
        ulong acc = 0, a255 = 0, p257 = 0, n257 = 0, p65537 = 0, n65537 = 0;
        for (int t = 0; t < k; t++)
        {
            ulong s = acc + Fold(v[t * 8]);
            acc = (s & M) + (s >> 32);
            a255 += v[t * 8 + 1]; p257 += v[t * 8 + 2]; n257 += v[t * 8 + 3];
            p65537 += v[t * 8 + 4]; n65537 += v[t * 8 + 5];
        }
        if (acc == M) acc = 0;
        ulong r255 = a255 % 255UL;
        ulong r257 = (p257 % 257UL + 257UL - n257 % 257UL) % 257UL;
        ulong r65537 = (p65537 % 65537UL + 65537UL - n65537 % 65537UL) % 65537UL;
        checkOk = (acc % 255UL == r255) && (acc % 257UL == r257) && (acc % 65537UL == r65537);
        return acc;
    }

    // Literal binary tree: every level is written back to memory and read again.
    public static ulong Tree(uint[][] d, int k)
    {
        long n = Count(d);
        if (n == 0) return 0;
        if (n == 1)
        {
            ulong v = d[0][0];
            return v == M ? 0UL : v;
        }
        ParallelOptions po = new ParallelOptions();
        po.MaxDegreeOfParallelism = k;
        int len1 = (int)((n + 1) / 2);
        uint[] A = new uint[len1];
        long[] off = new long[d.Length];
        long o = 0;
        for (int c = 0; c < d.Length; c++) { off[c] = o; o += d[c].Length; }
        Parallel.For(0, d.Length, po, delegate (int c)
        {
            uint[] a = d[c];
            int b = (int)(off[c] / 2);
            int m = a.Length, i = 0;
            for (; i + 1 < m; i += 2)
            {
                ulong s = (ulong)a[i] + a[i + 1];
                A[b + (i >> 1)] = (uint)((s & M) + (s >> 32));
            }
            if (i < m) A[b + (i >> 1)] = a[i];
        });
        uint[] src = A;
        uint[] dst = new uint[(len1 + 1) / 2];
        int len = len1;
        while (len > 1)
        {
            int half = len / 2;
            int outLen = (len + 1) / 2;
            uint[] sv = src, dv = dst;
            int blocks = Math.Max(1, Math.Min(k * 4, half / 65536));
            Parallel.For(0, blocks, po, delegate (int bi)
            {
                int j0 = (int)((long)half * bi / blocks);
                int j1 = (int)((long)half * (bi + 1) / blocks);
                for (int j = j0; j < j1; j++)
                {
                    ulong s = (ulong)sv[2 * j] + sv[2 * j + 1];
                    dv[j] = (uint)((s & M) + (s >> 32));
                }
            });
            if ((len & 1) == 1) dst[half] = src[len - 1];
            uint[] tmp = src; src = dst; dst = tmp;
            len = outLen;
        }
        ulong r = src[0];
        return r == M ? 0UL : r;
    }

    static double Median(List<double> v)
    {
        List<double> s = new List<double>(v);
        s.Sort();
        int m = s.Count;
        return (m % 2 == 1) ? s[m / 2] : 0.5 * (s[m / 2 - 1] + s[m / 2]);
    }

    static void Measure(StringBuilder sb, string name, int k, long n, int reps, Job job, ulong golden)
    {
        List<double> ms = new List<double>();
        ulong r = job();                     // warm-up: JIT and first touch
        bool ok = (r == golden);
        for (int i = 0; i < reps; i++)
        {
            Stopwatch sw = Stopwatch.StartNew();
            r = job();
            sw.Stop();
            ms.Add(sw.Elapsed.TotalMilliseconds);
            ok = ok && (r == golden);
        }
        double med = Median(ms);
        double best = ms[0];
        foreach (double x in ms) if (x < best) best = x;
        double gb = n * 4.0 / 1e9;
        string line = string.Format(CultureInfo.InvariantCulture,
            "perf,{0},{1},{2},{3},{4:F3},{5:F3},{6:F2},{7:F2},{8:X8},{9}",
            name, k, n, n * 4, med, best, gb / (med / 1000.0), gb / (best / 1000.0), r, ok ? 1 : 0);
        sb.AppendLine(line);
        Console.WriteLine(line);
    }

    public static string Run(int tests, int bigMiB, int reps, int seed0, string label)
    {
        int minW, minIo;
        ThreadPool.GetMinThreads(out minW, out minIo);
        ThreadPool.SetMinThreads(Math.Max(minW, 128), Math.Max(minIo, 128));
        int lp = Environment.ProcessorCount;
        CultureInfo ci = CultureInfo.InvariantCulture;
        StringBuilder sb = new StringBuilder();
        sb.AppendLine("# TriadaBench v1 label=" + label + " logical=" + lp
            + " is64=" + Environment.Is64BitProcess + " clr=" + Environment.Version
            + " start=" + DateTime.UtcNow.ToString("o", ci));

        // 1) Correctness: randomized tests, all variants against the reference.
        Random rng = new Random(seed0);
        int[] chunkChoices = new int[] { 64, 1000, 4096, 65536, 262144, 1048576 };
        int pass = 0, fail = 0;
        long words = 0;
        Stopwatch swT = Stopwatch.StartNew();
        for (int t = 0; t < tests; t++)
        {
            long n;
            if (t < 6) n = t + 1;
            else if (t == 6) n = 1000000;
            else n = 1 + (long)Math.Floor(Math.Exp(rng.NextDouble() * Math.Log(4194304.0)));
            int pattern = (t < 60) ? (t % 5) : (rng.Next(10) < 7 ? 0 : 1 + rng.Next(4));
            int chunk = chunkChoices[rng.Next(chunkChoices.Length)];
            int k = 1 + rng.Next(2 * lp);
            uint seed = (uint)rng.Next() | 1u;
            uint[][] d = MakeData(n, chunk, seed, pattern);
            ulong g = Golden(d);
            bool chk;
            ulong r1 = RingEac(d), r2 = RingLazy(d), r3 = Ring4(d);
            ulong r4 = Eights(d, k), r5 = EightsDynamic(d, k), r6 = Tree(d, k);
            ulong r7 = EightsChecked(d, k, out chk);
            bool ok = r1 == g && r2 == g && r3 == g && r4 == g && r5 == g && r6 == g && r7 == g && chk;
            if (ok) pass++;
            else
            {
                fail++;
                sb.AppendLine(string.Format(ci,
                    "FAIL,{0},{1},{2},{3},{4},{5:X8},{6:X8},{7:X8},{8:X8},{9:X8},{10:X8},{11:X8},{12:X8},{13}",
                    t, n, pattern, chunk, k, g, r1, r2, r3, r4, r5, r6, r7, chk));
            }
            words += n;
            if ((t + 1) % 100 == 0) Console.WriteLine("tests " + (t + 1) + "/" + tests + " pass " + pass + " fail " + fail);
        }
        swT.Stop();
        string tl = string.Format(ci, "tests,{0},pass,{1},fail,{2},words,{3},seconds,{4:F2}",
            tests, pass, fail, words, swT.Elapsed.TotalSeconds);
        sb.AppendLine(tl);
        Console.WriteLine(tl);

        // 2) Performance: the original one million numbers (fits in cache) and a big array (DRAM).
        List<int> ks = new List<int>();
        int[] cand = new int[] { 1, 2, 4, 6, 8, 12, 16, 24, 32 };
        foreach (int c in cand) if (c <= lp && !ks.Contains(c)) ks.Add(c);
        if (!ks.Contains(lp)) ks.Add(lp);
        sb.AppendLine("perf,variant,k,n,bytes,median_ms,best_ms,gbs_median,gbs_best,result_hex,ok");
        long[] sizes = new long[] { 1000000L, (long)bigMiB * 262144L };
        int[] chunks = new int[] { 16384, 262144 };
        for (int si = 0; si < sizes.Length; si++)
        {
            long n = sizes[si];
            uint[][] d = MakeData(n, chunks[si], 0xC0FFEEu, 0);
            ulong g = Golden(d);
            Measure(sb, "RING_EAC", 1, n, reps, delegate { return RingEac(d); }, g);
            Measure(sb, "RING_LAZY", 1, n, reps, delegate { return RingLazy(d); }, g);
            Measure(sb, "RING_4", 1, n, reps, delegate { return Ring4(d); }, g);
            foreach (int k in ks)
            {
                int kk = k;
                Measure(sb, "EIGHTS_STATIC", kk, n, reps, delegate { return Eights(d, kk); }, g);
                Measure(sb, "EIGHTS_DYNAMIC", kk, n, reps, delegate { return EightsDynamic(d, kk); }, g);
            }
            Measure(sb, "EIGHTS_CHECKED", 1, n, reps, delegate { bool c1; ulong x = EightsChecked(d, 1, out c1); return c1 ? x : ~0UL; }, g);
            Measure(sb, "EIGHTS_CHECKED", lp, n, reps, delegate { bool c2; ulong x = EightsChecked(d, lp, out c2); return c2 ? x : ~0UL; }, g);
            Measure(sb, "TREE", 1, n, Math.Max(3, reps / 2), delegate { return Tree(d, 1); }, g);
            Measure(sb, "TREE", lp, n, Math.Max(3, reps / 2), delegate { return Tree(d, lp); }, g);
            d = null;
            GC.Collect();
        }
        sb.AppendLine("# end=" + DateTime.UtcNow.ToString("o", ci));
        return sb.ToString();
    }
}
