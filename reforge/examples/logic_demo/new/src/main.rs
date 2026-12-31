#![forbid(unsafe_code)]
use reforge_host::{guard, serve, Answer, Refused, Value};

const BAD: Refused = Refused("outside the allowed range");

fn number(v: &Value) -> Result<u64, Refused> {
    match v { Value::Int(n) => u64::try_from(*n).map_err(|_| BAD), _ => Err(BAD) }
}

fn dispatch(unit: &str, args: &[Value]) -> Answer {
    match (unit, args) {
        ("U01", [price, count, discount]) => {
            let (price, count, discount) = (number(price)?, number(count)?, number(discount)?);
            if discount > 100 { return Err(BAD); }
            let full = guard::mul(price, count)?;
            let off = guard::mul(full, discount)? / 100;
            Ok(Value::Int(guard::sub(full, off)?.into()))
        }
        ("U02", [Value::Bool(member), Value::Int(amount), Value::Bool(abroad)]) =>
            Ok(Value::Bool(!abroad && (*member || *amount >= 10_000))),
        _ => Err(Refused("unknown call")),
    }
}

fn main() -> std::io::Result<()> { serve(dispatch) }
