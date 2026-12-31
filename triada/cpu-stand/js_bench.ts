// Замер порта isa.Machine из эмулятора (интерпретатор JS, node) на тех же случаях, что и C. Вход — JSON со случаями (argv[2]).
import { readFileSync } from 'node:fs';
import { parseProgram, runProgram } from '../emulator/src/engine/phi0';

const spec = JSON.parse(readFileSync(process.argv[2], 'utf-8'));
for (const c of spec.cases) {
  const program = parseProgram(spec.programs[c.program]);
  const first = runProgram(program, c.data);
  const ok = first.status === 'halted' && first.steps === c.steps && first.answer === c.answer;
  // короткие программы повторяются внутри одного замера, чтобы замер длился не меньше 2 мс
  let inner = 1;
  for (;;) {
    const t0 = process.hrtime.bigint();
    for (let i = 0; i < inner; i++) runProgram(program, c.data);
    if (Number(process.hrtime.bigint() - t0) / 1e9 >= 0.002 || inner >= 1 << 22) break;
    inner *= 4;
  }
  const times: number[] = [];
  let total = 0;
  while (times.length < 5 || (total < 1.0 && times.length < 64)) {
    const t0 = process.hrtime.bigint();
    for (let i = 0; i < inner; i++) runProgram(program, c.data);
    const s = Number(process.hrtime.bigint() - t0) / 1e9;
    total += s;
    times.push(s / inner);
  }
  times.sort((a, b) => a - b);
  const med = times[Math.floor(times.length / 2)];
  console.log(JSON.stringify({ engine: 'JS (node)', program: c.program, N: c.N, steps: first.steps, answer: first.answer, ok,
    reps: times.length, median_s: med, min_s: times[0], max_s: times[times.length - 1], steps_per_s: first.steps / med }));
  if (!ok) process.exit(1);
}
