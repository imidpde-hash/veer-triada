//! U34-U36: simple reference calculations.
use crate::args::{arity, int, int_list, ints, R};
use crate::arith::mul;
use reforge_host::{Answer, Refused, Value};

/// Largest limit of U36.
const TABLE_LIMIT: i128 = 3000;

/// U35: trial by the candidates in the given order; the square is compared first.
fn largest_proper_divisor(n: i128, divisors: &[i128]) -> R<i128> {
    for &d in divisors {
        if mul(d, d)? > n {
            return Ok(1);
        }
        if d == 0 {
            return Err(Refused("candidate 0 reached while n is 0 or more"));
        }
        if n % d == 0 {
            return n.checked_div(d).ok_or(Refused("division"));
        }
    }
    Ok(1)
}

/// U36: smallest prime factor of every index from 0 to limit (0 -> 0, 1 -> 1).
fn smallest_factors(limit: i128) -> R<Vec<i128>> {
    if limit < 0 {
        return Err(Refused("limit is negative"));
    }
    if limit > TABLE_LIMIT {
        return Err(Refused("limit outside the supported range"));
    }
    let size = limit as usize + 1;
    let mut spf: Vec<i128> = (0..size as i128).collect();
    let mut i = 2usize;
    while i * i < size {
        if spf[i] == i as i128 {
            for j in (i * i..size).step_by(i) {
                if spf[j] == j as i128 {
                    spf[j] = i as i128;
                }
            }
        }
        i += 1;
    }
    Ok(spf)
}

pub fn call(unit: &str, args: &[Value]) -> Answer {
    match unit {
        "U34" => {
            arity(args, 2)?;
            let (a, n) = (int(args, 0)?, int(args, 1)?);
            if n <= 0 {
                return Ok(Value::Int(0));
            }
            let zeros = if a == 0 { n } else { i128::from(a.unsigned_abs().trailing_zeros()) };
            Ok(Value::Int(zeros.min(n)))
        }
        "U35" => {
            arity(args, 2)?;
            Ok(Value::Int(largest_proper_divisor(int(args, 0)?, &ints(args, 1)?)?))
        }
        "U36" => {
            arity(args, 1)?;
            Ok(int_list(smallest_factors(int(args, 0)?)?))
        }
        _ => Err(Refused("unknown unit")),
    }
}
