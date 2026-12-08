"""
Core Michigan run: uncapped baselines and the 15 Mt CO2-capped 2x2 scenario matrix.

  Baselines (no CO2 cap):  B0_NoDC_Uncapped, B1_DC2000B_Uncapped
  Core 2x2 (15 Mt cap):    S1_StatusQuo (B, 0%), S2_TempFlex (B, 20%),
                           S3_SpatialA (A, 0%),  S4_JointFlexA (A, 20%)

Core case (load_michigan_data defaults): 2,000 MW DC, 2,500 MW corridor at $50k/MW-yr,
15% PRM and Zone B local clearing requirement at every modeled hour, 30 representative days,
existing wind calibrated to EIA's 30% Michigan fleet CF, VOLL $100k/MWh, 10 GW cap on new
Zone A wind. Solver: HiGHS (GLPK cross-check if installed).

Usage:  python run_michigan.py [--rebuild]
Output: results/michigan/core_baselines.csv, core_summary.csv, hourly_S1.csv ... hourly_S4.csv
"""

import argparse
import time
from pathlib import Path

import pandas as pd
import pyomo.environ as pyo

from src import extract_hourly_dispatch, solve_michigan_cem, verify_and_summarize
from src.data_pipeline import load_michigan_data, run_pipeline
from src.model import DEFAULT_SOLVER

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "results" / "michigan"

DC_MW = 2000.0
CORE_CAP = 15_000_000.0
SOLVER = DEFAULT_SOLVER  # HiGHS (appsi_highs); GLPK runs only as the cross-check below
SCENARIOS = [
    ("S1_StatusQuo", "B", 0.00),
    ("S2_TempFlex", "B", 0.20),
    ("S3_SpatialA", "A", 0.00),
    ("S4_JointFlexA", "A", 0.20),
]
SHOW = [
    "Scenario",
    "DC_Zone",
    "Alpha_%",
    "Total_Cost_$M",
    "New_Batt_A_MW",
    "New_Batt_B_MW",
    "New_Wind_A_MW",
    "New_Solar_A_MW",
    "New_Solar_B_MW",
    "New_CC_MW",
    "New_CT_MW",
    "New_Wire_MW",
    "Curtail_%",
    "CO2_Mt",
    "CO2_Price_$/t",
    "PRM_Sys_$/kWyr",
    "LCR_B_$/kWyr",
    "Avg_LMP_A",
    "Avg_LMP_B",
    "Min_RM_%",
    "Binding_Shave_MW",
    "WindCap_Dual_$/kWyr",
    "Max_Resid_MW",
]


def solve_and_verify(data, label, zone, dc_mw, alpha, solver=SOLVER, quiet=False):
    """Solve one case, run checks 1-5 (raises on failure), return (summary row, model, meta)."""
    t0 = time.time()
    m, meta = solve_michigan_cem(data, dc_zone=zone, dc_mw=dc_mw, alpha=alpha, solver_name=solver)
    row = verify_and_summarize(m, data, meta, label, schema="michigan")
    assert row["Max_Resid_MW"] < 1e-5
    row["Solver"], row["Solve_s"] = meta["solver"], round(time.time() - t0, 1)
    if not quiet:
        print(
            f"[PASS] {label:<22} | {meta['solver']:<5} | Cost ${row['Total_Cost_$M']:>8.2f}M/yr | "
            f"CO2 {row['CO2_Mt']:6.2f} Mt | Wire {row['New_Wire_MW']:>7.1f} MW | "
            f"|Resid| {row['Max_Resid_MW']:.1e} | {row['Solve_s']}s"
        )
    return row, m, meta


def check_flex_dominance(costs, tag=""):
    """Check 6: temporal flexibility never raises cost within a siting zone."""
    assert costs["S2_TempFlex"] <= costs["S1_StatusQuo"] + 1e-2, f"{tag}: temporal flex raised cost in Zone B"
    assert costs["S4_JointFlexA"] <= costs["S3_SpatialA"] + 1e-2, f"{tag}: temporal flex raised cost in Zone A"


