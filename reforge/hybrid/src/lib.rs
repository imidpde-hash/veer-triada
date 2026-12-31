#![forbid(unsafe_code)]
pub mod experiment;
mod formula;
pub mod triada;
pub mod veer;
pub type Result<T> = std::result::Result<T, String>;
