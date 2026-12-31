//! A small JSON value: whole numbers stay whole (128 bits), other numbers are f64.
use crate::Refused;
use std::fmt;
use std::num::IntErrorKind::{NegOverflow, PosOverflow};

#[derive(Debug, Clone, PartialEq)]
pub enum Value {
    Null,
    Bool(bool),
    Int(i128),
    Float(f64),
    Text(String),
    List(Vec<Value>),
    Map(Vec<(String, Value)>),
}

impl Value {
    pub fn get(&self, key: &str) -> Option<&Value> {
        match self {
            Value::Map(pairs) => pairs.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }
}

fn text(f: &mut fmt::Formatter<'_>, s: &str) -> fmt::Result {
    write!(f, "\"")?;
    for c in s.chars() {
        match c {
            '"' | '\\' => write!(f, "\\{c}")?,
            c if c < ' ' => write!(f, "\\u{:04x}", c as u32)?,
            c => write!(f, "{c}")?,
        }
    }
    write!(f, "\"")
}

impl fmt::Display for Value {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Value::Null => write!(f, "null"),
            Value::Bool(b) => write!(f, "{b}"),
            Value::Int(n) => write!(f, "{n}"),
            Value::Float(x) => write!(f, "{x:?}"), // always keeps a dot or exponent: 1.0 is not 1
            Value::Text(s) => text(f, s),
            Value::List(items) => {
                write!(f, "[")?;
                for (i, item) in items.iter().enumerate() {
                    if i > 0 { write!(f, ",")?; }
                    write!(f, "{item}")?;
                }
                write!(f, "]")
            }
            Value::Map(pairs) => {
                write!(f, "{{")?;
                for (i, (key, item)) in pairs.iter().enumerate() {
                    if i > 0 { write!(f, ",")?; }
                    text(f, key)?;
                    write!(f, ":{item}")?;
                }
                write!(f, "}}")
            }
        }
    }
}

pub fn parse(source: &str) -> Result<Value, String> {
    let (value, unfit) = read(source)?;
    unfit.map_or(Ok(value), |Refused(why)| Err(why.into()))
}

/// Like `parse`, but tells text that is not JSON (an error) from JSON that a `Value` cannot hold: then the
/// second part says why, and the value has stand-ins in it. Never calculate with such a value.
pub(crate) fn read(source: &str) -> Result<(Value, Option<Refused>), String> {
    let mut p = Parser { s: source.as_bytes(), at: 0, unfit: None };
    let value = p.value(0)?;
    p.space();
    if p.at == p.s.len() { Ok((value, p.unfit)) } else { Err(format!("extra text at byte {}", p.at)) }
}

struct Parser<'a> { s: &'a [u8], at: usize, unfit: Option<Refused> }

