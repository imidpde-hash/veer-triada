//! Rebuilt program: 36 independent calculations behind one line protocol.
#![forbid(unsafe_code)]

mod args;
mod arith;
mod channels;
mod durations;
mod planes;
mod primes;
mod reference;
mod remainders;
mod words;
#[cfg(test)]
mod tests;

use reforge_host::{serve, Answer, Refused, Value};

/// Routes one call to its unit. Unknown units are refused.
pub fn dispatch(unit: &str, args: &[Value]) -> Answer {
    match unit {
        "U01" | "U02" | "U03" | "U04" | "U05" | "U06" | "U07" | "U08" | "U09" | "U10" => words::call(unit, args),
        "U11" | "U12" | "U23" => remainders::call(unit, args),
        "U13" | "U14" | "U15" | "U16" | "U17" | "U18" | "U19" => channels::call(unit, args),
        "U20" | "U21" | "U22" | "U24" | "U25" | "U26" => primes::call(unit, args),
        "U27" | "U28" | "U29" | "U30" => durations::call(unit, args),
        "U31" | "U32" | "U33" => planes::call(unit, args),
        "U34" | "U35" | "U36" => reference::call(unit, args),
        _ => Err(Refused("unknown unit")),
    }
}

fn main() -> std::io::Result<()> {
    serve(dispatch)
}
