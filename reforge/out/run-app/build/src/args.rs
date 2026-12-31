//! Reading typed arguments. A wrong count or type is refused, never a panic.
use reforge_host::{Refused, Value};

pub type R<T> = Result<T, Refused>;

pub fn arity(args: &[Value], n: usize) -> R<()> {
    if args.len() == n { Ok(()) } else { Err(Refused("wrong number of inputs")) }
}

pub fn int(args: &[Value], i: usize) -> R<i128> {
    match args.get(i) {
        Some(Value::Int(v)) => Ok(*v),
        _ => Err(Refused("whole number expected")),
    }
}

pub fn boolean(args: &[Value], i: usize) -> R<bool> {
    match args.get(i) {
        Some(Value::Bool(v)) => Ok(*v),
        _ => Err(Refused("true or false expected")),
    }
}

pub fn real(args: &[Value], i: usize) -> R<f64> {
    match args.get(i) {
        Some(Value::Float(v)) if v.is_finite() => Ok(*v),
        _ => Err(Refused("finite real number expected")),
    }
}

pub fn text(args: &[Value], i: usize) -> R<&str> {
    match args.get(i) {
        Some(Value::Text(v)) => Ok(v),
        _ => Err(Refused("text expected")),
    }
}

pub fn list(args: &[Value], i: usize) -> R<&[Value]> {
    match args.get(i) {
        Some(Value::List(v)) => Ok(v),
        _ => Err(Refused("list expected")),
    }
}

pub fn ints(args: &[Value], i: usize) -> R<Vec<i128>> {
    let items = list(args, i)?;
    (0..items.len()).map(|j| int(items, j)).collect()
}

pub fn int_list(values: Vec<i128>) -> Value {
    Value::List(values.into_iter().map(Value::Int).collect())
}
