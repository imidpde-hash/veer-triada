"""Collect all measured numbers into data.json for the German application (German number format)."""
import csv, json, re
from pathlib import Path

W = Path("/home/claude/triada_work")
S = json.load(open(W / "out/summary.json"))
desk, nuc = S["GAMING-PC"], S["NUCBOX_M8"]
de = lambda x, n=1: f"{x:.{n}f}".replace(".", ",")

def m(s):
    return {"eac": de(s["ring_eac"]), "lazy": de(s["ring_lazy"]), "r4": de(s["ring_4"]),
            "best": de(s["eights_best"]), "best_k": s["eights_best_k"], "share": round(100 * s["share_of_theory"]),
            "checked": de(s["checked_k"]), "check_pct": round(100 * (s["checked_k_time_ratio"] - 1)),
            "check_k": de(s["checked_k_time_ratio"]), "check1": de(s["checked_1_time_ratio"]),
            "tree": de(s["tree_k"]), "tree_slow": de(s["tree_slowdown"])}

data = {"desk": m(desk), "nuc": m(nuc)}
lz = sorted([desk["lazy_vs_eac"], nuc["lazy_vs_eac"]]); r4 = sorted([desk["ring4_vs_eac"], nuc["ring4_vs_eac"]])
tr = sorted([desk["tree_slowdown"], nuc["tree_slowdown"]])
data["cmp"] = {"lazy": f"{de(lz[0])}- bis {de(lz[1])}-mal", "r4": f"{de(r4[0])}- bis {de(r4[1])}-mal",
               "tree": f"{round(tr[0])}- bis {round(tr[1])}-mal"}

# FPGA: RTL tests, fault injection, P&R
rtl = (W / "fpga/results/verilator_1000_tests.txt").read_text().splitlines()
tests = sum(int(re.search(r"pass=(\d+)", l).group(1)) for l in rtl if "RESULT" in l)
fails = sum(int(re.search(r"fail=(\d+)", l).group(1)) for l in rtl if "RESULT" in l)
inj = sum(int(re.search(r"injected=(\d+)", l).group(1)) for l in rtl if "RESULT" in l)
det = sum(int(re.search(r"detected=(\d+)", l).group(1)) for l in rtl if "RESULT" in l)
ben = sum(int(re.search(r"benign=(\d+)", l).group(1)) for l in rtl if "RESULT" in l)
mis = sum(int(re.search(r"missed=(\d+)", l).group(1)) for l in rtl if "RESULT" in l)
assert fails == 0 and mis == 0
rows = list(csv.DictReader(open(W / "fpga/pnr/summary.csv")))
get = lambda n: next((r for r in rows if r["name"] == n and r["status"] == "ok"), None)
fmt_int = lambda x: f"{int(x):,}".replace(",", " ") if x else "-"
table = [["Baustein", "Akkus K", "Prüfung", "Faltung", "Pipeline", "Fmax, MHz", "LUT", "FF", "Block-RAM", "On-Chip GB/s"]]
for r in rows:
    if r["status"] != "ok":
        continue
    K = int(r["K"]); f = float(r["fmax_mhz"])
    table.append([r["device"], str(K), "ja" if r["CHECK"] == "1" else "nein", "am Ende" if r["LAZY"] == "1" else "je Schritt",
                  "ja" if r["PIPE"] == "1" else "nein", de(f), fmt_int(r["lut4"]), fmt_int(r["ff"]),
                  f'{r["bram_used"]}/{r["bram_total"]}', de(K * 4 * f * 1e6 / 1e9)])
ice1, ice0 = get("ice40_K8_L1_C1_P1"), get("ice40_K8_L1_C1_P0")
e1, e0 = get("ecp5_K16_L1_C1_P1"), get("ecp5_K16_L1_C1_P0")
ec0 = get("ecp5_K16_L1_C0_P1"); ic0 = get("ice40_K8_L1_C0_P1")
lut_f = (int(e1["lut4"]) / int(ec0["lut4"]) + int(ice1["lut4"]) / int(ic0["lut4"])) / 2
big = [r for r in rows if r["status"] == "ok" and r["family"] == "ecp5" and int(r["K"]) >= 64]
if big:
    b = max(big, key=lambda r: int(r["K"]))
    K = int(b["K"]); f = float(b["fmax_mhz"]); gbs = K * 4 * f * 1e6 / 1e9
    k_line = (f"Mit {K} Akkumulatoren auf dem ECP5-85F ({b['bram_used']} von {b['bram_total']} Block-RAMs) ergibt sich bei "
              f"{de(f)} MHz ein Durchsatz von {de(gbs)} GB/s aus dem chipinternen Speicher, allerdings nur für "
              f"{K * 2} KiB Daten.")
else:
    k_line = ""
data["fpga"] = {"rtl_tests": f"{tests:,}".replace(",", " "), "inj": f"{inj:,}".replace(",", " "),
                "det": f"{det:,}".replace(",", " "), "benign": ben,
                "table": table, "table_widths": [1500, 700, 800, 1000, 900, 950, 900, 850, 1000, 1038],
                "ice_p0": de(float(ice0["fmax_mhz"])), "ice_p1": de(float(ice1["fmax_mhz"])),
                "ice_gain": round(100 * (float(ice1["fmax_mhz"]) / float(ice0["fmax_mhz"]) - 1)),
                "ecp_p0": de(float(e0["fmax_mhz"])), "ecp_p1": de(float(e1["fmax_mhz"])),
                "ecp_gain": round(100 * (float(e1["fmax_mhz"]) / float(e0["fmax_mhz"]) - 1)),
                "check_lut_factor": de(lut_f), "k128_line": k_line}
hashes = dict(l.split()[::-1] for l in (W / "application/hashes.txt").read_text().splitlines())
data["hash"] = {"bench": hashes["bench/TriadaBench.cs"], "verify": hashes["proofs/verify_claims.py"]}
assert sum(data["fpga"]["table_widths"]) == 9638
json.dump(data, open(W / "application/data.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in data.items() if k != "fpga"}, ensure_ascii=False))
print({k: v for k, v in data["fpga"].items() if k != "table"})
for r in data["fpga"]["table"]:
    print(r)