impl Parser<'_> {
    fn space(&mut self) {
        while self.s.get(self.at).is_some_and(|b| b" \t\r\n".contains(b)) { self.at += 1; }
    }
    fn take(&mut self, word: &str) -> bool {
        let found = self.s[self.at..].starts_with(word.as_bytes());
        if found { self.at += word.len(); }
        found
    }
    fn bad<T>(&self) -> Result<T, String> { Err(format!("not JSON at byte {}", self.at)) }

    fn value(&mut self, depth: usize) -> Result<Value, String> {
        if depth > 64 { return Err("nested too deeply".into()); }
        self.space();
        match self.s.get(self.at) {
            Some(b'n') if self.take("null") => Ok(Value::Null),
            Some(b't') if self.take("true") => Ok(Value::Bool(true)),
            Some(b'f') if self.take("false") => Ok(Value::Bool(false)),
            Some(b'"') => Ok(Value::Text(self.string()?)),
            Some(b'[') => {
                self.at += 1;
                let mut items = Vec::new();
                self.space();
                if self.take("]") { return Ok(Value::List(items)); }
                loop {
                    items.push(self.value(depth + 1)?);
                    self.space();
                    if self.take("]") { return Ok(Value::List(items)); }
                    if !self.take(",") { return self.bad(); }
                }
            }
            Some(b'{') => {
                self.at += 1;
                let mut pairs = Vec::new();
                self.space();
                if self.take("}") { return Ok(Value::Map(pairs)); }
                loop {
                    self.space();
                    let key = self.string()?;
                    self.space();
                    if !self.take(":") { return self.bad(); }
                    pairs.push((key, self.value(depth + 1)?));
                    self.space();
                    if self.take("}") { return Ok(Value::Map(pairs)); }
                    if !self.take(",") { return self.bad(); }
                }
            }
            Some(b'-' | b'0'..=b'9') => {
                let start = self.at;
                while self.s.get(self.at).is_some_and(|b| b"+-.eE0123456789".contains(b)) { self.at += 1; }
                let word = std::str::from_utf8(&self.s[start..self.at]).map_err(|e| e.to_string())?;
                if word.contains(['.', 'e', 'E']) {
                    word.parse().map(Value::Float).map_err(|e| e.to_string())
                } else {
                    let whole = word.strip_prefix('-').unwrap_or(word).bytes().all(|b| b.is_ascii_digit());
                    match word.parse() {
                        Ok(n) => Ok(Value::Int(n)),
                        Err(e) if whole && matches!(e.kind(), PosOverflow | NegOverflow) => {
                            self.unfit = Some(Refused("a whole number above 128 bits"));
                            Ok(Value::Null)
                        }
                        Err(e) => Err(format!("{e}: {word}")),
                    }
                }
            }
            _ => self.bad(),
        }
    }

    fn unit(&mut self) -> Result<u32, String> {
        let digits = self.s.get(self.at..self.at + 4).and_then(|d| std::str::from_utf8(d).ok()).ok_or("short \\u")?;
        self.at += 4;
        u32::from_str_radix(digits, 16).map_err(|e| e.to_string())
    }

    fn string(&mut self) -> Result<String, String> {
        if !self.take("\"") { return self.bad(); }
        let mut out = Vec::new();
        loop {
            let Some(&b) = self.s.get(self.at) else { return self.bad() };
            self.at += 1;
            match b {
                b'"' => return String::from_utf8(out).map_err(|e| e.to_string()),
                b'\\' => {
                    let Some(&e) = self.s.get(self.at) else { return self.bad() };
                    self.at += 1;
                    let c = match e {
                        b'n' => '\n', b't' => '\t', b'r' => '\r', b'b' => '\u{8}', b'f' => '\u{c}',
                        b'"' | b'\\' | b'/' => e as char,
                        b'u' => {
                            let mut code = self.unit()?;
                            if (0xd800..0xdc00).contains(&code) && self.take("\\u") {
                                let low = self.unit()?;
                                if (0xdc00..0xe000).contains(&low) {
                                    code = 0x10000 + ((code - 0xd800) << 10) + (low - 0xdc00);
                                }
                            }
                            char::from_u32(code).unwrap_or_else(|| {
                                self.unfit = Some(Refused("half a character"));
                                char::REPLACEMENT_CHARACTER
                            })
                        }
                        _ => return self.bad(),
                    };
                    out.extend_from_slice(c.encode_utf8(&mut [0; 4]).as_bytes());
                }
                b => out.push(b),
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trip_and_refusals() {
        for s in ["null", "[1,-2,true,\"a\\\"b\\\\\",{\"k\":[]}]", "1.0", "1e-12", "170141183460469231731687303715884105727"] {
            assert_eq!(parse(s).unwrap().to_string(), s);
        }
        assert_eq!(parse("\"\\ud83d\\ude00\\u0416\"").unwrap(), Value::Text("😀Ж".into()));
        for s in ["", "[1,]", "{\"a\"}", "1 2", "\"\\ud83d\"", "nul", "-"] { assert!(parse(s).is_err(), "{s}"); }
    }
}
