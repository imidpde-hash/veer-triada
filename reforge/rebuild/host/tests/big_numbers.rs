use reforge_host::{parse, Value};

#[test]
fn whole_numbers_survive_up_to_128_bits_and_larger_ones_are_an_error() {
    for n in [1i128 << 126, -(1 << 126), i128::MAX, i128::MIN, (1 << 101) + 1] {
        assert_eq!(parse(&n.to_string()).unwrap(), Value::Int(n));
        assert_eq!(Value::Int(n).to_string(), n.to_string());
    }
    assert!(parse("170141183460469231731687303715884105728").is_err());
}
