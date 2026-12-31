"""gpu_bench.py - Triada on the GPU: sum of 32-bit words modulo 2^32-1 with wgpu (WebGPU).

Many workgroups ("eights") each fold their slice with end-around carry, a tree inside
each workgroup combines its 256 threads, and the CPU collector folds the workgroup results.
Correctness: randomized tests against an independent reference
(the whole buffer as one big integer, mod 2^32-1, because 2^32 = 1 mod 2^32-1).
Usage: python gpu_bench.py [tests] [label]
"""
import json
import random
import struct
import sys
import time

import wgpu

M = 0xFFFFFFFF
WG = 256                       # threads per workgroup
ITEMS = 16                     # target words per thread
MAX_WG = 65535
MAX_WORDS = 30 * 1024 * 1024   # 120 MiB, inside the default 128 MiB binding limit

SHADER = """
@group(0) @binding(0) var<storage, read> data: array<u32>;
@group(0) @binding(1) var<storage, read_write> partial: array<u32>;
@group(0) @binding(2) var<uniform> params: vec4<u32>;
var<workgroup> sh: array<u32, 256>;

fn eac(a: u32, b: u32) -> u32 {
    let s = a + b;
    return s + select(0u, 1u, s < a);
}

@compute @workgroup_size(256)
fn main(@builtin(global_invocation_id) gid: vec3<u32>,
        @builtin(local_invocation_id) lid: vec3<u32>,
        @builtin(workgroup_id) wid: vec3<u32>,
        @builtin(num_workgroups) nwg: vec3<u32>) {
    let n = params.x;
    let stride = nwg.x * 256u;
    var acc: u32 = 0u;
    var i: u32 = gid.x;
    loop {
        if (i >= n) { break; }
        acc = eac(acc, data[i]);
        i = i + stride;
    }
    sh[lid.x] = acc;
    workgroupBarrier();
    var off: u32 = 128u;
    loop {
        if (off == 0u) { break; }
        if (lid.x < off) { sh[lid.x] = eac(sh[lid.x], sh[lid.x + off]); }
        workgroupBarrier();
        off = off >> 1u;
    }
    if (lid.x == 0u) { partial[wid.x] = sh[0]; }
}
"""


def golden(buf):
    """Independent reference: sum of little-endian 32-bit words mod 2^32-1."""
    return int.from_bytes(buf, "little") % M


def make(n, pattern, rnd):
    if pattern == 1:
        return b"\xff" * (4 * n)                       # all ones: "negative zero" stress
    if pattern == 2:
        return bytes(4 * n)                            # zeros
    if pattern == 3:
        pair = b"\xff\xff\xff\xff\x00\x00\x00\x00"     # alternating
        return pair * (n // 2) + (b"\xff" * 4 if n % 2 else b"")
    return rnd.randbytes(4 * n)                        # uniform random


def main():
    tests = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    label = sys.argv[2] if len(sys.argv) > 2 else "gpu"
    adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
    device = adapter.request_device_sync()
    info = dict(adapter.info)
    print("ADAPTER", info.get("device", ""), "|", info.get("description", ""), "|", info.get("backend_type", ""), flush=True)

    usage = wgpu.BufferUsage
    data_buf = device.create_buffer(size=MAX_WORDS * 4, usage=usage.STORAGE | usage.COPY_DST)
    part_buf = device.create_buffer(size=MAX_WG * 4, usage=usage.STORAGE | usage.COPY_SRC)
    param_buf = device.create_buffer(size=16, usage=usage.UNIFORM | usage.COPY_DST)
    shader = device.create_shader_module(code=SHADER)
    pipeline = device.create_compute_pipeline(layout="auto", compute={"module": shader, "entry_point": "main"})
    bind_group = device.create_bind_group(layout=pipeline.get_bind_group_layout(0), entries=[
        {"binding": 0, "resource": {"buffer": data_buf, "offset": 0, "size": data_buf.size}},
        {"binding": 1, "resource": {"buffer": part_buf, "offset": 0, "size": part_buf.size}},
        {"binding": 2, "resource": {"buffer": param_buf, "offset": 0, "size": 16}},
    ])

    def run(n, reps=1):
        groups = max(1, min(MAX_WG, -(-n // (WG * ITEMS))))
        device.queue.write_buffer(param_buf, 0, struct.pack("<4I", n, 0, 0, 0))
        enc = device.create_command_encoder()
        for _ in range(reps):
            cp = enc.begin_compute_pass()
            cp.set_pipeline(pipeline)
            cp.set_bind_group(0, bind_group)
            cp.dispatch_workgroups(groups, 1, 1)
            cp.end()
        device.queue.submit([enc.finish()])
        raw = device.queue.read_buffer(part_buf, 0, groups * 4)   # waits for the GPU
        acc = 0
        for p in memoryview(raw).cast("I"):                       # CPU collector, end-around carry
            s = acc + p
            acc = (s & M) + (s >> 32)
        return (0 if acc == M else acc), groups

    # 1) correctness
    rnd = random.Random(20261128)
    ok, fails, words = 0, 0, 0
    t0 = time.perf_counter()
    for t in range(tests):
        n = [1, 2, 3, 255, 256, 257][t] if t < 6 else int(2 ** rnd.uniform(0, 20))
        pattern = (t % 4) if t < 40 else (0 if rnd.random() < 0.7 else rnd.randint(1, 3))
        buf = make(n, pattern, rnd)
        device.queue.write_buffer(data_buf, 0, buf)
        got, _ = run(n)
        exp = golden(buf)
        words += n
        if got == exp:
            ok += 1
        else:
            fails += 1
            if fails <= 10:
                print(f"FAIL t={t} n={n} pattern={pattern} got={got:08x} exp={exp:08x}", flush=True)
    print(f"TESTS {tests} pass={ok} fail={fails} words={words} seconds={time.perf_counter() - t0:.1f}", flush=True)

    # 2) throughput on 120 MiB (data already on the GPU) and upload time over PCIe
    n = MAX_WORDS
    buf = rnd.randbytes(4 * n)
    t0 = time.perf_counter()
    device.queue.write_buffer(data_buf, 0, buf)
    run(1)                                   # forces the copy to finish
    upload_s = time.perf_counter() - t0
    exp = golden(buf)
    got, groups = run(n)

    def timed(reps):
        ts = []
        for _ in range(5):
            a = time.perf_counter()
            run(n, reps)
            ts.append(time.perf_counter() - a)
        return sorted(ts)[2]

    t1, t41 = timed(1), timed(41)
    per_pass = max((t41 - t1) / 40, 1e-9)
    res = {"label": label, "adapter": info.get("device", ""), "backend": info.get("backend_type", ""),
           "tests": tests, "pass": ok, "fail": fails, "big_words": n, "big_result_ok": got == exp,
           "workgroups": groups, "kernel_ms": round(per_pass * 1e3, 3),
           "kernel_gbs": round(n * 4 / per_pass / 1e9, 1), "upload_ms": round(upload_s * 1e3, 1),
           "upload_gbs": round(n * 4 / upload_s / 1e9, 2)}
    print("RESULT", json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
