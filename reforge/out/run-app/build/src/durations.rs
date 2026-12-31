//! U27-U30: durations in 64-bit real numbers, rounded after every single operation.
use crate::args::{arity, int, real, text, R};
use crate::arith::add;
use reforge_host::{Answer, Refused, Value};

/// A whole number converted to the nearest 64-bit real, ties to even (Rust's `as` rule).
fn real_of(x: i128) -> f64 {
    x as f64
}

/// Sum in the given order with error compensation (Neumaier form, as the spec states it).
fn compensated(terms: &[f64]) -> f64 {
    let (mut r, mut c) = (0.0f64, 0.0f64);
    for &x in terms {
        let y = r + x;
        c += if r.abs() >= x.abs() { (r - y) + x } else { (x - y) + r };
        r = y;
    }
    let total = if c != 0.0 && c.is_finite() { r + c } else { r };
    // a total of zero is always +0.0
    if total == 0.0 { 0.0 } else { total }
}

fn budget(s: f64, w: i128, e: i128) -> R<Value> {
    if e == 0 {
        return Err(Refused("e is 0"));
    }
    let t = real_of(w) * s;
    let sync = (t / real_of(e)) / 2.0;
    let execute = real_of(add(w, 1)?) * s; // w + 1 exact as a whole number first
    let total = compensated(&[sync, execute, s, t]);
    let field = |k: &str, v: f64| (k.to_string(), Value::Float(v));
    Ok(Value::Map(vec![field("sync", sync), field("execute", execute), field("vote", s), field("verify", t), field("total", total)]))
}

pub fn call(unit: &str, args: &[Value]) -> Answer {
    if unit == "U30" {
        arity(args, 3)?;
        return budget(real(args, 0)?, int(args, 1)?, int(args, 2)?);
    }
    arity(args, if unit == "U29" { 5 } else { 4 })?;
    text(args, 0)?; // the label has no influence, but must be a text
    let s = real(args, 1)?;
    let beat = s * real_of(int(args, 2)?);
    let q = int(args, 3)?;
    let v = match unit {
        "U27" => beat,
        "U28" => beat * real_of(q),
        "U29" => real_of(int(args, 4)?) * (beat * real_of(q)),
        _ => return Err(Refused("unknown unit")),
    };
    Ok(Value::Float(v))
}
