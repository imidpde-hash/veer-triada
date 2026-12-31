//! U01-U10: n-bit words where the carry out of the top place comes back in at the lowest place.
use crate::args::{arity, boolean, int, R};
use crate::arith::{add, modulo, pow2, sub};
use reforge_host::{Answer, Refused, Value};

/// A word width with its constants. Widths above 126 lie outside every supported range.
struct Word {
    n: i128,
    size: i128, // 2^n
    full: i128, // 2^n - 1
    one_zero: bool,
}

impl Word {
    fn new(n: i128, one_zero: bool) -> R<Word> {
        if n < 2 {
            return Err(Refused("n is less than 2"));
        }
        let size = pow2(n)?;
        Ok(Word { n, size, full: sub(size, 1)?, one_zero })
    }
    fn reduce(&self, a: i128) -> R<i128> {
        modulo(a, self.size)
    }
    /// The U01 rule: with one_zero true the all-ones word becomes 0.
    fn fix(&self, v: i128) -> i128 {
        if self.one_zero && v == self.full { 0 } else { v }
    }
    fn sum(&self, a: i128, b: i128) -> R<i128> {
        let mut s = add(self.reduce(a)?, self.reduce(b)?)?;
        if s > self.full {
            s = sub(s, self.full)?; // S - 2^n + 1
        }
        Ok(self.fix(s))
    }
    fn opposite(&self, a: i128) -> R<i128> {
        Ok(self.fix(sub(self.full, self.reduce(a)?)?))
    }
}

pub fn call(unit: &str, args: &[Value]) -> Answer {
    arity(args, if matches!(unit, "U02" | "U04" | "U05") { 4 } else { 3 })?;
    let w = Word::new(int(args, 0)?, boolean(args, 1)?)?;
    let a = int(args, 2)?;
    let v = match unit {
        "U01" => w.fix(w.reduce(a)?),
        "U02" => w.sum(a, int(args, 3)?)?,
        "U03" => w.opposite(a)?,
        "U04" => {
            let ob = w.opposite(int(args, 3)?)?;
            w.sum(a, ob)?
        }
        "U05" => {
            let t = modulo(int(args, 3)?, w.n)?;
            let x = w.reduce(a)?;
            // bits that leave the top come back at the bottom; t < n <= 126
            let rotated = ((x << t) & w.full) | (x >> (w.n - t));
            w.fix(rotated)
        }
        "U06" => {
            let x = w.reduce(a)?;
            if x == 0 { w.n } else { i128::from(x.trailing_zeros()) }
        }
        "U07" => return Ok(Value::Bool((a >> (w.n - 1)) & 1 == 1)),
        "U08" => {
            let h = sub(pow2(w.n - 1)?, 1)?;
            if a > h || a < -h {
                return Err(Refused("v outside -(2^(n-1)-1) to 2^(n-1)-1"));
            }
            if a >= 0 { a } else { sub(w.full, a.abs())? }
        }
        "U09" => {
            let x = w.reduce(a)?;
            if x < pow2(w.n - 1)? { x } else { -sub(w.full, x)? }
        }
        "U10" => modulo(w.reduce(a)?, w.full)?,
        _ => return Err(Refused("unknown unit")),
    };
    Ok(Value::Int(v))
}
