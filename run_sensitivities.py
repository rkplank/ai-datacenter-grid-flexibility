"""
One-way sensitivity sweeps around the core Michigan case (HiGHS).

Around the core case (15 Mt CO2 cap, 2,000 MW DC, $50k/MW-yr wire, alpha 0 / 20%):
  1. sens_alpha.csv       alpha in {0, 10, 20, 30}% x DC zone {B, A}          (8 runs)
  2. sens_trans_cost.csv  wire cost in {25k, 50k, 100k, 150k} $/MW-yr x S1-S4  (16 runs)
                          + exact S3-vs-S2 breakeven wire cost (bisection)
  3. sens_co2_cap.csv     cap in {uncapped, 20, 15, 11.5} Mt/yr x S1-S4        (16 runs)
  4. sens_dc_scale.csv    dc_mw in {1000, 2000, 3000} x S1-S4                  (12 runs)
  5. sens_batt_deep_decarb.csv  30% battery ITC x cap in {15, 5} Mt x S1-S4    (8 runs)

Every run passes checks 1-5 (NSE = 0, max |residual| < 1e-5 MW, ...) and every complete
S1-S4 block passes check 6 (temporal flexibility never raises cost).

Usage:  python run_sensitivities.py [--only alpha,trans,co2,dc,batt]
"""

import argparse
import time
from pathlib import Path

import pandas as pd

from run_michigan import DC_MW, SCENARIOS, check_flex_dominance, solve_and_verify
from src.data_pipeline import load_michigan_data

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "results" / "michigan"

ALPHAS = [0.0, 0.10, 0.20, 0.30]
TRANS_COSTS = [25_000.0, 50_000.0, 100_000.0, 150_000.0]
CO2_CAPS = [None, 20e6, 15e6, 11.5e6]
DC_SCALES = [1000.0, 2000.0, 3000.0]
BATT_ITC = 0.30
BATT_CASES = [("15 Mt + 30% ITC", 15e6), ("5 Mt + 30% ITC", 5e6)]  # 5 Mt ~ 87% below the 38.9 Mt baseline

COMPACT = [
    "Scenario",
    "DC_Zone",
    "DC_MW",
    "Alpha_%",
    "Total_Cost_$M",
    "New_Wire_MW",
    "New_Wind_A_MW",
    "New_Solar_A_MW",
    "New_Solar_B_MW",
    "New_CC_MW",
    "New_CT_MW",
    "New_Batt_A_MW",
    "New_Batt_B_MW",
    "Curtail_%",
    "CO2_Mt",
    "CO2_Price_$/t",
    "PRM_Sys_$/kWyr",
    "LCR_B_$/kWyr",
    "Avg_LMP_A",
    "Avg_LMP_B",
    "Min_RM_%",
    "Binding_Shave_MW",
    "Max_Resid_MW",
]


def run_block(data, dc_mw=DC_MW, tag=""):
    """S1-S4 for one parameter setting; returns rows and enforces check 6."""
    rows = [solve_and_verify(data, lab, z, dc_mw, a, quiet=True)[0] for lab, z, a in SCENARIOS]
    check_flex_dominance({r["Scenario"]: r["Total_Cost_$M"] for r in rows}, tag)
    return rows


def _log(df, key):
    print(df[[key] + [c for c in COMPACT if c in df.columns and c != key]].to_string(index=False))


def sweep_alpha():
    data = load_michigan_data()
    rows = []
    for zone in ("B", "A"):
        for a in ALPHAS:
            r = solve_and_verify(data, f"{zone}_alpha{int(a * 100)}", zone, DC_MW, a, quiet=True)[0]
            rows.append(r)
        costs = [r["Total_Cost_$M"] for r in rows[-len(ALPHAS) :]]
        assert all(c2 <= c1 + 1e-2 for c1, c2 in zip(costs, costs[1:])), f"cost not monotone in alpha ({zone})"
    df = pd.DataFrame(rows)
    df["Saving_vs_alpha0_$M"] = df.groupby("DC_Zone")["Total_Cost_$M"].transform(lambda c: c.iloc[0] - c).round(2)
    return df


def _s3_minus_s2(cost):
    data = load_michigan_data(trans_inv_cost=cost)
    s2 = solve_and_verify(data, "S2", "B", DC_MW, 0.20, quiet=True)[0]
    s3 = solve_and_verify(data, "S3", "A", DC_MW, 0.00, quiet=True)[0]
    return s3["Total_Cost_$M"] - s2["Total_Cost_$M"], s2, s3


