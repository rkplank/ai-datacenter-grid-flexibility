"""
Toy-system verification: runs the 2x2 experiment matrix on a ~1/10-scale two-zone test
system, applies the six automated checks, and cross-checks HiGHS against GLPK.

  S1: Status Quo          (Zone B Urban, alpha = 0%)
  S2: Temporal Flex       (Zone B Urban, alpha = 20%)
  S3: Spatial Siting      (Zone A Rural, alpha = 0%)
  S4: Joint Spatio-Temp   (Zone A Rural, alpha = 20%)

Usage:  python run_toy.py
Output: results/toy/toy_summary.csv
"""

from pathlib import Path

import pandas as pd
import pyomo.environ as pyo

from src import build_toy_data, solve_michigan_cem, verify_and_summarize
from src.model import DEFAULT_SOLVER

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "results" / "toy"

SCENARIOS = [
    ("S1_StatusQuo", "B", 0.00),
    ("S2_TempFlex", "B", 0.20),
    ("S3_SpatialA", "A", 0.00),
    ("S4_JointFlexA", "A", 0.20),
]
DC_MW = 300.0


def run_matrix(data, solver_name=DEFAULT_SOLVER):
    rows = []
    for label, z, alpha in SCENARIOS:
        model, meta = solve_michigan_cem(data, dc_zone=z, dc_mw=DC_MW, alpha=alpha, solver_name=solver_name)
        row = verify_and_summarize(model, data, meta, label)
        rows.append(row)
        print(
            f"[PASS] {label:<14} | Solver: {meta['solver']:<11} | "
            f"Cost: ${row['Total_Cost_$M']:>6.2f}M/yr | "
            f"New Wire: {row['New_Wire_MW']:>5.1f} MW | "
            f"Max |Resid|: {row['Max_Resid_MW']:.1e} MW"
        )
    df = pd.DataFrame(rows)

    # Check 6: Economic dominance ranking sanity check
    c = dict(zip(df["Scenario"], df["Total_Cost_$M"]))
    assert c["S2_TempFlex"] <= c["S1_StatusQuo"] + 1e-4, "Temporal flex should not raise cost!"
    assert c["S4_JointFlexA"] <= c["S3_SpatialA"] + 1e-4, "Temporal flex in Zone A should not raise cost!"
    assert c["S4_JointFlexA"] <= c["S1_StatusQuo"] + 1e-4, "Joint spatio-temporal should beat Status Quo!"
    return df


def _solve_with(data, z, alpha, solver_name):
    model, meta = solve_michigan_cem(data, dc_zone=z, dc_mw=DC_MW, alpha=alpha, solver_name=solver_name)
    if meta["solver"] != solver_name:
        raise RuntimeError(f"Requested {solver_name} but pick_solver fell back to {meta['solver']}")
    duals = {c.name: model.dual[c] for c in [model.c_prm, model.c_co2]}
    duals.update({model.c_balance[idx].name: model.dual[model.c_balance[idx]] for idx in model.c_balance})
    return pyo.value(model.obj), duals


def cross_check_solvers(data, labels=("S1_StatusQuo", "S4_JointFlexA"), solvers=("glpk", "appsi_highs")):
    """Confirm identical optimal cost and dual prices across two LP solvers."""
    print(f"\n=== SOLVER CROSS-CHECK: {solvers[0]} vs {solvers[1]} ===")
    lookup = {lab: (z, a) for lab, z, a in SCENARIOS}
    all_ok = True
    for label in labels:
        z, alpha = lookup[label]
        (obj0, du0), (obj1, du1) = (_solve_with(data, z, alpha, s) for s in solvers)
        obj_gap = abs(obj0 - obj1)
        sys_gap = max(abs(du0[k] - du1[k]) for k in ("c_prm", "c_co2"))

        # Hourly LMPs ($/MWh = balance dual / day weight) and annual-average zonal LMPs
        w = data["day_weights"]
        lmp = [{}, {}]
        for i, du in enumerate((du0, du1)):
            for zone in data["zones"]:
                for day in data["days"]:
                    for t in data["hours"]:
                        lmp[i][(zone, day, t)] = du[f"c_balance[{zone},{day},{t}]"] / w[day]
        hourly_diff = [k for k in lmp[0] if abs(lmp[0][k] - lmp[1][k]) > 1e-4]
        avg_gap = max(
            abs(sum(w[k[1]] * (lmp[0][k] - lmp[1][k]) for k in lmp[0] if k[0] == zone)) / (365.0 * 24.0)
            for zone in data["zones"]
        )

        ok = obj_gap / max(1.0, abs(obj0)) < 1e-7 and sys_gap < 1e-4 and avg_gap < 1e-4
        all_ok &= ok
        print(
            f"[{'MATCH' if ok else 'DIFF '}] {label:<14} | obj ${obj0:,.2f} vs ${obj1:,.2f} | "
            f"PRM dual {du0['c_prm']:,.2f} vs {du1['c_prm']:,.2f} | CO2 dual {du0['c_co2']:.4f} vs {du1['c_co2']:.4f} | "
            f"avg-LMP gap {avg_gap:.1e} $/MWh"
        )
        for k in hourly_diff:
            print(
                f"        degenerate hourly LMP {k}: {solvers[0]} {lmp[0][k]:.2f} vs {solvers[1]} {lmp[1][k]:.2f} $/MWh"
            )
    return all_ok


def main():
    data = build_toy_data()
    df = run_matrix(data, solver_name=DEFAULT_SOLVER)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_csv = OUT_DIR / "toy_summary.csv"
    df.to_csv(out_csv, index=False)

    pd.set_option("display.width", 250)
    print("\n=== 2x2 TOY MICHIGAN VERIFICATION SUMMARY ===")
    print(df.to_string(index=False))
    print("\nAll 6 verification checks PASSED.")
    print(f"Saved: {out_csv.relative_to(ROOT)}")

    if all(pyo.SolverFactory(s).available(exception_flag=False) for s in ("glpk", "appsi_highs")):
        cross_check_solvers(data)
    else:
        print("\n[SKIP] GLPK vs HiGHS cross-check: both solvers must be installed.")


if __name__ == "__main__":
    main()
