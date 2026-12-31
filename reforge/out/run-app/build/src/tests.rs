//! Tests written before the code: every spec example, the addition, boundaries from the rules,
//! and cross-checks against slow, plain definitions.
use crate::{arith, dispatch};
use reforge_host::{parse, Value};

const SPEC: &str = include_str!("spec.json");
const ADDITION_1: &str = include_str!("addition-1.json");

/// Calls a unit with arguments written as JSON and gives the answer line, bit for bit.
fn call(unit: &str, args: &str) -> String {
    let Value::List(args) = parse(args).expect("test args are JSON") else { panic!("args must be a list") };
    match dispatch(unit, &args) {
        Ok(v) => format!("{{\"value\":{v}}}"),
        Err(_) => "{\"error\":true}".to_string(),
    }
}

fn value(unit: &str, args: &str) -> Value {
    let Value::List(args) = parse(args).expect("test args are JSON") else { panic!("args must be a list") };
    dispatch(unit, &args).unwrap_or_else(|e| panic!("{unit} {args:?} refused: {e:?}"))
}

fn int(unit: &str, args: &str) -> i128 {
    match value(unit, args) {
        Value::Int(v) => v,
        other => panic!("{unit} {args}: not a whole number: {other}"),
    }
}

fn ints(unit: &str, args: &str) -> Vec<i128> {
    match value(unit, args) {
        Value::List(items) => items.into_iter().map(|v| match v { Value::Int(n) => n, o => panic!("{o}") }).collect(),
        other => panic!("{unit} {args}: not a list: {other}"),
    }
}

fn refused(unit: &str, args: &str) -> bool {
    call(unit, args) == "{\"error\":true}"
}

fn run_examples(source: &str, examples: &Value) -> usize {
    let Value::List(examples) = examples else { panic!("{source}: examples must be a list") };
    let mut failures = Vec::new();
    for e in examples {
        let input = e.get("input").expect("input");
        let Some(Value::Text(unit)) = input.get("unit") else { panic!("unit") };
        let Some(Value::List(args)) = input.get("args") else { panic!("args") };
        let got = match dispatch(unit, args) {
            Ok(v) => Value::Map(vec![("value".into(), v)]),
            Err(_) => Value::Map(vec![("error".into(), Value::Bool(true))]),
        };
        let want = e.get("output").expect("output");
        // Compare the written form: 1, 1.0 and true differ, and so do 0.0 and -0.0.
        if got.to_string() != want.to_string() {
            failures.push(format!("{unit} {}: want {want} got {got}", Value::List(args.clone())));
        }
    }
    assert!(failures.is_empty(), "{source}: {} of {} examples differ:\n{}", failures.len(), examples.len(), failures.join("\n"));
    examples.len()
}

#[test]
fn every_spec_example() {
    let spec = parse(SPEC).expect("spec.json parses");
    assert_eq!(run_examples("spec.json", spec.get("examples").expect("examples")), 294);
}

#[test]
fn every_addition_1_example() {
    let add = parse(ADDITION_1).expect("addition-1.json parses");
    assert_eq!(run_examples("addition-1.json", add.get("examples").expect("examples")), 3);
}

// ---------- guard route ----------

#[test]
fn guarded_route_never_refuses_correct_arithmetic() {
    let max = i128::from(u64::MAX);
    let cases = [
        (0, 0), (1, 2), (max, 0), (0, max), (max, 1), (max, max), (-1, 1), (-5, -7), (1 << 100, 1 << 100),
        (1 << 63, 1 << 63), (1 << 32, 1 << 32), (max, -max), (-(1 << 120), 1 << 120),
    ];
    for (a, b) in cases {
        assert_eq!(arith::add(a, b), Ok(a + b), "add {a} {b}");
        assert_eq!(arith::sub(a, b), Ok(a - b), "sub {a} {b}");
        if let Some(p) = a.checked_mul(b) { assert_eq!(arith::mul(a, b), Ok(p), "mul {a} {b}"); }
    }
    assert!(arith::add(i128::MAX, 1).is_err());
    assert!(arith::mul(1 << 64, 1 << 64).is_err());
    assert!(arith::sub(i128::MIN, 1).is_err());
}

// ---------- words U01-U10 ----------

