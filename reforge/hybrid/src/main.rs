#![forbid(unsafe_code)]
use std::io::{self, BufRead, Read, Write};
use veer_triada::{
    experiment as exp,
    triada::{self, Change, Fault, Mode},
    veer::parse_observations,
    Result,
};

fn command() -> Result<()> {
    let mut args: Vec<_> = std::env::args().skip(1).collect();
    let states = args.iter().any(|s| s == "--states");
    let counting = args.iter().any(|s| s == "--counting");
    args.retain(|s| s != "--states" && s != "--counting");
    let mut out = io::BufWriter::new(io::stdout().lock());
    let io_err = |e: io::Error| e.to_string();
    match args.first().map_or("demo",String::as_str) {
        "demo" if args.len()<=1=>writeln!(out,"{}",exp::demo()?).map_err(io_err)?,
        "matrix" if args.len()==1=>exp::matrix(&mut out)?,
        "coupled" if args.len()==1=>exp::coupled(&mut out,false)?,
        "operand" if args.len()==1=>exp::coupled(&mut out,true)?,
        "audit" if args.len()==1=>{
            for (i,line) in io::stdin().lock().lines().enumerate(){
                let audit=triada::audit_row(&line.map_err(io_err)?).map_err(|e|format!("line {}: {e}",i+1))?;
                writeln!(out,"{}",audit.json()).map_err(io_err)?;
            }
        }
        "fit" if args.len()==3 || args.len()==12=>{
            let seed=args[1].parse().map_err(|_|"invalid seed")?;
            let mode=Mode::parse(&args[2])?;
            let fault=if args.len()==12{
                let num=|i:usize| args[i].parse::<u32>().map_err(|_|"invalid event value");
                Some(Fault{tick:num(3)? as usize,slot:num(4)? as usize,change:Change::Recorded{
                    a:num(5)?,b:num(6)?,limit:num(7)?,word:[num(8)?,num(9)?,num(10)?,num(11)?]}})
            }else{None};
            let mut s=String::new();
            io::stdin().take(8_388_609).read_to_string(&mut s).map_err(io_err)?;
            if s.len()>8_388_608{return Err("trace over 8 MiB".into());}
            let batches=parse_observations(&s)?;
            let r=exp::replay_with(seed,&batches,mode,fault,counting)?;
            writeln!(out,"{}",r.json(states)).map_err(io_err)?;
        }
        "fixture" if args.len()==2=>{
            let (_,seed,batches)=exp::fixture(args[1].parse().map_err(|_|"invalid id")?)?;
            let r=exp::replay(seed,&batches,Mode::Hybrid,None)?;
            writeln!(out,"{}",r.json(true)).map_err(io_err)?;
        }
        _=>return Err("usage: veer-triada demo | audit | fit SEED MODE [TICK SLOT A B LIMIT R15 R16 R17 R31] [--states] [--counting] | fixture ID | matrix | coupled | operand".into())
    }
    out.flush().map_err(io_err)
}

fn main() {
    if let Err(e) = command() {
        eprintln!("{e}");
        std::process::exit(2);
    }
}