def cross_check(data, label, zone, alpha):
    """GLPK vs HiGHS: objective and summed system dual prices (PRM, LCR, CO2).
    Skipped (returns None) if GLPK is not installed."""
    if not pyo.SolverFactory("glpk").available(exception_flag=False):
        print(f"[SKIP ] {label:<14} | GLPK not installed; HiGHS used for all runs")
        return None
    out = {}
    for s in ("glpk", "appsi_highs"):
        m, meta = solve_michigan_cem(data, dc_zone=zone, dc_mw=DC_MW, alpha=alpha, solver_name=s)
        assert meta["solver"] == s, f"requested {s}, got {meta['solver']}"
        duals = {"c_co2": m.dual[m.c_co2]}
        for name in ("c_prm", "c_prm_net", "c_lcr"):
            if hasattr(m, name):
                c = getattr(m, name)
                duals[name] = sum(m.dual[c[k]] for k in c) if c.is_indexed() else m.dual[c]
        out[s] = (pyo.value(m.obj), duals)
    (og, dg), (oh, dh) = out["glpk"], out["appsi_highs"]
    rel = abs(og - oh) / abs(og)
    dgap = max(abs(dg[k] - dh[k]) for k in dg)
    ok = rel < 1e-7 and dgap < 1e-2
    print(
        f"[{'MATCH' if ok else 'DIFF '}] {label:<14} | obj ${og:,.0f} vs ${oh:,.0f} (rel {rel:.1e}) | "
        f"max dual gap {dgap:.1e} over {', '.join(dg)}"
    )
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true", help="rebuild data/processed/ from data/raw/")
    args = ap.parse_args()
    if args.rebuild:
        run_pipeline(verbose=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pd.set_option("display.width", 300)
    pd.set_option("display.max_columns", 80)

    print("=== UNCAPPED 2030 BASELINES ===")
    data_u = load_michigan_data(co2_cap_tons=None)
    base = [
        solve_and_verify(data_u, "B0_NoDC_Uncapped", "B", 0.0, 0.0)[0],
        solve_and_verify(data_u, "B1_DC2000B_Uncapped", "B", DC_MW, 0.0)[0],
    ]
    pd.DataFrame(base).to_csv(OUT_DIR / "core_baselines.csv", index=False)

    print(f"\n=== CORE 2x2 MICHIGAN MATRIX (CO2 cap {CORE_CAP / 1e6:.1f} Mt/yr) ===")
    data = load_michigan_data(co2_cap_tons=CORE_CAP)
    rows = []
    for i, (label, z, a) in enumerate(SCENARIOS, start=1):
        row, m, meta = solve_and_verify(data, label, z, DC_MW, a)
        rows.append(row)
        extract_hourly_dispatch(m, data, meta).to_csv(OUT_DIR / f"hourly_S{i}.csv", index=False)
    print(
        "Binding reserve-margin hour(s) ($/kW-yr): " + " | ".join(f"{r['Scenario']}: {r['PRM_Binding']}" for r in rows)
    )
    core = pd.DataFrame(rows)
    check_flex_dominance(dict(zip(core["Scenario"], core["Total_Cost_$M"])), "core")
    core.to_csv(OUT_DIR / "core_summary.csv", index=False)

    print("\n=== SOLVER CROSS-CHECK (GLPK vs HiGHS) ===")
    res = [cross_check(data, lab, z, a) for lab, z, a in (SCENARIOS[0], SCENARIOS[3])]
    ok = None if None in res else all(res)

    print("\n=== BASELINES ===")
    print(pd.DataFrame(base)[SHOW].to_string(index=False))
    print("\n=== CORE 2x2 SUMMARY (15 Mt) ===")
    print(core[SHOW].to_string(index=False))
    e_cols = [c for c in core.columns if c.startswith("E_") or c.endswith("_Dis_TWh")]
    print("\nAnnual energy (TWh):")
    print(core[["Scenario"] + e_cols].to_string(index=False))
    print(
        f"\nChecks 1-5 PASSED on all 6 runs; check 6 PASSED; HiGHS cross-check {'SKIPPED' if ok is None else ('MATCH' if ok else 'DIFF')}."
    )
    print("Saved: results/michigan/core_baselines.csv, core_summary.csv, hourly_S1..S4.csv")


if __name__ == "__main__":
    main()
