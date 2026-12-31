//! U13-U19: numbers held as remainders in three or four channels.
use crate::args::{arity, boolean, int, int_list, ints, R};
use crate::arith::{add, inverse, modulo, mul, mulmod, pow2, sub};
use reforge_host::{Answer, Refused, Value};

/// m1 = 2^n - 1, m2 = 2^n, m3 = 2^n + 1, m4 = 2^k - 1 (k = n + 1 for even n, n + 2 for odd n).
struct Channels {
    m: [i128; 4],
}

impl Channels {
    fn new(n: i128) -> R<Channels> {
        if n < 2 {
            return Err(Refused("n is less than 2"));
        }
        let p = pow2(n)?;
        let k = if n % 2 == 0 { n + 1 } else { n + 2 };
        Ok(Channels { m: [sub(p, 1)?, p, add(p, 1)?, sub(pow2(k)?, 1)?] })
    }

    /// M = m1 * m2 * m3; refused (never wrapped) where it would not fit in 128 bits.
    fn big_m(&self) -> R<i128> {
        mul(mul(self.m[0], self.m[1])?, self.m[2])
    }

    fn used(&self, extra: bool) -> &[i128] {
        if extra { &self.m } else { &self.m[..3] }
    }

    /// The one V from 0 to M - 1 with V = ri modulo mi for the first three entries (Garner).
    /// Every intermediate stays below M, so nothing beyond M is ever formed.
    fn rebuild(&self, x: &[i128]) -> R<i128> {
        let [m1, m2, m3, _] = self.m;
        let entry = |i: usize, m: i128| modulo(x.get(i).copied().unwrap_or(0), m);
        let (r1, r2, r3) = (entry(0, m1)?, entry(1, m2)?, entry(2, m3)?);
        let t = mulmod(modulo(sub(r2, r1)?, m2)?, inverse(m1, m2)?, m2)?;
        let v12 = add(r1, mul(m1, t)?)?;
        let m12 = mul(m1, m2)?;
        let u = mulmod(modulo(sub(r3, v12)?, m3)?, inverse(m12, m3)?, m3)?;
        add(v12, mul(m12, u)?)
    }
}

/// Entry-wise operation; as many entries as the shortest of x, y and the channel list.
fn pairwise(c: &Channels, extra: bool, x: &[i128], y: &[i128], op: fn(i128, i128, i128) -> R<i128>) -> R<Value> {
    let out = c.used(extra).iter().zip(x).zip(y).map(|((&m, &a), &b)| op(modulo(a, m)?, modulo(b, m)?, m)).collect::<R<Vec<_>>>()?;
    Ok(int_list(out))
}

pub fn call(unit: &str, args: &[Value]) -> Answer {
    arity(args, match unit { "U19" => 2, "U15" | "U16" | "U17" => 4, _ => 3 })?;
    let c = Channels::new(int(args, 0)?)?;
    let extra = boolean(args, 1)?;
    match unit {
        "U13" => {
            let x = int(args, 2)?;
            if x < 0 || x >= c.big_m()? {
                return Err(Refused("x outside 0 to M - 1"));
            }
            Ok(int_list(c.used(extra).iter().map(|&m| modulo(x, m)).collect::<R<Vec<_>>>()?))
        }
        "U14" => Ok(Value::Int(c.rebuild(&ints(args, 2)?)?)),
        "U15" => pairwise(&c, extra, &ints(args, 2)?, &ints(args, 3)?, |a, b, m| modulo(add(a, b)?, m)),
        "U16" => pairwise(&c, extra, &ints(args, 2)?, &ints(args, 3)?, |a, b, m| modulo(sub(a, b)?, m)),
        "U17" => pairwise(&c, extra, &ints(args, 2)?, &ints(args, 3)?, mulmod),
        "U18" => {
            if !extra {
                return Err(Refused("extra is false"));
            }
            let x = ints(args, 2)?;
            let m4 = c.m[3];
            let p = modulo(c.rebuild(&x)?, m4)?;
            let q = modulo(x.get(3).copied().unwrap_or(0), m4)?;
            Ok(Value::Bool(p == q))
        }
        "U19" => Ok(Value::Int(c.m[3])),
        _ => Err(Refused("unknown unit")),
    }
}
