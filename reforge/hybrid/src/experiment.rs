//! Generator and held-out prediction live outside the learner. No reference
//! law, future bit or verification file is available to the scoring routine.
use crate::formula::Rng;
use crate::triada::{residues, Change, Event, Fault, Mode, MODS};
use crate::veer::{Batch, Learner};
use crate::Result;
use std::io::Write;

pub struct Run {
    pub model: Learner,
    pub states: Vec<String>,
    pub event: Option<Event>,
}
impl Run {
    pub fn json(&self, states: bool) -> String {
        let event = self
            .event
            .as_ref()
            .map_or_else(|| "null".to_owned(), Event::json);
        let trace = if states {
            format!(r#","states":[{}]"#, self.states.join(","))
        } else {
            String::new()
        };
        format!(
            r#"{{"model":{},"event":{}{} }}"#,
            self.model.prediction(),
            event,
            trace
        )
    }
}
pub fn replay(seed: u64, batches: &[Batch], mode: Mode, fault: Option<Fault>) -> Result<Run> {
    replay_with(seed, batches, mode, fault, false)
}
pub fn replay_with(seed: u64, batches: &[Batch], mode: Mode, fault: Option<Fault>, counting: bool) -> Result<Run> {
    if batches.is_empty() || fault.is_some_and(|f| f.tick > batches.len()) {
        return Err("missing tick or empty trace".into());
    }
    let mut model = Learner::with_grammar(seed, counting);
    let mut states = Vec::with_capacity(batches.len());
    let mut event = None;
    for obs in batches {
        if let Some(e) = model.step(obs, mode, fault)? {
            event = Some(e);
        }
        states.push(model.state_json());
    }
    Ok(Run {
        model,
        states,
        event,
    })
}

const WIDTH: usize = 512;
type Row = [u8; WIDTH];

fn transition(row: &Row, law: u32) -> Batch {
    (0..WIDTH)
        .map(|i| {
            let n = (0..5).fold(0u8, |h, j| (h << 1) | row[(i + WIDTH + j - 2) % WIDTH]);
            (n, ((law >> n) & 1) as u8)
        })
        .collect()
}
fn output(batch: &Batch) -> Row {
    std::array::from_fn(|i| batch[i].1)
}
pub fn fixture(i: usize) -> Result<(u32, u64, Vec<Batch>)> {
    let law = include_str!("../examples/laws.txt")
        .lines()
        .nth(i)
        .ok_or("unknown scenario")?
        .parse()
        .map_err(|_| "invalid law")?;
    let mut rng = Rng(701000 + i as u64);
    let mut row = [0; WIDTH];
    for chunk in row.chunks_mut(64) {
        let word = rng.next();
        for (n, v) in chunk.iter_mut().enumerate() {
            *v = ((word >> n) & 1) as u8;
        }
    }
    let mut batches = vec![];
    for _ in 0..12 {
        let batch = transition(&row, law);
        row = output(&batch);
        batches.push(batch);
    }
    Ok((law, 401000 + i as u64 * 4, batches))
}

fn future(last: &Batch, law: u32, proposed: u32) -> usize {
    let mut actual = output(last);
    let mut pred = actual;
    let mut hits = 0;
    for _ in 0..8 {
        actual = output(&transition(&actual, law));
        pred = output(&transition(&pred, proposed));
        hits += actual.iter().zip(&pred).filter(|(x, y)| x == y).count();
    }
    hits
}

pub fn demo() -> Result<String> {
    let (law, seed, batches) = fixture(22)?;
    let plain = replay(seed, &batches, Mode::Plain, None)?;
    let mut out = vec![];
    let single = Change::Single(1, 1);
    let coherent = Change::Recorded {
        a: 248,
        b: 16,
        limit: 544,
        word: residues(9),
    };
    for (name, mode, change) in [
        ("reference", Mode::Plain, None),
        ("range", Mode::Range, Some(single)),
        ("triada", Mode::Triada, Some(single)),
        ("hybrid", Mode::Hybrid, Some(single)),
        ("coherent_triada", Mode::Triada, Some(coherent)),
        ("coherent_hybrid", Mode::Hybrid, Some(coherent)),
    ] {
        let fault = change.map(|change| Fault {
            tick: 1,
            slot: 22,
            change,
        });
        let run = replay(seed, &batches, mode, fault)?;
        let hits = future(&batches[11], law, run.model.laws().1);
        let first = run
            .states
            .iter()
            .zip(&plain.states)
            .position(|(a, b)| a != b)
            .map_or_else(|| "null".to_string(), |i| (i + 1).to_string());
        out.push(format!(
            r#""{}":{{"future":{},"first_divergence":{},"run":{}}}"#,
            name,
            hits,
            first,
            run.json(false)
        ));
    }
    Ok(format!("{{{}}}", out.join(",")))
}

fn fields(trial: &Run, reference: &Run, last: &Batch, law: u32) -> Result<String> {
    let (raw, effective) = trial.model.laws();
    let event = trial.event.as_ref().ok_or("missing fault event")?;
    let used = event.audit.used.ok_or("missing score")?;
    let matches = u8::from(trial.states == reference.states);
    let alarm = u8::from(event.retried);
    let hits = future(last, law, effective);
    Ok(format!(
        "{used},{alarm},{matches},{raw:032b},{effective:032b},{hits}"
    ))
}

/// Cross-language matrix. Neither the learner nor the simulator reads reference.csv.
pub fn matrix(out: &mut impl Write) -> Result<()> {
    for i in 0..32 {
        let (law, seed, batches) = fixture(i)?;
        let plain = replay(seed, &batches, Mode::Plain, None)?;
        let (raw, effective) = plain.model.laws();
        let hits = future(&batches[11], law, effective);
        for (c, &m) in MODS[..3].iter().enumerate() {
            for d in 1..m {
                let fault = Some(Fault {
                    tick: 1,
                    slot: i,
                    change: Change::Single(c, d),
                });
                let range = replay(seed, &batches, Mode::Range, fault)?;
                let expected = range.event.as_ref().ok_or("missing event")?.audit.expected;
                let triada = replay(seed, &batches, Mode::Triada, fault)?;
                let hybrid = replay(seed, &batches, Mode::Hybrid, fault)?;
                let row = |r: &Run| fields(r, &plain, &batches[11], law);
                writeln!(
                    out,
                    "{i},{c},{d},{raw:032b},{effective:032b},{hits},{expected},{},{},{}",
                    row(&range)?,
                    row(&triada)?,
                    row(&hybrid)?
                )
                .map_err(|e| e.to_string())?;
            }
        }
    }
    Ok(())
}

/// Two campaigns at all 12 ticks. The source observations remain unchanged.
pub fn coupled(out: &mut impl Write, common: bool) -> Result<()> {
    for i in 0..32 {
        let (law, seed, batches) = fixture(i)?;
        let plain = replay(seed, &batches, Mode::Plain, None)?;
        let hits = future(&batches[11], law, plain.model.laws().1);
        for tick in 1..=12 {
            let slot = (17 * i + 7 * tick) % 64;
            let probe = replay(
                seed,
                &batches,
                Mode::Triada,
                Some(Fault {
                    tick,
                    slot,
                    change: Change::Single(3, 1),
                }),
            )?;
            let e = probe.event.ok_or("missing probe")?;
            let x = e.audit.expected;
            let y = if common {
                if x < e.limit {
                    x + 1
                } else {
                    x - 1
                }
            } else if 2 * x == e.limit {
                x + 1
            } else {
                e.limit - x
            };
            let fault = Some(Fault {
                tick,
                slot,
                change: if common {
                    Change::Common
                } else {
                    Change::Recorded {
                        a: e.a,
                        b: e.b,
                        limit: e.limit,
                        word: residues(y),
                    }
                },
            });
            let a = replay(seed, &batches, Mode::Triada, fault)?;
            let b = replay(seed, &batches, Mode::Hybrid, fault)?;
            let ev = b.event.as_ref().ok_or("missing replay event")?;
            if ev.shadow != Some(x)
                || ev.audit.decoded != y
                || ev.audit.consistent != Some(true)
                || ev.audit.mismatched_moduli.is_empty() != common
            {
                return Err("unverified error injection".into());
            }
            writeln!(
                out,
                "{i},{tick},{slot},{x},{y},{hits},{},{}",
                fields(&a, &plain, &batches[11], law)?,
                fields(&b, &plain, &batches[11], law)?
            )
            .map_err(|e| e.to_string())?;
        }
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn known_replay() {
        let (law, seed, batches) = fixture(22).unwrap();
        let base = replay(seed, &batches, Mode::Plain, None).unwrap();
        for (mode, used, hits) in [
            (Mode::Range, 9, 2320),
            (Mode::Triada, 264, 4096),
            (Mode::Hybrid, 264, 4096),
        ] {
            let trial = replay(
                seed,
                &batches,
                mode,
                Some(Fault {
                    tick: 1,
                    slot: 22,
                    change: Change::Single(1, 1),
                }),
            )
            .unwrap();
            let e = trial.event.unwrap();
            assert_eq!((e.a, e.b, e.audit.used), (248, 16, Some(used)));
            assert_eq!(trial.states == base.states, used == 264);
            assert_eq!(future(&batches[11], law, trial.model.laws().1), hits);
        }
    }
    #[test]
    fn refuse_wrong_trace_binding() {
        let (_, seed, batches) = fixture(22).unwrap();
        let wrong = Change::Recorded {
            a: 249,
            b: 16,
            limit: 544,
            word: residues(9),
        };
        assert!(replay(
            seed,
            &batches,
            Mode::Hybrid,
            Some(Fault {
                tick: 1,
                slot: 22,
                change: wrong
            })
        )
        .is_err());
    }
}
