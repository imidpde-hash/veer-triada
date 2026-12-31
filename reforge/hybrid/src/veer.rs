//! VEER extended: 64 formula worlds, 16 parents, 24 children per tick.
use crate::formula::{self, Rng};
use crate::triada::{score, strength, Change, Event, Fault, Mode, CAPACITY};
use crate::Result;
use std::cmp::Reverse;
const SIZE: usize = 64;
pub const MAX_TICKS: usize = 128;
pub type Batch = Vec<(u8, u8)>;

pub fn parse_observations(csv: &str) -> Result<Vec<Batch>> {
    let mut lines = csv.lines();
    if lines.next() != Some("tick,hood,bit,count") {
        return Err("expected tick,hood,bit,count".into());
    }
    let mut batches: Vec<Batch> = vec![];
    for line in lines {
        // ASCII digits only, so "+1" is refused exactly as the Python reader refuses it.
        let fields: Vec<_> = line
            .split(',')
            .map(|s| if s.bytes().all(|c| c.is_ascii_digit()) { s.parse::<usize>() } else { "x".parse() })
            .collect::<std::result::Result<_, _>>()
            .map_err(|_| "invalid observation number")?;
        let [tick, n, b, count] = fields[..] else {
            return Err("expected four observation fields".into());
        };
        if tick == 0
            || tick > MAX_TICKS
            || tick < batches.len()
            || tick > batches.len() + 1
            || n >= 32
            || b > 1
            || count == 0
            || count >= CAPACITY as usize
        {
            return Err("invalid or out-of-order observation".into());
        }
        if tick > batches.len() {
            batches.push(vec![]);
        }
        let batch = &mut batches[tick - 1];
        if batch.len() + count + 32 >= CAPACITY as usize {
            return Err("observation batch too wide".into());
        }
        batch.extend(std::iter::repeat_n((n as u8, b as u8), count));
    }
    if batches.is_empty() {
        return Err("no observations".into());
    }
    Ok(batches)
}

#[derive(Clone)]
pub struct Learner {
    rng: Rng,
    genes: [String; SIZE],
    strength: [u32; SIZE],
    mask: u32,
    values: u32,
    lock: u32,
    tick: usize,
    clean: usize,
    counts: [u32; 32],
    streak: [u32; 32],
    counting: bool,
}

impl Learner {
    pub fn new(seed: u64) -> Self {
        Self::with_grammar(seed, false)
    }
    /// counting = true adds "at least k of a..e" and "exactly k" to the proposals.
    pub fn with_grammar(seed: u64, counting: bool) -> Self {
        let mut rng = Rng(seed);
        let genes = std::array::from_fn(|_| formula::random(&mut rng, 2));
        Self {
            rng,
            genes,
            strength: [0; SIZE],
            mask: 0,
            values: 0,
            lock: 0,
            tick: 0,
            clean: 0,
            counts: [0; 32],
            streak: [0; 32],
            counting,
        }
    }
    fn raw(&self) -> [u32; SIZE] {
        std::array::from_fn(|i| formula::evaluate(&self.genes[i]))
    }
    fn apply(&self, r: u32) -> u32 {
        (r & !self.lock) | (self.values & self.lock)
    }
    fn leader(&self, raw: &[u32; SIZE]) -> usize {
        let key = |i: usize| {
            (
                ((self.apply(raw[i]) ^ self.values) & self.mask).count_ones(),
                ((raw[i] ^ self.values) & self.mask).count_ones(),
                self.genes[i].len(),
                Reverse(self.strength[i]),
                &self.genes[i],
                i,
            )
        };
        (1..SIZE).fold(0, |best, i| if key(i) < key(best) { i } else { best })
    }
    pub fn laws(&self) -> (u32, u32) {
        let raw = self.raw();
        let best = raw[self.leader(&raw)];
        (best, self.apply(best))
    }
    pub fn prediction(&self) -> String {
        let raw = self.raw();
        let best = self.leader(&raw);
        let mut vote = 0;
        let mut forks = vec![];
        for n in 0..32 {
            let k = 1u32 << n;
            let ones = raw.iter().filter(|&&r| self.apply(r) & k != 0).count();
            if ones > 32 || (ones == 32 && self.apply(raw[best]) & k != 0) {
                vote |= k;
            }
            if self.mask & k == 0 {
                forks.push([n as usize, ones, SIZE - ones]);
            }
        }
        format!(
            r#"{{"ticks":{},"formula":"{}","raw":{},"effective":{},"vote":{},"known_mask":{},"locked":{},"forks":{:?}}}"#,
            self.tick,
            self.genes[best],
            raw[best],
            self.apply(raw[best]),
            vote,
            self.mask,
            self.lock,
            forks
        )
    }

