//! Fixed n=4 residue arithmetic for bounded VEER scores.
use crate::Result;
pub const MODS: [u32; 4] = [15, 16, 17, 31];
pub const CAPACITY: u32 = 4080;
pub type Word = [u32; 4];

pub fn residues(value: u32) -> Word {
    MODS.map(|m| value % m)
}

fn sum_word(a: u32, b: u32) -> Word {
    MODS.map(|m| (a % m + b % m) % m)
}

fn decode(w: &[u32]) -> u32 {
    // CRT weights M/m * inverse(M/m modulo m) for the information channels.
    (2176 * w[0] + 3825 * w[1] + 2160 * w[2]) % CAPACITY
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Audit {
    pub expected: u32,
    pub decoded: u32,
    pub range_ok: bool,
    pub consistent: Option<bool>,
    pub mismatched_moduli: Vec<u32>,
    pub used: Option<u32>,
}

fn nullable<T: std::fmt::Display>(x: Option<T>) -> String {
    x.map_or_else(|| "null".to_owned(), |v| v.to_string())
}

impl Audit {
    pub fn json(&self) -> String {
        format!(
            r#"{{"expected":{},"decoded":{},"range_ok":{},"consistent":{},"mismatched_moduli":{:?},"matches_operands":{},"used":{},"used_ok":{}}}"#,
            self.expected,
            self.decoded,
            self.range_ok,
            nullable(self.consistent),
            self.mismatched_moduli,
            self.mismatched_moduli.is_empty(),
            nullable(self.used),
            nullable(self.used.map(|x| x == self.expected))
        )
    }
}

pub fn analyze(a: u32, b: u32, limit: u32, word: &[u32], used: Option<u32>) -> Result<Audit> {
    if limit >= CAPACITY || b > limit || a > limit - b || used.is_some_and(|x| x >= CAPACITY) {
        return Err("unrepresentable score or bound".into());
    }
    if !(3..=4).contains(&word.len()) || word.iter().zip(MODS).any(|(&v, m)| v >= m) {
        return Err("invalid residue word".into());
    }
    let decoded = decode(word);
    let mismatched_moduli = word
        .iter()
        .zip(residues(a + b))
        .zip(MODS)
        .filter_map(|((&v, w), m)| (v != w).then_some(m))
        .collect();
    Ok(Audit {
        expected: a + b,
        decoded,
        range_ok: decoded <= limit,
        consistent: word.get(3).map(|&r| decoded % 31 == r),
        mismatched_moduli,
        used,
    })
}

pub fn audit_row(line: &str) -> Result<Audit> {
    let f: Vec<_> = line.trim().split(',').collect();
    if f.len() != 8 {
        return Err("expected a,b,limit,r15,r16,r17,r31,used".into());
    }
    let number = |x: &str| -> Result<u32> {
        if !x.bytes().all(|c| c.is_ascii_digit()) {
            return Err("invalid decimal".into());
        }
        x.parse().map_err(|_| "invalid decimal".into())
    };
    let mut word = vec![number(f[3])?, number(f[4])?, number(f[5])?];
    if f[6] != "-" {
        word.push(number(f[6])?);
    }
    let used = if f[7] == "-" {
        None
    } else {
        Some(number(f[7])?)
    };
    analyze(number(f[0])?, number(f[1])?, number(f[2])?, &word, used)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    Plain,
    Range,
    Triada,
    Hybrid,
}
impl Mode {
    pub fn parse(name: &str) -> Result<Self> {
        match name {
            "plain" => Ok(Self::Plain),
            "range" => Ok(Self::Range),
            "triada" => Ok(Self::Triada),
            "hybrid" => Ok(Self::Hybrid),
            _ => Err("expected plain, range, triada or hybrid".into()),
        }
    }
}
#[derive(Clone, Copy, Debug)]
pub enum Change {
    Single(usize, u32),
    Persistent(usize, u32),
    Coherent,
    Common,
    // Use the actually recorded first attempt, only if the operands align.
    Recorded {
        a: u32,
        b: u32,
        limit: u32,
        word: Word,
    },
}
#[derive(Clone, Copy, Debug)]
pub struct Fault {
    pub tick: usize,
    pub slot: usize,
    pub change: Change,
}

#[derive(Debug)]
pub struct Event {
    pub a: u32,
    pub b: u32,
    pub limit: u32,
    pub word: Vec<u32>,
    pub audit: Audit,
    pub retried: bool,
    pub shadow: Option<u32>,
}
impl Event {
    pub fn json(&self) -> String {
        format!(
            r#"{{"operands":[{},{}],"limit":{},"after":{:?},"accepted":{},"used":{},"shadow":{},"audit":{}}}"#,
            self.a,
            self.b,
            self.limit,
            self.word,
            !self.retried,
            nullable(self.audit.used),
            nullable(self.shadow),
            self.audit.json()
        )
    }
}

/// A second rejection aborts the caller's whole tick. The shadow is computed
/// directly from observations, outside the two score operands.
pub fn score(
    a: u32,
    b: u32,
    limit: u32,
    mode: Mode,
    shadow: Option<u32>,
    fault: Option<Change>,
) -> Result<(u32, Option<Event>)> {
    if limit >= CAPACITY || b > limit || a > limit - b {
        return Err("score overflow".into());
    }
    if mode == Mode::Plain {
        return if fault.is_some() {
            Err("plain mode has no injected channels".into())
        } else {
            Ok((a + b, None))
        };
    }
    if mode == Mode::Hybrid && shadow.is_none() {
        return Err("missing independent score".into());
    }
    let width = if mode == Mode::Range { 3 } else { 4 };
    let mut event = None;
    for attempt in 0..2 {
        let mut left = a;
        let mut word = sum_word(a, b);
        if let Some(change) = fault.filter(|f| attempt == 0 || matches!(f, Change::Persistent(..)))
        {
            match change {
                Change::Single(c, d) | Change::Persistent(c, d) => {
                    if c >= width || d == 0 || d >= MODS[c] {
                        return Err("bad residue change".into());
                    }
                    word[c] = (word[c] + d) % MODS[c];
                }
                Change::Coherent => {
                    if limit == 0 {
                        return Err("no alternative score".into());
                    }
                    word = residues(if a + b < limit { a + b + 1 } else { a + b - 1 });
                }
                Change::Common => {
                    if a + b == limit && a == 0 {
                        return Err("no alternative operand".into());
                    }
                    // This transient error precedes *both* the direct sum and
                    // the RNS encoding. Only the observation scan has clean inputs.
                    left = if a + b < limit { a + 1 } else { a - 1 };
                    word = sum_word(left, b);
                }
                Change::Recorded {
                    a: x,
                    b: y,
                    limit: z,
                    word: w,
                } => {
                    if (a, b, limit) != (x, y, z) || width != 4 {
                        return Err("record does not match replay position or mode".into());
                    }
                    word = w;
                }
            }
        }
        let view = &word[..width];
        let audit = analyze(left, b, limit, view, None)?;
        let result = audit.decoded;
        let ok = audit.range_ok
            && audit.consistent != Some(false)
            && (mode != Mode::Hybrid
                || (shadow == Some(result) && audit.mismatched_moduli.is_empty()));
        if attempt == 0 && (fault.is_some() || !ok) {
            event = Some(Event {
                a: left,
                b,
                limit,
                word: view.to_vec(),
                audit,
                retried: !ok,
                shadow,
            });
        }
        if ok {
            if let Some(e) = &mut event {
                e.audit.used = Some(result);
            }
            return Ok((result, event));
        }
    }
    Err("second arithmetic check failed, tick aborted".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exhaustive_single_channel() {
        let mut changed = 0;
        for x in 0..CAPACITY {
            let w = residues(x);
            let good = analyze(x, 0, CAPACITY - 1, &w, None).unwrap();
            assert_eq!(good.decoded, x);
            assert_eq!(good.consistent, Some(true));
            for (c, m) in MODS.into_iter().enumerate() {
                for d in 1..m {
                    let mut r = w;
                    r[c] = (r[c] + d) % m;
                    let a = analyze(x, 0, CAPACITY - 1, &r, None).unwrap();
                    assert_eq!(a.consistent, Some(false));
                    assert_eq!(a.mismatched_moduli, [m]);
                    changed += 1;
                }
            }
        }
        assert_eq!(changed, 306000);
    }
    #[test]
    fn no_false_certainty() {
        let bad = audit_row("248,16,544,9,9,9,-,9").unwrap();
        assert_eq!((bad.expected, bad.decoded, bad.consistent), (264, 9, None));
        let other = audit_row("248,16,544,9,9,9,9,9").unwrap();
        assert_eq!(other.consistent, Some(true));
        assert_eq!(other.mismatched_moduli, [16, 31]);
        for s in [
            "1,1,1,2,2,2,2,2",
            "1,0,1,15,1,1,1,-",
            "4294967295,1,2,1,1,1,1,1",
            "1,0,4080,1,1,1,1,1",
            "--",
            "1,0,1,0,0,0,31,-",
        ] {
            assert!(audit_row(s).is_err());
        }
    }
    #[test]
    fn shared_bad_operand_evades_direct_addition() {
        let (_, ev) = score(248, 16, 544, Mode::Hybrid, Some(264), Some(Change::Common)).unwrap();
        let event = ev.unwrap();
        assert_eq!(event.audit.consistent, Some(true));
        assert!(event.audit.mismatched_moduli.is_empty());
        assert_eq!(event.a, 249);
        assert_eq!(event.audit.expected, 265);
        assert_eq!(event.audit.used, Some(264));
        assert!(event.retried);
    }
    #[test]
    fn independent_check() {
        for change in [Change::Common, Change::Coherent] {
            assert_eq!(
                score(248, 16, 544, Mode::Triada, None, Some(change))
                    .unwrap()
                    .0,
                265
            );
            assert_eq!(
                score(248, 16, 544, Mode::Hybrid, Some(264), Some(change))
                    .unwrap()
                    .0,
                264
            );
        }
        assert!(score(248, 16, 544, Mode::Hybrid, Some(265), None).is_err());
    }
}
