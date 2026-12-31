//! Checks the unchanged core in ../hybrid from outside, through its public functions only.
#![forbid(unsafe_code)]
use std::hint::black_box;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::time::{Duration, Instant};
use veer_triada::experiment::fixture;
use veer_triada::triada::{audit_row, score, strength, Change, Fault, Mode, CAPACITY, MODS, SMODS};
use veer_triada::veer::{parse_observations, Learner};

const LIMIT: u32 = CAPACITY - 1; // the loosest range check, so the other layers get no help

/// Histories, their counters, broken texts tried, and the first failing case with its message.
type Outcome = (u64, [u64; 3], u64, Option<(u64, String)>);

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E3779B97F4A7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EB);
        z ^ (z >> 31)
    }
    fn below(&mut self, n: usize) -> usize {
        (self.next() % n as u64) as usize
    }
}

/// Split 0..CAPACITY between threads and add up what each one returns.
fn parallel(work: impl Fn(u32) -> [u64; 2] + Sync) -> [u64; 2] {
    let threads = std::thread::available_parallelism().map_or(1, |n| (n.get() / 2).clamp(1, 8)) as u32;
    std::thread::scope(|s| {
        let jobs: Vec<_> = (0..threads)
            .map(|t| {
                let work = &work;
                s.spawn(move || {
                    (t..CAPACITY).step_by(threads as usize).fold([0; 2], |sum, x| {
                        let r = work(x);
                        [sum[0] + r[0], sum[1] + r[1]]
                    })
                })
            })
            .collect();
        jobs.into_iter().map(|j| j.join().expect("a proof case failed")).fold([0; 2], |a, b| [a[0] + b[0], a[1] + b[1]])
    })
}

/// Complete enumeration. Any counterexample stops the program with a message.
fn prove() {
    let start = Instant::now();
    let sums = parallel(|a| {
        for b in 0..CAPACITY - a {
            for (mode, shadow) in [(Mode::Triada, None), (Mode::Hybrid, Some(a + b))] {
                let (value, event) = score(a, b, LIMIT, mode, shadow, None).unwrap();
                assert!(value == a + b && event.is_none(), "false alarm or wrong sum: {a}+{b}");
            }
        }
        [u64::from(CAPACITY - a), 0]
    })[0];
    let single = parallel(|a| {
        let mut n = 0;
        for b in 0..CAPACITY - a {
            for (channel, m) in MODS.into_iter().enumerate() {
                for delta in 1..m {
                    let (value, event) =
                        score(a, b, LIMIT, Mode::Triada, None, Some(Change::Single(channel, delta))).unwrap();
                    assert!(value == a + b && event.is_some_and(|e| e.retried), "missed: {a}+{b} {channel} {delta}");
                    n += 1;
                }
            }
        }
        [n, 0]
    })[0];
    let operand = parallel(|a| {
        let (mut n, mut slipped) = (0, 0);
        for b in 0..CAPACITY - a {
            if a == 0 && b == LIMIT {
                continue; // there is no other operand to swap in
            }
            let (value, event) = score(a, b, LIMIT, Mode::Hybrid, Some(a + b), Some(Change::Common)).unwrap();
            assert!(value == a + b && event.is_some_and(|e| e.retried), "missed operand error: {a}+{b}");
            let (value, _) = score(a, b, LIMIT, Mode::Triada, None, Some(Change::Common)).unwrap();
            n += 1;
            slipped += u64::from(value != a + b);
        }
        [n, slipped]
    });
    let any = parallel(|x| {
        let (mut words, mut slipped) = (0, 0);
        for r0 in 0..MODS[0] {
            for r1 in 0..MODS[1] {
                for r2 in 0..MODS[2] {
                    for r3 in 0..MODS[3] {
                        let word = [r0, r1, r2, r3];
                        if word == MODS.map(|m| x % m) {
                            continue;
                        }
                        let change = || Some(Change::Recorded { a: x, b: 0, limit: LIMIT, word });
                        let (value, _) = score(x, 0, LIMIT, Mode::Hybrid, Some(x), change()).unwrap();
                        assert_eq!(value, x, "hybrid accepted {word:?} for {x}");
                        let (value, _) = score(x, 0, LIMIT, Mode::Triada, None, change()).unwrap();
                        words += 1;
                        slipped += u64::from(value != x);
                    }
                }
            }
        }
        [words, slipped]
    });
    let strengths = parallel(|x| {
        let mut n = 0;
        for s in [x, 4 * x + 1, 16 * x + 3] {
            for base in [32, 544, LIMIT] {
                for error in [0, base / 2, base] {
                    let want = s + base - error - (s >> 2);
                    assert_eq!(strength(s, base, error, Mode::Hybrid, None).unwrap(), (want, false), "strength {s}");
                    for (c, m) in SMODS.into_iter().enumerate() {
                        for d in 1..m as u32 {
                            let got = strength(s, base, error, Mode::Triada, Some((c, d))).unwrap();
                            assert_eq!(got, (want, true), "missed strength fault: {s} {c} {d}");
                            n += 1;
                        }
                    }
                }
            }
        }
        [n, 0]
    })[0];
    let persistent = parallel(|x| {
        let mut n = 0;
        for (channel, m) in MODS.into_iter().enumerate() {
            for delta in 1..m {
                let fault = Some(Change::Persistent(channel, delta));
                assert!(score(x, 0, LIMIT, Mode::Triada, None, fault).is_err(), "persistent fault accepted: {x}");
                n += 1;
            }
        }
        [n, 0]
    })[0];
    println!(
        r#"{{"range":"every a+b from 0 to {LIMIT}","correct_sums":{sums},"single_faults_all_caught_by_triada":{single},"arbitrary_corrupted_words_all_caught_by_hybrid":{},"of_those_missed_by_triada_alone":{},"wrong_operands_all_caught_by_hybrid":{},"wrong_operands_missed_by_triada_alone":{},"lasting_faults_all_stopped":{persistent},"strength_faults_all_caught_by_triada":{strengths},"seconds":{:.1}}}"#,
        any[0],
        any[1],
        operand[0],
        operand[1],
        start.elapsed().as_secs_f64()
    );
}

