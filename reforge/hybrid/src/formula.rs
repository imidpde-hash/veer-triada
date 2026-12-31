//! Prefix Boolean trees. Bit n evaluates the tree on neighborhood n.
use std::collections::BTreeMap;
use std::sync::OnceLock;
const LEAVES: &[u8] = b"abcdeABCDE01";
const OPS: &[u8] = b"&|^?#";
/// Counting leaves, proposals only: f..j = at least 1..5 of a..e are on, k..o = exactly 0..4 are on.
const COUNTING: &[u8] = b"fghijklmno";

fn counting(c: u8) -> u32 {
    (0..32u32)
        .filter(|n| match c {
            b'f'..=b'j' => n.count_ones() > u32::from(c - b'f'),
            _ => n.count_ones() == u32::from(c - b'k'),
        })
        .fold(0, |rule, n| rule | 1 << n)
}

#[derive(Clone)]
pub(crate) struct Rng(pub u64);
impl Rng {
    pub fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E3779B97F4A7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EB);
        z ^ (z >> 31)
    }
    pub fn below(&mut self, n: usize) -> usize {
        let span = 1u128 << 64;
        let cutoff = span - span % (n as u128);
        loop {
            let v = self.next();
            if (v as u128) < cutoff {
                return (v % (n as u64)) as usize;
            }
        }
    }
}

fn arity(c: u8) -> usize {
    match c {
        b'?' | b'#' => 3,
        b'&' | b'|' | b'^' => 2,
        _ => 0,
    }
}

// This evaluator only sees trees produced by the bounded grammar below.
pub(crate) fn evaluate(code: &str) -> u32 {
    let mut stack = [0u32; 15];
    let mut pos = 0;
    for c in code.bytes().rev() {
        let n = arity(c);
        pos -= n;
        stack[pos] = match c {
            b'&' => stack[pos + 1] & stack[pos],
            b'|' => stack[pos + 1] | stack[pos],
            b'^' => stack[pos + 1] ^ stack[pos],
            b'?' => (stack[pos + 2] & stack[pos + 1]) | (!stack[pos + 2] & stack[pos]),
            b'#' => {
                (stack[pos + 2] & stack[pos + 1])
                    | (stack[pos + 2] & stack[pos])
                    | (stack[pos + 1] & stack[pos])
            }
            b'0' => 0,
            b'1' => u32::MAX,
            b'f'..=b'o' => counting(c),
            _ => {
                let x = [0xffff0000, 0xff00ff00, 0xf0f0f0f0, 0xcccccccc, 0xaaaaaaaa]
                    [(c.to_ascii_lowercase() - b'a') as usize];
                if c.is_ascii_uppercase() {
                    !x
                } else {
                    x
                }
            }
        };
        pos += 1;
    }
    debug_assert_eq!(pos, 1);
    stack[0]
}

pub(crate) fn random(rng: &mut Rng, depth: u8) -> String {
    if depth == 0 || rng.below(5) < 2 {
        return (LEAVES[rng.below(LEAVES.len())] as char).to_string();
    }
    let op = OPS[rng.below(5)];
    let mut p = (op as char).to_string();
    for _ in 0..arity(op) {
        p += &random(rng, depth - 1);
    }
    p
}

fn end(p: &str, mut i: usize) -> usize {
    let mut left = 1;
    while left > 0 {
        left = left - 1 + arity(p.as_bytes()[i]);
        i += 1;
    }
    i
}
fn splice(p: &str, i: usize, branch: &str) -> String {
    let tail = end(p, i);
    if i + branch.len() + p.len() - tail > 15 {
        return p.to_string();
    }
    format!("{}{}{}", &p[..i], branch, &p[tail..])
}
pub(crate) fn breed(a: &str, b: &str, rng: &mut Rng) -> String {
    let i = rng.below(a.len());
    let j = rng.below(b.len());
    let mut child = splice(a, i, &b[j..end(b, j)]);
    for _ in 0..rng.below(3) {
        let pos = rng.below(child.len());
        child = splice(&child, pos, &random(rng, 2));
    }
    child
}

