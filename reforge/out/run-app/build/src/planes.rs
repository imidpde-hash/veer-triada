//! U31-U33: bit planes. Pure bit operations; negative numbers are endless two's complement,
//! which i128 shifts and masks model exactly for inputs of up to 127 bits plus sign.
use crate::args::{arity, int, int_list, ints, R};
use crate::arith::pow2;
use reforge_host::{Answer, Refused, Value};

/// Largest count of entries or values we can place as bits of one whole number (bit 126).
const MAX_BITS: usize = 127;

/// U31: bit v of the answer is m_v AND bit (s0_v + 2 s1_v + 4 s2_v + 8 s3_v) of t.
fn lookup(m: i128, t: i128, s: [i128; 4]) -> i128 {
    let mut hit = 0i128;
    for j in 0..16 {
        if (t >> j) & 1 == 1 {
            // positions whose four plane bits spell j
            let spell = (0..4).fold(-1i128, |acc, b| acc & if (j >> b) & 1 == 1 { s[b] } else { !s[b] });
            hit |= spell;
        }
    }
    m & hit
}

/// Entry j collects bit j of every item, item i at place i. Refused when a set bit would need
/// place 127 or above.
fn transpose(items: &[i128], entries: usize) -> R<Vec<i128>> {
    (0..entries)
        .map(|j| {
            items.iter().enumerate().try_fold(0i128, |acc, (i, &v)| {
                let bit = if j < MAX_BITS { (v >> j) & 1 } else { 0 };
                match (bit, i < MAX_BITS) {
                    (0, _) => Ok(acc),
                    (_, true) => Ok(acc | (1i128 << i)),
                    _ => Err(Refused("answer beyond 127 bits")),
                }
            })
        })
        .collect()
}

pub fn call(unit: &str, args: &[Value]) -> Answer {
    match unit {
        "U31" => {
            arity(args, 6)?;
            let s = [int(args, 2)?, int(args, 3)?, int(args, 4)?, int(args, 5)?];
            Ok(Value::Int(lookup(int(args, 0)?, int(args, 1)?, s)))
        }
        "U32" => {
            arity(args, 2)?;
            let (values, width) = (ints(args, 0)?, int(args, 1)?);
            if values.is_empty() {
                return if width >= 1 { Err(Refused("no values and width 1 or more")) } else { Ok(int_list(Vec::new())) };
            }
            if !(0..=126).contains(&width) {
                return Err(Refused("width outside 0 to 126 with values"));
            }
            let limit = pow2(width)?;
            if values.iter().any(|&v| v < 0 || v >= limit) {
                return Err(Refused("a value is negative or 2^width or more"));
            }
            Ok(int_list(transpose(&values, width as usize)?))
        }
        "U33" => {
            arity(args, 2)?;
            let (planes, count) = (ints(args, 0)?, int(args, 1)?);
            if planes.iter().any(|&p| p < 0) {
                return Err(Refused("a plane is negative"));
            }
            if !planes.is_empty() && count < 0 {
                return Err(Refused("planes given and count negative"));
            }
            if count > MAX_BITS as i128 {
                return Err(Refused("count outside the supported range"));
            }
            Ok(int_list(transpose(&planes, count.max(0) as usize)?))
        }
        _ => Err(Refused("unknown unit")),
    }
}