/// Random learning histories with errors injected; the guarded swarm must follow the clean one.
fn history(seed: u64) -> [u64; 3] {
    let mut rng = Rng(seed);
    let learner_seed = rng.next();
    let counting = rng.below(2) == 1;
    let (mut plain, mut guarded) = (Learner::with_grammar(learner_seed, counting), Learner::with_grammar(learner_seed, counting));
    let mut law = rng.next() as u32;
    let mut counts = [0; 3];
    for tick in 1..=1 + rng.below(16) {
        if rng.below(8) == 0 {
            law = rng.next() as u32; // the hidden rule changes
        }
        let width = [1, 5, 32, 64, 512][rng.below(5)];
        let mut obs: Vec<(u8, u8)> = (0..width)
            .map(|_| {
                let n = rng.below(32) as u8;
                (n, ((law >> n) & 1) as u8)
            })
            .collect();
        match rng.below(12) {
            0 => obs.clear(),
            1 => obs.push((obs[0].0, 1 - obs[0].1)), // contradiction
            2 => obs.push((32 + rng.below(224) as u8, 0)),
            3 => obs.push((0, 2 + rng.below(254) as u8)),
            _ => {}
        }
        let before = guarded.state_json();
        let slot = rng.below(64);
        let channel = rng.below(4);
        let delta = 1 + rng.below(MODS[channel] as usize - 1) as u32;
        let fault = |change| Some(Fault { tick, slot, change });
        if guarded.step(&obs, Mode::Hybrid, fault(Change::Persistent(channel, delta))).is_ok() {
            panic!("lasting fault accepted");
        }
        assert_eq!(guarded.state_json(), before, "a failed tick changed the swarm");
        let change = match rng.below(5) {
            0 => Change::Single(channel, delta),
            1 => Change::Coherent,
            2 => Change::Common,
            3 => Change::Count,
            _ => Change::Strength(channel, 1 + rng.below(SMODS[channel] as usize - 1) as u32),
        };
        let clean = plain.step(&obs, Mode::Plain, None);
        let mut result = guarded.step(&obs, Mode::Hybrid, fault(change));
        if clean.is_ok() && result.is_err() {
            // This error could not be formed for these operands; repeat the tick without it.
            assert_eq!(guarded.state_json(), before, "a refused tick changed the swarm");
            result = guarded.step(&obs, Mode::Hybrid, None);
            counts[2] += 1;
        } else if clean.is_ok() {
            counts[1] += 1;
        }
        assert_eq!(clean.is_ok(), result.is_ok(), "plain and guarded disagree on validity");
        assert_eq!(plain.state_json(), guarded.state_json(), "an injected fault changed learning");
        if clean.is_err() {
            return counts; // ticks are numbered, so a refused batch ends this history
        }
        counts[0] += 1;
    }
    counts
}

fn garbage(rng: &mut Rng) -> String {
    let mut text = String::from("tick,hood,bit,count\n1,4,0,3\n1,6,1,4\n2,6,1,1\n").into_bytes();
    if rng.below(2) == 0 {
        text = b"248,16,544,9,9,9,16,264".to_vec();
    }
    for _ in 0..1 + rng.below(5) {
        let i = rng.below(text.len());
        match rng.below(3) {
            0 => text[i] = b"0123456789,-+\n\r x\xff"[rng.below(18)],
            1 => text.insert(i, b"0123456789,-+\n\r x\xff"[rng.below(18)]),
            _ => drop(text.remove(i)),
        }
    }
    String::from_utf8_lossy(&text).into_owned()
}

