//! Whole-number arithmetic with one route rule.
//!
//! `add`, `sub` and `mul` first find the exact result in 128 bits (refusing only on a real
//! 128-bit overflow, which the supported ranges never reach). When both operands and that
//! result fit in 64 unsigned bits, the result is produced by the Triada guard instead, so the
//! guard checks every such operation; otherwise the exact wide result is used. Because the
//! guard only sees cases whose correct result exists in 64 bits, it never refuses correct
//! arithmetic.
use crate::args::R;
use reforge_host::{guard, Refused};

fn small(x: i128) -> Option<u64> {
    u64::try_from(x).ok()
}

type Op = fn(u64, u64) -> Result<u64, Refused>;

fn route(a: i128, b: i128, exact: Option<i128>, guarded: Op) -> R<i128> {
    let r = exact.ok_or(Refused("beyond 128 bits"))?;
    match (small(a), small(b), small(r)) {
        (Some(x), Some(y), Some(_)) => guarded(x, y).map(i128::from),
        _ => Ok(r),
    }
}

pub fn add(a: i128, b: i128) -> R<i128> {
    route(a, b, a.checked_add(b), guard::add)
}

pub fn sub(a: i128, b: i128) -> R<i128> {
    route(a, b, a.checked_sub(b), guard::sub)
}

pub fn mul(a: i128, b: i128) -> R<i128> {
    route(a, b, a.checked_mul(b), guard::mul)
}

/// x modulo m, from 0 to m - 1, also for negative x. m must be above 0.
pub fn modulo(x: i128, m: i128) -> R<i128> {
    if m <= 0 {
        return Err(Refused("modulus must be above 0"));
    }
    x.checked_rem_euclid(m).ok_or(Refused("modulo"))
}

/// 2^k for k from 0 to 126.
pub fn pow2(k: i128) -> R<i128> {
    if (0..=126).contains(&k) { Ok(1i128 << k) } else { Err(Refused("power of two out of range")) }
}

/// (a * b) mod m for 0 <= a, b < m; m below 2^63 keeps the product inside 128 bits.
pub fn mulmod(a: i128, b: i128, m: i128) -> R<i128> {
    modulo(mul(a, b)?, m)
}

/// 2^e mod m by square-and-multiply, e >= 0, m from 1 to below 2^63.
pub fn pow2_mod(mut e: i128, m: i128) -> R<i128> {
    let mut result = modulo(1, m)?;
    let mut base = modulo(2, m)?;
    while e > 0 {
        if e & 1 == 1 {
            result = mulmod(result, base, m)?;
        }
        base = mulmod(base, base, m)?;
        e >>= 1;
    }
    Ok(result)
}

/// Inverse of a modulo m (a and m without common factor), by the extended Euclid method.
pub fn inverse(a: i128, m: i128) -> R<i128> {
    let (mut r0, mut r1) = (modulo(a, m)?, m);
    let (mut s0, mut s1) = (1i128, 0i128);
    while r1 != 0 {
        let q = r0 / r1;
        (r0, r1) = (r1, sub(r0, mul(q, r1)?)?);
        (s0, s1) = (s1, sub(s0, mul(q, s1)?)?);
    }
    if r0 != 1 {
        return Err(Refused("no inverse"));
    }
    modulo(s0, m)
}