    /// State keys mirror the reference Learner.state(). Genes use a fixed ASCII grammar.
    pub fn state_json(&self) -> String {
        format!(
            r#"{{"mode":"{}","induction":true,"rng":{},"genes":{:?},"strength":{:?},"mask":{},"values":{},"lock":{},"tact":{},"clean":{},"counts":{:?},"streak":{:?}}}"#,
            if self.counting { "counting" } else { "extended" },
            self.rng.0,
            self.genes,
            self.strength,
            self.mask,
            self.values,
            self.lock,
            self.tick,
            self.clean,
            self.counts,
            self.streak
        )
    }

    /// Validate and score every candidate before committing any training state.
    pub fn step(
        &mut self,
        obs: &[(u8, u8)],
        mode: Mode,
        fault: Option<Fault>,
    ) -> Result<Option<Event>> {
        if self.tick >= MAX_TICKS || obs.is_empty() || obs.len() >= CAPACITY as usize - 32 {
            return Err("invalid batch length or too many ticks".into());
        }
        if fault.is_some_and(|f| f.slot >= SIZE || f.tick == 0 || f.tick > MAX_TICKS) {
            return Err("invalid event coordinates".into());
        }
        let mut freq = [0u32; 32];
        let (mut touched, mut bits) = (0u32, 0u32);
        let mut witness: [Option<u8>; 32] = std::array::from_fn(|n| {
            if self.mask >> n & 1 == 1 {
                Some(((self.values >> n) & 1) as u8)
            } else {
                None
            }
        });
        for &(n, b) in obs {
            if n > 31 || b > 1 {
                return Err("invalid neighborhood or bit".into());
            }
            let k = 1u32 << n;
            if touched & k != 0 && (bits >> n) & 1 != u32::from(b) {
                return Err("contradictory observations within one tick".into());
            }
            touched |= k;
            bits |= u32::from(b) << n;
            freq[n as usize] += 1;
            witness[n as usize] = Some(b);
        }
        let raw = self.raw();
        let previous = raw.map(|r| self.apply(r));
        let changed = (bits ^ self.values) & touched & self.mask;
        let mask = self.mask | touched;
        let values = (self.values & !touched) | bits;
        let base = obs.len() as u32 + 32;
        // Independent count for the recount: its own tally, built in a separate pass straight from the
        // observations and turned into bit planes (plane k holds bit k of each neighbourhood's count).
        // It shares nothing with `freq`; per world the count is then a few popcounts.
        let mut planes = [0u32; 12];
        let mut used = 0;
        if mode == Mode::Hybrid {
            let mut tally = [0u32; 32];
            for &(n, _) in obs {
                tally[usize::from(n)] += 1;
            }
            for (n, &t) in tally.iter().enumerate() {
                for (k, plane) in planes.iter_mut().enumerate() {
                    *plane |= ((t >> k) & 1) << n;
                }
                used = used.max((u32::BITS - t.leading_zeros()) as usize);
            }
        }
        // The witness table (rebuilt from each observation, not from `mask` and `values`) as two masks.
        let (seen, seen_bits) = witness.iter().enumerate().fold((0u32, 0u32), |(m, b), (n, v)| match v {
            Some(x) => (m | 1 << n, b | u32::from(*x) << n),
            None => (m, b),
        });
        let mut surprise = [0u32; SIZE];
        let mut fresh = self.strength;
        let mut event = None;
        for (i, &w) in previous.iter().enumerate() {
            let mut diff = (w ^ bits) & touched;
            let mut now = 0;
            while diff != 0 {
                now += freq[diff.trailing_zeros() as usize];
                diff &= diff - 1;
            }
            let memory = ((w ^ values) & mask).count_ones();
            let change = fault
                .filter(|f| f.tick == self.tick + 1 && f.slot == i)
                .map(|f| f.change);
            // A miscount happens where the main tally is read, before anything else sees it.
            let now = match change {
                Some(Change::Count) if now + memory < base => now + 1,
                Some(Change::Count) if now > 0 => now - 1,
                _ => now,
            };
            let shadow = (mode == Mode::Hybrid).then(|| {
                // Independent route: bit planes of the separate tally, and the witness masks for memory.
                let wrong = (w ^ bits) & touched;
                let current: u32 = planes[..used].iter().enumerate().map(|(k, p)| (wrong & p).count_ones() << k).sum();
                let remembered = ((w ^ seen_bits) & seen).count_ones();
                current + remembered
            });
            let (score_change, strength_change) = match change {
                Some(Change::Strength(c, d)) => (None, Some((c, d))),
                Some(Change::Count) => (None, None),
                other => (other, None),
            };
            let (s, e) = score(now, memory, base, mode, shadow, score_change)?;
            surprise[i] = s;
            if e.is_some() {
                event = e;
            }
            fresh[i] = strength(self.strength[i], base, s, mode, strength_change)?.0;
        }
        let mut order: [usize; SIZE] = std::array::from_fn(|i| i);
        let key = |i: usize| {
            (
                ((raw[i] ^ values) & mask).count_ones(),
                surprise[i],
                self.genes[i].len(),
                Reverse(fresh[i]),
                &self.genes[i],
                i,
            )
        };
        order.sort_unstable_by(|&i, &j| key(i).cmp(&key(j)));
        if mode != Mode::Plain && order.windows(2).any(|p| key(p[0]) > key(p[1])) {
            return Err("selection order check failed, tick aborted".into());
        }
        // No fallible operation below this point.
        self.lock &= !changed;
        self.mask = mask;
        self.values = values;
        for (n, &f) in freq.iter().enumerate() {
            if changed >> n & 1 == 1 {
                self.streak[n] = 0;
                self.counts[n] = 0;
            }
            self.counts[n] += f;
        }
        self.strength = fresh;
        let top = &order[..16];
        for n in 0..32 {
            let k = 1u32 << n;
            if mask & !self.lock & k == 0 {
                continue;
            }
            let votes = top
                .iter()
                .filter(|&&i| (previous[i] ^ values) & k == 0)
                .count();
            self.streak[n] = if votes >= 12 { self.streak[n] + 1 } else { 0 };
            if self.streak[n] >= 3 {
                self.lock |= k;
            }
        }
        let proposals = formula::propose(mask, values, self.counting);
        for (j, &slot) in order[40..].iter().enumerate() {
            let a = top[self.rng.below(16)];
            let b = top[self.rng.below(16)];
            self.genes[slot] = if j < 4 {
                proposals[j].to_owned()
            } else {
                formula::breed(&self.genes[a], &self.genes[b], &mut self.rng)
            };
            self.strength[slot] = (self.strength[a] + self.strength[b]) >> 1;
        }
        self.tick += 1;
        self.clean = if surprise[order[0]] == 0 {
            self.clean + 1
        } else {
            0
        };
        Ok(event)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::triada::Change;
    #[test]
    fn atomic_failure() {
        let mut model = Learner::new(42);
        model.step(&[(0, 1)], Mode::Hybrid, None).unwrap();
        let first = model.state_json();
        for obs in [vec![], vec![(0, 0), (0, 1)], vec![(32, 1)], vec![(5, 2)]] {
            assert!(model.step(&obs, Mode::Hybrid, None).is_err());
        }
        let f = Fault {
            tick: 2,
            slot: 63,
            change: Change::Persistent(1, 1),
        };
        assert!(model.step(&[(0, 0)], Mode::Hybrid, Some(f)).is_err());
        assert_eq!(model.state_json(), first);
    }
    #[test]
    fn thaw() {
        let mut model = Learner::new(9);
        for _ in 0..8 {
            model.step(&[(4, 1)], Mode::Hybrid, None).unwrap();
        }
        assert_eq!(model.lock, 16);
        model.step(&[(4, 0)], Mode::Hybrid, None).unwrap();
        assert_eq!(model.lock, 0);
    }
    #[test]
    fn bounds() {
        for s in [
            "1,1,1,1",
            "tick,hood,bit,count\n2,0,1,2",
            "tick,hood,bit,count\n1,0,1,4048",
            "tick,hood,bit,count\n1,0,4,1",
        ] {
            assert!(parse_observations(s).is_err());
        }
    }
}