fn keep(map: &mut BTreeMap<u32, String>, code: String) {
    let law = evaluate(&code);
    if map.get(&law).is_none_or(|old| code.len() < old.len()) {
        map.insert(law, code);
    }
}
fn combinations(map: &mut BTreeMap<u32, String>, names: &mut Vec<u8>, start: usize, size: usize) {
    if names.len() == size {
        for mask in 0..(1usize << size) {
            let s: String = names
                .iter()
                .enumerate()
                .map(|(i, &c)| {
                    if mask & (1 << (size - 1 - i)) == 0 {
                        c as char
                    } else {
                        c.to_ascii_uppercase() as char
                    }
                })
                .collect();
            for &op in &OPS[..3] {
                keep(map, (op as char).to_string().repeat(size - 1) + &s);
            }
        }
    } else {
        for (i, &leaf) in LEAVES[..5].iter().enumerate().skip(start) {
            names.push(leaf);
            combinations(map, names, i + 1, size);
            names.pop();
        }
    }
}

/// Enumeration and tie order are identical to the Python extended grammar.
pub(crate) fn nursery(with_counting: bool) -> &'static [(u32, String)] {
    static PLAIN: OnceLock<Vec<(u32, String)>> = OnceLock::new();
    static COUNTED: OnceLock<Vec<(u32, String)>> = OnceLock::new();
    (if with_counting { &COUNTED } else { &PLAIN }).get_or_init(|| {
        let mut map = BTreeMap::new();
        for &c in LEAVES {
            keep(&mut map, (c as char).to_string());
        }
        for size in [3, 5] {
            let mut suffixes: Vec<_> = map
                .values()
                .filter(|s| s.len() == size - 2)
                .cloned()
                .collect();
            suffixes.sort();
            for &op in &OPS[..3] {
                for &leaf in LEAVES {
                    for s in &suffixes {
                        keep(&mut map, format!("{}{}{}", op as char, leaf as char, s));
                    }
                }
            }
        }
        for &op in &OPS[3..] {
            for &a in &LEAVES[..10] {
                for &b in &LEAVES[..10] {
                    for &c in &LEAVES[..10] {
                        keep(
                            &mut map,
                            format!("{}{}{}{}", op as char, a as char, b as char, c as char),
                        );
                    }
                }
            }
        }
        for size in 3..=5 {
            combinations(&mut map, &mut Vec::new(), 0, size);
        }
        if with_counting {
            for &c in COUNTING {
                keep(&mut map, (c as char).to_string());
            }
        }
        let mut rows: Vec<_> = map.into_iter().collect();
        rows.sort_by(|a, b| (a.1.len(), &a.1).cmp(&(b.1.len(), &b.1)));
        rows
    })
}
pub(crate) fn propose(mask: u32, values: u32, with_counting: bool) -> [&'static str; 4] {
    // Stable top four without re-sorting the complete catalog at each tick.
    let mut best = [(33, ""); 4];
    for (r, code) in nursery(with_counting) {
        let errors = ((r ^ values) & mask).count_ones();
        if errors >= best[3].0 {
            continue;
        }
        let pos = best.partition_point(|p| p.0 <= errors);
        best.copy_within(pos..3, pos + 1);
        best[pos] = (errors, code);
        if best[3].0 == 0 {
            break;
        }
    }
    best.map(|p| p.1)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn grammar() {
        assert_eq!(nursery(false).len(), 1808);
        assert_eq!(nursery(true).len(), 1808 + 10 - 3); // at least 1, at least 5 and exactly 0 already had longer codes
        assert_eq!(evaluate("g"), !(evaluate("k") | evaluate("l"))); // at least 2 = not (exactly 0 or 1)
        assert_eq!(evaluate("m"), evaluate("g") & !evaluate("h")); // exactly 2
        assert_eq!(evaluate("j"), evaluate("&&&&abcde"));
        assert_eq!(evaluate("k") | evaluate("f"), u32::MAX);
        assert_eq!(
            evaluate("?abc"),
            (evaluate("a") & evaluate("b")) | (!evaluate("a") & evaluate("c"))
        );
        assert_eq!(evaluate("#aA0"), 0);
        assert_eq!(evaluate("^aA"), u32::MAX);
        assert_eq!(Rng(0).next(), 0xe220a8397b1dcdaf);
    }
}
