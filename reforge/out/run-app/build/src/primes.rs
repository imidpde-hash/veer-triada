//! U20-U22 and U24-U26: primes, prime factors, order of two, covered primes.
use crate::args::{arity, int, int_list, R};
use crate::arith::{add, modulo, mul, pow2_mod, sub};
use reforge_host::{Answer, Refused, Value};
use std::sync::OnceLock;

/// Largest bound of U20 and the largest L of U24-U26.
const SIEVE_LIMIT: usize = 10_000;
const COVER_LIMIT: i128 = 3000;

/// Primes up to SIEVE_LIMIT, sieved once. This table does not depend on any input.
fn primes() -> &'static [i128] {
    static TABLE: OnceLock<Vec<i128>> = OnceLock::new();
    TABLE.get_or_init(|| {
        let mut composite = vec![false; SIEVE_LIMIT + 1];
        let mut out = Vec::new();
        for i in 2..=SIEVE_LIMIT {
            if !composite[i] {
                out.push(i as i128);
                (i * i..=SIEVE_LIMIT).step_by(i).for_each(|j| composite[j] = true);
            }
        }
        out
    })
}

/// Distinct prime factors by trial division; n up to 2^36 needs divisors up to 2^18.
fn factors(mut n: i128) -> R<Vec<i128>> {
    let mut out = Vec::new();
    if n < 2 {
        return Ok(out);
    }
    let mut d = 2i128;
    while mul(d, d)? <= n {
        if n % d == 0 {
            out.push(d);
            while n % d == 0 {
                n /= d;
            }
        }
        d = add(d, if d == 2 { 1 } else { 2 })?;
    }
    if n > 1 {
        out.push(n);
    }
    Ok(out)
}

/// Smallest t >= 1 with 2^t = 1 modulo p, given that 2^(p-1) = 1 modulo p: it divides p - 1.
fn order_dividing(p: i128) -> R<i128> {
    let mut t = sub(p, 1)?;
    for q in factors(t)? {
        while t % q == 0 && pow2_mod(t / q, p)? == 1 {
            t /= q;
        }
    }
    Ok(t)
}

/// U22: the order of two for p passing the Fermat test, otherwise p - 1.
fn order_of_two(p: i128) -> R<i128> {
    if p < 3 || p % 2 == 0 {
        return Err(Refused("p is less than 3 or even"));
    }
    if p > 1i128 << 40 {
        return Err(Refused("p outside the supported range"));
    }
    if pow2_mod(sub(p, 1)?, p)? == 1 { order_dividing(p) } else { sub(p, 1) }
}

/// For every odd prime up to COVER_LIMIT: (p, g) with g = t / 2 for even t and t for odd t.
fn halved_orders() -> &'static [(i128, i128)] {
    static TABLE: OnceLock<Vec<(i128, i128)>> = OnceLock::new();
    TABLE.get_or_init(|| {
        primes()
            .iter()
            .copied()
            .filter(|p| (3..=COVER_LIMIT).contains(p))
            .map(|p| {
                let t = order_dividing(p).unwrap_or(p - 1);
                (p, if t % 2 == 0 { t / 2 } else { t })
            })
            .collect()
    })
}

/// (covered, certain) primes for K and L.
fn covered(k: i128, l: i128) -> (Vec<i128>, Vec<i128>) {
    let mut cov = Vec::new();
    let mut certain = Vec::new();
    let mut gap = false;
    for &(p, g) in halved_orders().iter().take_while(|(p, _)| *p <= l) {
        if g <= k {
            cov.push(p);
            if !gap {
                certain.push(p);
            }
        } else {
            gap = true;
        }
    }
    (cov, certain)
}

pub fn call(unit: &str, args: &[Value]) -> Answer {
    match unit {
        "U20" => {
            arity(args, 1)?;
            let n = int(args, 0)?;
            if n > SIEVE_LIMIT as i128 {
                return Err(Refused("n outside the supported range"));
            }
            Ok(int_list(primes().iter().copied().take_while(|&p| p <= n).collect()))
        }
        "U21" => {
            arity(args, 1)?;
            let n = int(args, 0)?;
            if n > 1i128 << 40 {
                return Err(Refused("n outside the supported range"));
            }
            Ok(int_list(factors(n)?))
        }
        "U22" => {
            arity(args, 1)?;
            Ok(Value::Int(order_of_two(int(args, 0)?)?))
        }
        "U24" | "U25" | "U26" => {
            arity(args, 3)?;
            let (k, l, n) = (int(args, 0)?, int(args, 1)?, int(args, 2)?);
            if l > COVER_LIMIT {
                return Err(Refused("L outside the supported range"));
            }
            let (cov, certain) = covered(k, l);
            if n < 0 && !cov.is_empty() {
                return Err(Refused("N is negative while a prime is covered"));
            }
            let divides = |p: &&i128| modulo(n, **p) == Ok(0);
            Ok(match unit {
                "U24" => int_list(cov.iter().filter(divides).copied().collect()),
                "U25" => cov.iter().find(divides).map_or(Value::Null, |&p| Value::Int(p)),
                _ => certain.iter().find(divides).map_or(Value::Null, |&p| Value::Int(p)),
            })
        }
        _ => Err(Refused("unknown unit")),
    }
}