#[test]
fn words_at_the_ends_of_the_ranges() {
    let big = "2535301200456458802993406410752"; // 2^101
    let low = "-18446744073709551616"; // -2^64
    let all100 = (1i128 << 100) - 1;
    assert_eq!(int("U01", &format!("[100,false,{big}]")), 0);
    assert_eq!(int("U01", &format!("[100,false,{low}]")), (1i128 << 100) - (1i128 << 64));
    assert_eq!(int("U01", &format!("[100,true,{}]", all100)), 0);
    assert_eq!(int("U01", &format!("[100,false,{}]", all100)), all100);
    assert_eq!(int("U02", &format!("[100,false,{all100},{all100}]")), all100);
    assert_eq!(int("U02", &format!("[100,true,{all100},{all100}]")), 0);
    assert_eq!(int("U02", &format!("[100,false,{all100},1]")), 1);
    assert_eq!(int("U02", &format!("[100,false,{all100},0]")), all100);
    assert_eq!(int("U03", "[100,false,0]"), all100);
    assert_eq!(int("U03", "[100,true,0]"), 0);
    assert_eq!(int("U04", "[100,false,5,5]"), all100);
    assert_eq!(int("U04", "[100,true,5,5]"), 0);
    assert_eq!(int("U05", &format!("[100,false,1,{}]", i128::from(i64::MIN))), 1 << (i128::from(i64::MIN).rem_euclid(100)));
    assert_eq!(int("U05", &format!("[100,false,1,{}]", u64::MAX)), 1 << (i128::from(u64::MAX) % 100));
    assert_eq!(int("U06", &format!("[100,false,{big}]")), 100);
    assert_eq!(int("U06", "[2,false,0]"), 2);
    assert_eq!(call("U07", &format!("[100,false,{}]", 1i128 << 99)), "{\"value\":true}");
    assert_eq!(call("U07", &format!("[100,false,{low}]")), "{\"value\":true}");
    let h = (1i128 << 99) - 1;
    assert_eq!(int("U08", &format!("[100,false,{h}]")), h);
    assert_eq!(int("U08", &format!("[100,false,{}]", -h)), all100 - h);
    assert!(refused("U08", &format!("[100,false,{}]", h + 1)));
    assert!(refused("U08", &format!("[100,false,{}]", -h - 1)));
    assert!(refused("U08", "[2,false,-2]"));
    assert_eq!(int("U08", "[2,false,-1]"), 2);
    assert_eq!(int("U09", &format!("[100,false,{}]", 1i128 << 99)), -h);
    assert_eq!(int("U09", &format!("[100,false,{all100}]")), 0);
    assert_eq!(int("U10", &format!("[100,false,{all100}]")), 0);
    assert_eq!(int("U10", &format!("[100,false,{}]", all100 - 1)), all100 - 1);
    for u in ["U01", "U03", "U06", "U07", "U09", "U10"] {
        assert!(refused(u, "[1,false,1]") && refused(u, "[-1,true,0]"), "{u}");
    }
}

/// Slow models for small n: work bit by bit on a plain array.
#[test]
fn words_match_bitwise_models_for_small_widths() {
    for n in 2..=6u32 {
        let full = (1i128 << n) - 1;
        for a in -70i128..70 {
            let wa = a.rem_euclid(1 << n);
            for one_zero in [false, true] {
                let fix = |v: i128| if one_zero && v == full { 0 } else { v };
                let flipped: i128 = (0..n).map(|i| if (wa >> i) & 1 == 0 { 1 << i } else { 0 }).sum();
                assert_eq!(int("U03", &format!("[{n},{one_zero},{a}]")), fix(flipped));
                for b in [-9i128, -1, 0, 1, 2, 7, 33] {
                    let wb = b.rem_euclid(1 << n);
                    let mut s = wa + wb;
                    if s > full { s = s - (1 << n) + 1; }
                    assert_eq!(int("U02", &format!("[{n},{one_zero},{a},{b}]")), fix(s));
                    let ob = fix(full - wb);
                    let mut d = wa + ob;
                    if d > full { d = d - (1 << n) + 1; }
                    assert_eq!(int("U04", &format!("[{n},{one_zero},{a},{b}]")), fix(d));
                }
                for k in -13i128..13 {
                    let t = k.rem_euclid(i128::from(n));
                    let rot: i128 = (0..i128::from(n)).map(|i| ((wa >> i) & 1) << ((i + t) % i128::from(n))).sum();
                    assert_eq!(int("U05", &format!("[{n},{one_zero},{a},{k}]")), fix(rot));
                }
                let tz = (0..n).find(|&i| (wa >> i) & 1 == 1).unwrap_or(n);
                assert_eq!(int("U06", &format!("[{n},{one_zero},{a}]")), i128::from(tz));
                let top = (wa >> (n - 1)) & 1 == 1;
                assert_eq!(call("U07", &format!("[{n},{one_zero},{a}]")), format!("{{\"value\":{top}}}"));
                let signed = if wa < 1 << (n - 1) { wa } else { -(full - wa) };
                assert_eq!(int("U09", &format!("[{n},{one_zero},{a}]")), signed);
                assert_eq!(int("U10", &format!("[{n},{one_zero},{a}]")), wa % full);
            }
        }
        // U08 and U09 undo each other on the legal range.
        let h = (1i128 << (n - 1)) - 1;
        for v in -h..=h {
            let w = int("U08", &format!("[{n},false,{v}]"));
            assert!((0..full).contains(&w));
            assert_eq!(int("U09", &format!("[{n},false,{w}]")), v);
        }
    }
}

