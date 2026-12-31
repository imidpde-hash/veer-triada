use reforge_host::parse;

#[test]
fn json_that_no_value_can_hold_is_an_error_with_its_reason() {
    for (source, why) in [
        (r#""\ud83d""#, "half a character"),
        (r#""\ude00""#, "half a character"),
        (r#""\ud83dA""#, "half a character"),
        (r#""\ud83d\u0041""#, "half a character"),
        (r#""\ud83d\ud83d\ude00""#, "half a character"),
        (r#"{"\ud83d":1}"#, "half a character"),
        ("[-170141183460469231731687303715884105729]", "a whole number above 128 bits"),
    ] {
        assert_eq!(parse(source).unwrap_err(), why, "{source}");
    }
    // Broken text stays broken, whatever came before it.
    for source in [r#"["\ud83d",]"#, r#"["\ud83d""#, r#""\ud83d" x"#, r#""\ud83d\u00""#, "999999999999999999999999999999999999999999-1"] {
        let why = parse(source).unwrap_err();
        assert!(why != "half a character" && why != "a whole number above 128 bits", "{source}: {why}");
    }
}
