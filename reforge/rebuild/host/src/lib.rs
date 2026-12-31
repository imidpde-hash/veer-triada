//! Base for rebuilt programs. It knows nothing about any original.
//!
//! `serve` reads one JSON line per call, `{"unit":"U01","args":[...]}`, and answers
//! `{"value":...}` or `{"error":true}`. A call with a value that `Value` cannot hold (half a character, a
//! whole number above 128 bits) is refused without calculating; a line that is not a call ends the program.
//! `guard` holds the Triada-checked arithmetic.
#![forbid(unsafe_code)]
pub mod guard;
mod value;
pub use value::{parse, Value};

use std::io::{self, BufRead, Write};

/// The rebuilt program refuses the input. The reason stays inside; callers only see a refusal.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Refused(pub &'static str);
pub type Answer = Result<Value, Refused>;

pub fn serve(dispatch: impl Fn(&str, &[Value]) -> Answer) -> io::Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let (call, unfit) = value::read(&line?).map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e))?;
        let (Some(Value::Text(unit)), Some(Value::List(args))) = (call.get("unit"), call.get("args")) else {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "a call needs unit and args"));
        };
        match unfit.map_or_else(|| dispatch(unit, args), Err) {
            Ok(value) => writeln!(out, "{{\"value\":{value}}}")?,
            Err(_) => writeln!(out, "{{\"error\":true}}")?,
        }
    }
    out.flush()
}