// ---------- remainders U11, U12, U23 ----------

#[test]
fn remainders_at_the_ends() {
    let top = 1i128 << 126;
    assert_eq!(int("U11", &format!("[{top},126]")), 1);
    assert_eq!(int("U12", &format!("[{top},126]")), top);
    assert_eq!(int("U11", &format!("[{top},1]")), 0);
    assert_eq!(int("U12", &format!("[{top},1]")), top % 3);
    assert_eq!(int("U11", "[0,5]"), 0);
    for a in ["[-1,5]", "[5,0]", "[-2,-1]", "[0,-1]"] {
        assert!(refused("U11", a) && refused("U12", a), "{a}");
    }
    assert_eq!(int("U23", &format!("[{top},[\"neg\",126]]")), top);
    assert_eq!(int("U23", &format!("[{top},[\"NEG\",126]]")), 1);
    assert_eq!(int("U23", &format!("[{top},[\"\",126]]")), 1);
    assert!(refused("U23", "[-1,[\"neg\",3]]"));
    assert!(refused("U23", "[1,[\"neg\",-1]]"));
    // Cross-check by a second method: x mod (2^k -/+ 1) through pieces of k bits.
    for k in 1..=126u32 {
        for x in [top, top - 1, 12_345_678_901_234_567_890_123, 3, 0, (1i128 << k) - 1, 1i128 << k] {
            let (mut cyc, mut neg, mut rest, mut sign) = (0i128, 0i128, x, 1i128);
            let mask = (1i128 << k) - 1;
            while rest > 0 {
                cyc += rest & mask;
                neg += sign * (rest & mask);
                sign = -sign;
                rest >>= k;
            }
            assert_eq!(int("U11", &format!("[{x},{k}]")), cyc % mask.max(1), "U11 {x} {k}");
            assert_eq!(int("U12", &format!("[{x},{k}]")), neg.rem_euclid(mask + 2), "U12 {x} {k}");
        }
    }
}

// ---------- channels U13-U19 ----------

fn chans(n: u32) -> [i128; 4] {
    let k = if n % 2 == 0 { n + 1 } else { n + 2 };
    [(1i128 << n) - 1, 1i128 << n, (1i128 << n) + 1, (1i128 << k) - 1]
}

#[test]
fn channels_split_and_rebuild_round_trip_up_to_width_42() {
    for n in 2..=42u32 {
        let [m1, m2, m3, m4] = chans(n);
        let big_m = m1 * m2 * m3;
        for x in [0, 1, big_m - 1, big_m / 2, big_m / 3 + 7] {
            let parts = ints("U13", &format!("[{n},true,{x}]"));
            assert_eq!(parts, vec![x % m1, x % m2, x % m3, x % m4]);
            assert_eq!(ints("U13", &format!("[{n},false,{x}]")), parts[..3].to_vec());
            assert_eq!(int("U14", &format!("[{n},true,[{},{},{}]]", parts[0], parts[1], parts[2])), x);
            assert_eq!(call("U18", &format!("[{n},true,[{},{},{},{}]]", parts[0], parts[1], parts[2], parts[3])), "{\"value\":true}");
            // shifted by whole multiples: only remainders count
            assert_eq!(int("U14", &format!("[{n},false,[{},{},{},999]]", parts[0] - 3 * m1, parts[1] + m2, parts[2] - m3)), x);
        }
        assert!(refused("U13", &format!("[{n},true,{big_m}]")));
        assert!(refused("U13", &format!("[{n},false,-1]")));
        assert_eq!(int("U19", &format!("[{n},false]")), m4);
        assert_eq!(int("U14", &format!("[{n},true,[]]")), 0);
    }
    assert_eq!(int("U19", "[124,true]"), (1i128 << 125) - 1); // even n: k = n + 1
    assert_eq!(int("U19", "[123,true]"), (1i128 << 125) - 1);
    assert_eq!(int("U19", "[2,true]"), 7);
    assert_eq!(int("U19", "[3,true]"), 31);
    assert!(refused("U19", "[1,true]"));
}