fn fuzz(seconds: u64, seed: u64) {
    std::panic::set_hook(Box::new(|_| {}));
    let threads = std::thread::available_parallelism().map_or(1, |n| (n.get() / 2).clamp(1, 8)) as u64;
    let end = Instant::now() + Duration::from_secs(seconds);
    let results: Vec<_> = std::thread::scope(|s| {
        let jobs: Vec<_> = (0..threads)
            .map(|t| {
                s.spawn(move || {
                    let (mut n, mut totals, mut texts) = (0u64, [0u64; 3], 0u64);
                    let mut failure = None;
                    while Instant::now() < end && failure.is_none() {
                        let case = seed.wrapping_add((n * threads + t).wrapping_mul(0x9E3779B97F4A7C15));
                        n += 1;
                        let run = catch_unwind(AssertUnwindSafe(|| {
                            let mut rng = Rng(case ^ 0x55);
                            for _ in 0..200 {
                                let text = garbage(&mut rng);
                                let _ = audit_row(&text);
                                if let Ok(batches) = parse_observations(&text) {
                                    assert!(batches.iter().flatten().all(|&(n, b)| n < 32 && b < 2));
                                }
                            }
                            history(case)
                        }));
                        match run {
                            Ok(c) => (0..3).for_each(|i| totals[i] += c[i]),
                            Err(e) => {
                                let text = e.downcast_ref::<String>().cloned();
                                let text = text.or(e.downcast_ref::<&str>().map(|s| s.to_string()));
                                failure = Some((case, text.unwrap_or_default().chars().take(200).collect::<String>()));
                            }
                        }
                        texts += 200;
                    }
                    (n, totals, texts, failure)
                })
            })
            .collect();
        jobs.into_iter().map(|j| j.join().unwrap()).collect()
    });
    let sum = |f: &dyn Fn(&Outcome) -> u64| results.iter().map(f).sum::<u64>();
    let failures: Vec<_> = results.iter().filter_map(|r| r.3.as_ref()).collect();
    println!(
        r#"{{"histories":{},"ticks":{},"faults_undone_by_retry":{},"faults_that_stopped_the_step":{},"lasting_faults_refused":{},"broken_texts_parsed":{},"failures":{:?}}}"#,
        sum(&|r| r.0),
        sum(&|r| r.1[0]),
        sum(&|r| r.1[1]),
        sum(&|r| r.1[2]),
        sum(&|r| r.1[0]),
        sum(&|r| r.2),
        failures.iter().map(|f| format!("case {}: {}", f.0, f.1)).collect::<Vec<_>>()
    );
    if !failures.is_empty() {
        std::process::exit(1);
    }
}

fn median(mut v: Vec<f64>) -> f64 {
    v.sort_by(f64::total_cmp);
    v[v.len() / 2]
}

/// Modes take turns inside every round, so slow drift of the computer hits all of them.
fn speed() {
    const MODES: [(&str, Mode); 4] =
        [("plain", Mode::Plain), ("range", Mode::Range), ("triada", Mode::Triada), ("hybrid", Mode::Hybrid)];
    let mut rng = Rng(7);
    let pairs: Vec<(u32, u32)> = (0..200_000)
        .map(|_| {
            let a = rng.below(CAPACITY as usize) as u32;
            (a, rng.below((CAPACITY - a) as usize) as u32)
        })
        .collect();
    let histories: Vec<_> = (0..32).map(|i| fixture(i).unwrap()).collect();
    let (mut sums, mut ticks) = (vec![vec![]; 4], vec![vec![]; 4]);
    for round in 0..16 {
        for k in 0..4 {
            let m = (k + round) % 4;
            let mode = MODES[m].1;
            let t = Instant::now();
            for &(a, b) in &pairs {
                black_box(score(black_box(a), black_box(b), LIMIT, mode, Some(a + b), None).unwrap());
            }
            let sum_ns = t.elapsed().as_secs_f64() * 1e9 / pairs.len() as f64;
            let t = Instant::now();
            for (_, seed, batches) in &histories {
                let mut model = Learner::new(*seed);
                for batch in batches {
                    model.step(batch, mode, None).unwrap();
                }
                black_box(model.laws());
            }
            let tick_us = t.elapsed().as_secs_f64() * 1e6 / (32.0 * 12.0);
            if round > 0 {
                sums[m].push(sum_ns); // the first round only warms up
                ticks[m].push(tick_us);
            }
        }
    }
    let base = (median(sums[0].clone()), median(ticks[0].clone()));
    let rows: Vec<_> = (0..4)
        .map(|m| {
            let (s, t) = (median(sums[m].clone()), median(ticks[m].clone()));
            format!(
                r#""{}":{{"ns_per_checked_sum":{s:.1},"us_per_learning_tick":{t:.1},"tick_cost_vs_plain":{:.3}}}"#,
                MODES[m].0,
                t / base.1
            )
        })
        .collect();
    println!(r#"{{"rounds":15,"tick":"64 worlds, 512 observations",{}}}"#, rows.join(","));
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let number = |i: usize, default: u64| args.get(i).and_then(|s| s.parse().ok()).unwrap_or(default);
    match args.first().map(String::as_str) {
        Some("prove") => prove(),
        Some("fuzz") => fuzz(number(1, 20), number(2, 1)),
        Some("speed") => speed(),
        _ => {
            eprintln!("usage: reforge-lab prove | fuzz [SECONDS] [SEED] | speed");
            std::process::exit(2);
        }
    }
}