def breakeven_s3_s2(df, tol=1.0):
    """Wire cost c* where S3 (rural, rigid) and S2 (urban, 20% flex) cost the same.
    Optimal cost is piecewise linear in c (slope = built wire MW), so bisection on the
    sign of S3 - S2 converges to the exact crossing; reported to +/- tol $/MW-yr."""
    piv = df.pivot_table(index="Trans_Cost_$/MWyr", columns="Scenario", values="Total_Cost_$M")
    diff = (piv["S3_SpatialA"] - piv["S2_TempFlex"]).sort_index()
    grid = list(diff.items())
    bracket = next(((c1, c2) for (c1, d1), (c2, d2) in zip(grid, grid[1:]) if (d1 > 0) != (d2 > 0)), None)
    if bracket is None:  # extend below the sweep grid
        lo_c = 0.0
        d0 = _s3_minus_s2(lo_c)[0]
        if (d0 > 0) == (grid[0][1] > 0):
            return None, diff
        bracket = (lo_c, grid[0][0])
    lo, hi = bracket
    d_lo = _s3_minus_s2(lo)[0] if lo not in diff.index else diff[lo]
    while hi - lo > tol:
        mid = 0.5 * (lo + hi)
        d_mid = _s3_minus_s2(mid)[0]
        if (d_mid > 0) == (d_lo > 0):
            lo, d_lo = mid, d_mid
        else:
            hi = mid
    c_star = 0.5 * (lo + hi)
    d_star, s2, s3 = _s3_minus_s2(c_star)
    return {
        "breakeven_$/MWyr": round(c_star, 0),
        "S3_minus_S2_at_c*_$M": round(d_star, 3),
        "S2_wire_MW": s2["New_Wire_MW"],
        "S3_wire_MW": s3["New_Wire_MW"],
    }, diff


def sweep_trans():
    rows = []
    for c in TRANS_COSTS:
        for r in run_block(load_michigan_data(trans_inv_cost=c), tag=f"wire {c:,.0f}"):
            r["Trans_Cost_$/MWyr"] = c
            rows.append(r)
    return pd.DataFrame(rows)


def sweep_co2():
    rows = []
    for cap in CO2_CAPS:
        for r in run_block(load_michigan_data(co2_cap_tons=cap), tag=f"cap {cap}"):
            r["CO2_Cap_Mt"] = "Uncapped" if cap is None else cap / 1e6
            rows.append(r)
    return pd.DataFrame(rows)


def sweep_dc():
    data = load_michigan_data()
    rows = []
    for mw in DC_SCALES:
        rows += run_block(data, dc_mw=mw, tag=f"dc {mw:.0f}")
    return pd.DataFrame(rows)


def sweep_batt():
    rows = []
    for case, cap in BATT_CASES:
        data = load_michigan_data(co2_cap_tons=cap, batt_itc=BATT_ITC)
        for r in run_block(data, tag=case):
            r["Case"], r["CO2_Cap_Mt"], r["Batt_ITC_%"] = case, cap / 1e6, int(BATT_ITC * 100)
            r["Batt_Inv_$/MWyr"] = round(data["cand_stor"]["New_Batt_A"]["inv_cost"], 0)
            r["New_Batt_Total_MW"] = round(r["New_Batt_A_MW"] + r["New_Batt_B_MW"], 1)
            rows.append(r)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="alpha,trans,co2,dc,batt")
    which = set(ap.parse_args().only.split(","))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pd.set_option("display.width", 320)
    pd.set_option("display.max_columns", 80)
    t0 = time.time()
    n = 0

    if "alpha" in which:
        df = sweep_alpha()
        df.to_csv(OUT_DIR / "sens_alpha.csv", index=False)
        n += len(df)
        print("\n=== 1. FLEXIBILITY SWEEP (alpha) ===")
        _log(df, "Saving_vs_alpha0_$M")

    if "trans" in which:
        df = sweep_trans()
        n += len(df)
        be, diff = breakeven_s3_s2(df)
        df["S3_minus_S2_$M"] = df["Trans_Cost_$/MWyr"].map(diff).round(2)
        df["Breakeven_S3_vs_S2_$/MWyr"] = be["breakeven_$/MWyr"] if be else float("nan")
        df.to_csv(OUT_DIR / "sens_trans_cost.csv", index=False)
        print("\n=== 2. TRANSMISSION COST SWEEP ===")
        _log(df, "Trans_Cost_$/MWyr")
        print("S3 - S2 cost ($M) by wire cost:", {int(k): round(v, 2) for k, v in diff.items()})
        print("Breakeven:", be if be else "no crossing in [0, 150k]: S3 vs S2 ordering never flips")

    if "co2" in which:
        df = sweep_co2()
        df.to_csv(OUT_DIR / "sens_co2_cap.csv", index=False)
        n += len(df)
        print("\n=== 3. CO2 CAP SWEEP ===")
        _log(df, "CO2_Cap_Mt")

    if "dc" in which:
        df = sweep_dc()
        df.to_csv(OUT_DIR / "sens_dc_scale.csv", index=False)
        n += len(df)
        print("\n=== 4. DATA CENTER SCALE SWEEP ===")
        _log(df, "DC_MW")

    if "batt" in which:
        df = sweep_batt()
        df.to_csv(OUT_DIR / "sens_batt_deep_decarb.csv", index=False)
        n += len(df)
        print("\n=== 5. BATTERY ITC + DEEP DECARB SWEEP ===")
        _log(df, "Case")

    print(
        f"\nAll {n} sweep runs PASSED checks 1-5 (NSE = 0, |resid| < 1e-5 MW); every S1-S4 block PASSED "
        f"check 6. Total {time.time() - t0:.0f}s. Saved to results/michigan/sens_*.csv"
    )


if __name__ == "__main__":
    main()