#[test]
fn rebuild_and_legality_match_a_search_for_small_widths() {
    for n in [2u32, 3] {
        let [m1, m2, m3, m4] = chans(n);
        let big_m = m1 * m2 * m3;
        for r1 in -1..=m1 {
            for r2 in 0..m2 {
                for r3 in [0, 1, m3 - 1, m3 + 2, -4] {
                    let v = (0..big_m).find(|v| v % m1 == r1.rem_euclid(m1) && v % m2 == r2 && v % m3 == r3.rem_euclid(m3)).unwrap();
                    assert_eq!(int("U14", &format!("[{n},false,[{r1},{r2},{r3}]]")), v);
                    for r4 in [0, 1, m4 - 1, m4 + 3, -2] {
                        // the one number below m1*m2*m3*m4 with these remainders; legal when below M
                        let w = (0..big_m * m4).find(|w| w % m1 == r1.rem_euclid(m1) && w % m2 == r2 && w % m3 == r3.rem_euclid(m3) && w % m4 == r4.rem_euclid(m4)).unwrap();
                        let legal = w < big_m;
                        assert_eq!(call("U18", &format!("[{n},true,[{r1},{r2},{r3},{r4},77]]")), format!("{{\"value\":{legal}}}"));
                    }
                }
            }
        }
        assert!(refused("U18", &format!("[{n},false,[0,0,0,0]]")));
    }
}

#[test]
fn channelwise_operations_take_any_whole_numbers() {
    let max = u64::MAX;
    let min = i64::MIN;
    for n in [2u32, 7, 33, 42] {
        let m = chans(n);
        let xs = [i128::from(max), i128::from(min), -1, 5];
        let ys = [i128::from(max), i128::from(max), i128::from(min), -7];
        let list = |v: &[i128]| format!("[{}]", v.iter().map(i128::to_string).collect::<Vec<_>>().join(","));
        let args = format!("[{n},true,{},{}]", list(&xs), list(&ys));
        let sum: Vec<i128> = (0..4).map(|i| (xs[i] + ys[i]).rem_euclid(m[i])).collect();
        let dif: Vec<i128> = (0..4).map(|i| (xs[i] - ys[i]).rem_euclid(m[i])).collect();
        let pro: Vec<i128> = (0..4).map(|i| (xs[i].rem_euclid(m[i]) * ys[i].rem_euclid(m[i])) % m[i]).collect();
        assert_eq!(ints("U15", &args), sum);
        assert_eq!(ints("U16", &args), dif);
        assert_eq!(ints("U17", &args), pro);
        let three = format!("[{n},false,{},{}]", list(&xs), list(&ys));
        assert_eq!(ints("U17", &three), pro[..3].to_vec());
        assert_eq!(ints("U15", &format!("[{n},true,[1,2],{}]", list(&ys))).len(), 2);
    }
    assert!(refused("U15", "[1,true,[1],[1]]"));
}

// ---------- primes ----------

fn slow_is_prime(n: i128) -> bool {
    n >= 2 && (2..).take_while(|d| d * d <= n).all(|d| n % d != 0)
}

fn slow_order(p: i128) -> i128 {
    let (mut t, mut v) = (1, 2 % p);
    while v != 1 {
        v = v * 2 % p;
        t += 1;
    }
    t
}

fn slow_pow2(e: i128, p: i128) -> i128 {
    let mut v = 1 % p;
    for _ in 0..e { v = v * 2 % p; }
    v
}

#[test]
fn primes_up_to_a_bound_against_trial_division() {
    let all = ints("U20", "[10000]");
    assert_eq!(all.len(), 1229);
    assert_eq!(all, (2..=10000).filter(|&n| slow_is_prime(n)).collect::<Vec<_>>());
    assert_eq!(ints("U20", "[2]"), vec![2]);
    assert!(ints("U20", "[1]").is_empty() && ints("U20", "[-3]").is_empty());
}

