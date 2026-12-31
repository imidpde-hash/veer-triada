//! U11, U12, U23: remainders by numbers next to a power of two.
use crate::args::{arity, int, list, text, R};
use crate::arith::{add, modulo, pow2, sub};
use reforge_host::{Answer, Refused, Value};

/// x modulo (2^k - 1) when `plus` is false, x modulo (2^k + 1) when it is true.
fn remainder(x: i128, k: i128, plus: bool) -> R<i128> {
    if k < 1 || x < 0 {
        return Err(Refused("k is less than 1, or x is negative"));
    }
    let p = pow2(k)?;
    let m = if plus { add(p, 1)? } else { sub(p, 1)? };
    modulo(x, m)
}

pub fn call(unit: &str, args: &[Value]) -> Answer {
    arity(args, 2)?;
    let x = int(args, 0)?;
    let v = match unit {
        "U11" => remainder(x, int(args, 1)?, false)?,
        "U12" => remainder(x, int(args, 1)?, true)?,
        "U23" => {
            let key = list(args, 1)?;
            arity(key, 2)?;
            remainder(x, int(key, 1)?, text(key, 0)? == "neg")?
        }
        _ => return Err(Refused("unknown unit")),
    };
    Ok(Value::Int(v))
}
