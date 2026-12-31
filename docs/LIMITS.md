# Limits and negative results

A result is only useful together with the place where it stops. This page lists what does not work, what was slower and what nobody has checked.

## Hardware

- **No board, no chip.** Everything called FPGA here is a netlist that was simulated, synthesized, placed and routed. Clock rates come from the timing model of nextpnr.
- **The processor wins today.** On the same machine a compiled C program executes the Triada instruction set 12 times faster than the core would on iCE40-HX8K.
- **Not every block is an improvement.** Folding is smaller and faster than the direct formula. The ring adder and the centre check are slower than ordinary binary ones.
- **The complete sieve does not fit** the largest iCE40. A smaller one for 41 primes fits.
- **ECP5 netlist simulation failed** because the open cell models returned unusable values. The log is kept as it is.
- **The self-check of the parallel sum costs** 3.8 times the logic on the FPGA. Plain duplication would be cheaper there.
- The physics of the virtual board (heat, dust, radiation) is a teaching model, not a measurement.

## Triada

- It sees any single wrong remainder. It does not see a wrong input number, or a change of all channels that fits together. In the full enumeration it missed 16,642,320 of 516,034,320 arbitrary words, 3.2 %.
- For small ranges, plain double addition caught the same faults at lower cost.
- A lasting fault is stopped, not repaired: 32 of 32 were blocked.
- It is slower for floating-point work such as particles, about 8 times in JavaScript, and is the wrong tool there.
- The method is known since at least Barsi and Maestrini, 1973. No claim of a new theorem is made.

## VEER

- At most five yes/no inputs and one yes/no output. Larger problems must be split first.
- Direct search in the same catalogue was as good or better on average. The value of VEER is a readable rule, an exact replay and a list of what is still unknown.
- With the counting grammar three kinds of rules stay below "always give the most common answer": equality of bit pairs, divisibility by three, enable-and-not-fault.
- After a sudden change of the law, a simple memory of the last value recovered in 48 of 48 series, VEER in 44.
- On the office sensor data every method, one light threshold included, ended with the same rule. No gain in accuracy was shown.
- Several methods agreeing is no guarantee. In a control case with changed conditions the vote was wrong 3 times out of 3.

## The combination

- The guard covers the score, the strength update and the selection order. It is not a guard for the whole program, the operating system or the sensors.
- If the recorded observation itself is wrong, every check agrees on the wrong thing.
- Faults were injected by software. Their real frequency on a device is not known.
- All tested processors are x86-64. ARM has not been tried.

## Reforge

- Equality is shown on tested inputs.
- `reforge logic` reads Python programs only.
- Analyst and builder were agents of the same AI model family. That is a working discipline. Whether it counts as a clean room in law is a question for a lawyer.
- Restoring lost functions worked for 6 of 9, or 5 of 9 with the stricter count.

## Independence

- Model, circuit, tests and most texts were written with AI tools under the direction of one author. A shared misunderstanding could sit in both the code and its test.
- Repeating the same code on other computers shows that it is reproducible, not that the idea is right.
- There has been no peer review and no paying user.