#[test]
fn prime_factors_against_trial_division() {
    for n in -5i128..3000 {
        let want: Vec<i128> = (2..=n.max(1)).filter(|&d| n % d == 0 && slow_is_prime(d)).collect();
        assert_eq!(ints("U21", &format!("[{n}]")), want, "{n}");
    }
    assert_eq!(ints("U21", "[68719476735]"), vec![3, 5, 7, 13, 19, 37, 73, 109]);
    assert_eq!(ints("U21", "[68719476731]"), vec![68719476731]); // largest prime below 2^36
}

#[test]
fn order_of_two_against_counting() {
    for p in (3i128..4000).step_by(2) {
        let want = if slow_pow2(p - 1, p) == 1 { slow_order(p) } else { p - 1 };
        assert_eq!(int("U22", &format!("[{p}]")), want, "{p}");
    }
    assert_eq!(int("U22", "[341]"), 10);
    assert_eq!(int("U22", "[9]"), 8);
    assert_eq!(int("U22", "[3]"), 2);
    assert_eq!(int("U22", "[68719476731]"), slow_order_big(68_719_476_731));
    for p in ["[2]", "[1]", "[0]", "[-5]", "[-3]", "[68719476736]"] { assert!(refused("U22", p), "{p}"); }
}

/// Order by checking every divisor of p - 1 with plain square-and-multiply.
fn slow_order_big(p: i128) -> i128 {
    let pw = |mut e: i128| { let (mut r, mut b) = (1i128, 2i128); while e > 0 { if e & 1 == 1 { r = r * b % p; } b = b * b % p; e >>= 1; } r };
    let mut best = p - 1;
    let mut d = 1;
    while d * d <= p - 1 {
        if (p - 1) % d == 0 {
            if pw(d) == 1 { best = best.min(d); }
            if pw((p - 1) / d) == 1 { best = best.min((p - 1) / d); }
        }
        d += 1;
    }
    best
}

fn slow_covered(k: i128, l: i128) -> (Vec<i128>, Vec<i128>) {
    let mut covered = Vec::new();
    let mut certain = Vec::new();
    let mut gap = false;
    for p in (3..=l).filter(|&p| slow_is_prime(p)) {
        let t = slow_order(p);
        let g = if t % 2 == 0 { t / 2 } else { t };
        if g <= k {
            covered.push(p);
            if !gap { certain.push(p); }
        } else {
            gap = true;
        }
    }
    (covered, certain)
}

#[test]
fn covered_primes_against_the_definition() {
    let ns = [0i128, 1, 3, 15, 2047, 4_294_967_295, 18_446_744_073_709_551_615, 1i128 << 126, 3 * 5 * 7 * 11 * 13 * 17 * 19 * 23 * 29 * 31 * 37 * 41 * 43, 359_628_075, 1093 * 3511];
    for (k, l) in [(1, 3), (2, 37), (12, 200), (31, 1881), (64, 3000), (5, 4), (0, 3000), (64, 2), (35, 100), (20, 3000)] {
        let (covered, certain) = slow_covered(k, l);
        for n in ns {
            let divs: Vec<i128> = covered.iter().copied().filter(|p| n % p == 0).collect();
            assert_eq!(ints("U24", &format!("[{k},{l},{n}]")), divs, "U24 {k} {l} {n}");
            let first = divs.first().map_or("null".to_string(), i128::to_string);
            assert_eq!(call("U25", &format!("[{k},{l},{n}]")), format!("{{\"value\":{first}}}"));
            let sure = certain.iter().find(|&&p| n % p == 0).map_or("null".to_string(), i128::to_string);
            assert_eq!(call("U26", &format!("[{k},{l},{n}]")), format!("{{\"value\":{sure}}}"));
        }
        for u in ["U24", "U25", "U26"] {
            let neg = format!("[{k},{l},-2]");
            assert_eq!(refused(u, &neg), !covered.is_empty(), "{u} {neg}");
        }
    }
    assert!(ints("U24", "[0,3000,-1]").is_empty());
    assert_eq!(call("U26", "[0,3000,-1]"), "{\"value\":null}");
    assert_eq!(call("U25", "[64,1,-1]"), "{\"value\":null}");
}

// ---------- durations ----------

