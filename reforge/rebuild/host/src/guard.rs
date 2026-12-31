//! Wide Triada guard for 64-bit sums, differences and products.
//!
//! Channels 2^16-1, 2^16, 2^16+1 and the redundant 2^17-1 are pairwise coprime and their product is
//! above 2^64. Two different 64-bit results therefore differ in at least one channel, so a wrong
//! result can never pass, whatever the error looks like. Not covered: operands that were already
//! wrong before the call.
use crate::Refused;

pub const MODULI: [u64; 4] = [65_535, 65_536, 65_537, 131_071];

type Channel = fn(u64, u64, u64) -> u64;

/// True when `result` agrees with the operation in every channel.
fn agrees(a: u64, b: u64, result: u64, channel: Channel) -> bool {
    MODULI.iter().all(|&m| channel(a % m, b % m, m) == result % m)
}

fn checked(a: u64, b: u64, result: Option<u64>, channel: Channel) -> Result<u64, Refused> {
    let result = result.ok_or(Refused("outside 64 bits"))?;
    if agrees(a, b, result, channel) { Ok(result) } else { Err(Refused("Triada channels disagree")) }
}

pub fn add(a: u64, b: u64) -> Result<u64, Refused> {
    checked(a, b, a.checked_add(b), |x, y, m| (x + y) % m)
}

/// Refuses a result below zero.
pub fn sub(a: u64, b: u64) -> Result<u64, Refused> {
    checked(a, b, a.checked_sub(b), |x, y, m| (x + m - y) % m)
}

pub fn mul(a: u64, b: u64) -> Result<u64, Refused> {
    checked(a, b, a.checked_mul(b), |x, y, m| (x * y) % m)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn gcd(a: u64, b: u64) -> u64 { if b == 0 { a } else { gcd(b, a % b) } }

    #[test]
    fn channels_tell_all_64_bit_numbers_apart() {
        for (i, &a) in MODULI.iter().enumerate() {
            for &b in &MODULI[i + 1..] { assert_eq!(gcd(a, b), 1); }
        }
        assert!(MODULI.iter().map(|&m| u128::from(m)).product::<u128>() > u128::from(u64::MAX));
    }

    #[test]
    fn right_results_pass_and_wrong_ones_never_do() {
        let mut x = 88_172_645_463_325_252_u64;
        let mut next = || { x ^= x << 13; x ^= x >> 7; x ^= x << 17; x };
        for _ in 0..200_000 {
            let (a, b) = (next() >> (next() % 64), next() >> (next() % 64));
            let cases: [(Result<u64, Refused>, Option<u64>, Channel); 3] = [
                (add(a, b), a.checked_add(b), |x, y, m| (x + y) % m),
                (sub(a, b), a.checked_sub(b), |x, y, m| (x + m - y) % m),
                (mul(a, b), a.checked_mul(b), |x, y, m| (x * y) % m),
            ];
            for (guarded, plain, channel) in cases {
                assert_eq!(guarded.ok(), plain);
                let Some(right) = plain else { continue };
                for wrong in [right ^ (1 << (next() % 64)), right.wrapping_add(1), right.wrapping_sub(1), next()] {
                    assert!(wrong == right || !agrees(a, b, wrong, channel), "{a} {b} {wrong}");
                }
                // errors that hide from three of the four channels
                for skip in 0..4 {
                    let step: u128 = MODULI.iter().enumerate().filter(|(i, _)| *i != skip).map(|(_, &m)| u128::from(m)).product();
                    if let Ok(wrong) = u64::try_from(u128::from(right) + step) {
                        assert!(!agrees(a, b, wrong, channel));
                    }
                }
            }
        }
    }
}
