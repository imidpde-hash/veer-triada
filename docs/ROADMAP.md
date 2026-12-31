# Roadmap

Each step has a question, a way to answer it and a point where the lane would stop. There are no dates, because nothing below has been promised to anyone.

![Where this can lead](img/future.en.svg)

## 1. Triada on a real board

- **Question:** does the core reach the predicted clock, and does the self-check work on real silicon?
- **How:** an inexpensive iCE40-HX8K or ECP5 board. Load the existing core, run Kilburn's program, measure clock and current, compare the answers with the model. Then repeat the fault series by flipping configuration bits.
- **Compare with:** the same circuit duplicated.
- **Stop if:** duplication gives the same protection for less logic and energy at every useful width. The software lanes do not depend on this.

## 2. VEER beyond five inputs

- **Question:** can larger rules be learned as several small readable ones?
- **How:** split a problem into parts of five inputs, learn each, and check the joined rule on held-out data. The combinational cells of an FPGA are a good training ground, because a solver can check every answer (see `labs/netlist`).
- **Compare with:** decision trees and direct search on the same data.
- **Stop if:** the split rules are neither more accurate nor easier to read.

## 3. A second real data set

- **Question:** is there a sensor task where a learned rule beats one threshold?
- **How:** one room, one machine or one gate with recorded events and an agreed cost of false alarms and misses. The plan is ready in [`stand/PILOT.md`](../stand/PILOT.md).
- **Stop if:** the threshold is good enough. Then the honest result is to use the threshold.

## 4. A wider guard

- **Question:** what does it cost to protect more of the learner?
- **How:** extend the guard from the sums to memory and crystal, with the same enumeration, fuzzing and deliberate bugs. Run the test on ARM.
- **Target:** at most 1.3 times the plain learning step, as today.

## 5. Reforge for other people's programs

- **Question:** does it help somebody outside this project?
- **How:** one program of an outside owner with written permission, a fixed list of behaviours, an acceptance test chosen by the owner.
- **Then:** source languages other than Python, and an inventory of files before a migration (planned as studio 2.5).

## 6. Outside review

- **Question:** does the work hold when a stranger looks at it?
- **How:** a university group for dependable computing, or an independent engineer, repeats [REPRODUCE](REPRODUCE.md) and tries to break the claims in [EVIDENCE](EVIDENCE.md).

## Fully deployed

If the steps above succeed, the parts form one chain: a small device learns a rule next to the sensor, the rule can be read by a person, every calculation that decides something is checked while it runs, and each step can be replayed later. Possible places are machine monitoring, building control, vehicles and the careful replacement of old software. Until a board and a pilot have been measured this is a goal, not a property.