#[test]
fn durations_round_after_each_step() {
    let s = 0.1f64;
    let p = u64::MAX;
    assert_eq!(call("U27", &format!("[\"x\",0.1,{p},0]")), format!("{{\"value\":{:?}}}", s * 18_446_744_073_709_551_616.0));
    assert_eq!(call("U27", "[\"x\",0.0,-5,0]"), "{\"value\":-0.0}");
    assert_eq!(call("U27", "[\"x\",0.0,5,0]"), "{\"value\":0.0}");
    let want = (0.3f64 * 7.0) * -9_223_372_036_854_775_808.0;
    assert_eq!(call("U28", &format!("[\"\",0.3,7,{}]", i64::MIN)), format!("{{\"value\":{want:?}}}"));
    let want = 3.0 * ((0.3f64 * 7.0) * 11.0);
    assert_eq!(call("U29", "[\"\",0.3,7,11,3]"), format!("{{\"value\":{want:?}}}"));
    // 2^53 + 1 converts to 2^53 (ties to even)
    assert_eq!(call("U27", "[\"\",1.0,9007199254740993,0]"), "{\"value\":9007199254740992.0}");
    assert!(refused("U27", "[\"\",1,1,1]"));
}

#[test]
fn time_budget_record() {
    let v = value("U30", "[0.0,-1,4]");
    assert_eq!(v.to_string(), "{\"sync\":-0.0,\"execute\":0.0,\"vote\":0.0,\"verify\":-0.0,\"total\":0.0}");
    let v = value("U30", &format!("[1.0,{},1]", u64::MAX));
    let Some(Value::Float(e)) = v.get("execute") else { panic!() };
    assert_eq!(*e, 18_446_744_073_709_551_616.0);
    let v = value("U30", &format!("[1.0,{},1]", i64::MIN));
    let Some(Value::Float(e)) = v.get("execute") else { panic!() };
    assert_eq!(*e, -9_223_372_036_854_775_807.0f64);
    assert!(refused("U30", "[1.0,5,0]"));
    // compensated total against a plain re-computation of the rule
    for (s, w, e) in [(0.1f64, 3i128, 7i128), (8.5e-12, 36, 4), (0.3, 1_000_003, -3), (1e-300, 5, 2)] {
        let t = w as f64 * s;
        let terms = [(t / e as f64) / 2.0, (w + 1) as f64 * s, s, t];
        let (mut r, mut c) = (0.0f64, 0.0f64);
        for x in terms {
            let y = r + x;
            c += if r.abs() >= x.abs() { (r - y) + x } else { (x - y) + r };
            r = y;
        }
        let total = if c != 0.0 && c.is_finite() { r + c } else { r };
        let v = value("U30", &format!("[{s:?},{w},{e}]"));
        assert_eq!(v.get("total"), Some(&Value::Float(total)));
    }
}

// ---------- bit planes ----------

#[test]
fn table_lookup_against_bit_by_bit() {
    let vals = [0i128, -1, 1, -204, 97050, 1i128 << 100, -(1i128 << 100), 12_345_678_901_234_567_890_123_456, -98_765_432_109_876_543_210];
    let mut x = 0x9e37_79b9_7f4a_7c15_u64;
    let mut next = || { x ^= x << 13; x ^= x >> 7; x ^= x << 17; x };
    for round in 0..400 {
        let pick = |r: u64| vals[(r % vals.len() as u64) as usize] ^ i128::from(r >> 3);
        let (m, s0, s1, s2, s3) = (pick(next()), pick(next()), pick(next()), pick(next()), pick(next()));
        let t = i128::from(next() % 200_000) - 70_000;
        let mut want = 0i128;
        for v in 0..128 {
            let bit = |z: i128| (z >> v) & 1;
            let j = bit(s0) + 2 * bit(s1) + 4 * bit(s2) + 8 * bit(s3);
            if bit(m) == 1 && (t >> j) & 1 == 1 { want |= 1i128 << v; }
        }
        assert_eq!(int("U31", &format!("[{m},{t},{s0},{s1},{s2},{s3}]")), want, "round {round}");
    }
}

#[test]
fn planes_round_trip() {
    let values = [5i128, 0, 1099511627775, 77, 1 << 39, 3];
    let list = |v: &[i128]| format!("[{}]", v.iter().map(i128::to_string).collect::<Vec<_>>().join(","));
    let planes = ints("U32", &format!("[{},40]", list(&values)));
    assert_eq!(planes.len(), 40);
    assert_eq!(ints("U33", &format!("[{},{}]", list(&planes), values.len())), values.to_vec());
    assert!(refused("U32", "[[1099511627776],40]"));
    assert!(refused("U32", "[[],1]"));
    assert!(ints("U32", "[[],-1]").is_empty());
    assert!(ints("U32", "[[],0]").is_empty());
    assert!(refused("U32", "[[1],0]"));
    assert!(ints("U33", "[[],-1]").is_empty());
    assert_eq!(ints("U33", "[[],3]"), vec![0, 0, 0]);
    assert!(refused("U33", "[[3,-1],3]"));
    assert!(refused("U33", "[[-1],-1]"));
    // 127 values still fit in a whole number of 127 bits plus sign
    let ones = vec![1i128; 127];
    assert_eq!(ints("U32", &format!("[{},1]", list(&ones))), vec![i128::MAX]);
}

// ---------- reference ----------

#[test]
fn reference_calculations() {
    assert_eq!(int("U34", "[-18446744073709551616,130]"), 64);
    assert_eq!(int("U34", &format!("[{},130]", 1i128 << 100)), 100);
    assert_eq!(int("U34", "[0,130]"), 130);
    assert_eq!(int("U34", "[0,-2]"), 0);
    assert_eq!(int("U34", "[8,0]"), 0);
    assert_eq!(int("U34", "[-12,64]"), 2);
    assert_eq!(int("U35", "[18446744073709551615,[4294967296]]"), 1);
    assert_eq!(int("U35", "[18446744073709551615,[3]]"), 6_148_914_691_236_517_205);
    assert_eq!(int("U35", "[10,[-2]]"), -5);
    assert_eq!(int("U35", "[-5,[0]]"), 1);
    assert_eq!(int("U35", "[0,[2]]"), 1);
    assert_eq!(int("U35", "[10,[]]"), 1);
    assert_eq!(int("U35", "[100,[11,0]]"), 1);
    assert!(refused("U35", "[0,[0]]"));
    let table = ints("U36", "[3000]");
    assert_eq!(table.len(), 3001);
    for (i, &f) in table.iter().enumerate().skip(2) {
        let i = i as i128;
        assert_eq!(f, (2..=i).find(|d| i % d == 0).unwrap());
    }
    assert_eq!(ints("U36", "[0]"), vec![0]);
    assert_eq!(ints("U36", "[1]"), vec![0, 1]);
}

// ---------- never a panic, always fast ----------

#[test]
fn wild_inputs_are_answered_or_refused_without_panic() {
    let pool = [
        "0", "1", "2", "-1", "3", "100", "126", "127", "128", "200", "-200", "170141183460469231731687303715884105727",
        "-170141183460469231731687303715884105728", "18446744073709551615", "1.5", "-0.0", "true", "false", "null",
        "\"neg\"", "[]", "[0,0,0,0]", "[-1,170141183460469231731687303715884105727]", "[\"neg\",127]", "[\"neg\",200]",
        "[170141183460469231731687303715884105727,-170141183460469231731687303715884105728,5]", "{}",
    ];
    let mut x = 0x2545_f491_4f6c_dd1d_u64;
    let mut next = || { x ^= x << 13; x ^= x >> 7; x ^= x << 17; x };
    for u in 1..=37 {
        let unit = format!("U{u:02}");
        for _ in 0..1500 {
            let n = (next() % 7) as usize;
            let args: Vec<&str> = (0..n).map(|_| pool[(next() % pool.len() as u64) as usize]).collect();
            let _ = call(&unit, &format!("[{}]", args.join(",")));
        }
    }
}

#[test]
fn heavy_calls_stay_fast() {
    let heavy = [
        ("U20", "[10000]"), ("U21", "[68719476735]"), ("U21", "[68719476731]"), ("U22", "[68719476731]"),
        ("U22", "[68719476729]"), ("U24", "[64,3000,0]"), ("U26", "[64,3000,85070591730234615865843651857942052864]"),
        ("U36", "[3000]"), ("U14", "[42,true,[-9223372036854775808,18446744073709551615,7]]"),
        ("U32", "[[1099511627775,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16],64]"),
    ];
    for (unit, args) in heavy {
        let start = std::time::Instant::now();
        for _ in 0..20 { let _ = call(unit, args); }
        let per_call = start.elapsed() / 20;
        assert!(per_call.as_millis() < 100, "{unit} {args} took {per_call:?}");
    }
}
