"""
Validation runs for the Michigan model:
  1. Reserve-margin hour set: 48 extreme-day hours vs all 720 modeled hours (core S1-S4)
  2. Representative-day convergence: 10 / 20 / 30 days (2 extreme + 8 / 18 / 28 medoids), S1-S4
  3. Full-year (8,760-h) fixed-build dispatch of the S1 and S4 builds under the 15 Mt cap:
     unserved energy, CO2, corridor congestion, and realized hourly reserve margin
  4. Zone demand split robustness: 47% A / 53% B (population share) vs 40/60, S1-S4

Usage:  python run_validation.py [--only prm,days,year,split]
Output: results/michigan/validation_*.csv
"""

import argparse
import time
from pathlib import Path

import pandas as pd
import pyomo.environ as pyo

from run_michigan import DC_MW, SCENARIOS, SOLVER, solve_and_verify
from src import solve_michigan_cem
from src.data_pipeline import load_michigan_data
from src.verify import reserve_margins

OUT = Path(__file__).resolve().parent / "results" / "michigan"
KEEP = [
    "Scenario",
    "Total_Cost_$M",
    "New_Wire_MW",
    "New_Wind_A_MW",
    "New_Solar_A_MW",
    "New_Solar_B_MW",
    "New_CC_MW",
    "New_CT_MW",
    "New_Batt_A_MW",
    "New_Batt_B_MW",
    "CO2_Price_$/t",
    "PRM_Sys_$/kWyr",
    "Min_RM_%",
    "Min_RM_Hour",
    "PRM_Binding",
]


def block(data, **tags):
    rows = []
    for lab, z, a in SCENARIOS:
        r = solve_and_verify(data, lab, z, DC_MW, a, quiet=True)[0]
        rows.append({**tags, **{k: r[k] for k in KEEP}})
    c = {r["Scenario"]: r["Total_Cost_$M"] for r in rows}
    for r in rows:
        r.update(
            {
                "Flex_Saving_$M": round(c["S1_StatusQuo"] - c["S2_TempFlex"], 2),
                "Siting_Saving_$M": round(c["S1_StatusQuo"] - c["S3_SpatialA"], 2),
                "Joint_Saving_$M": round(c["S1_StatusQuo"] - c["S4_JointFlexA"], 2),
            }
        )
        r["Interaction_$M"] = round(r["Joint_Saving_$M"] - r["Flex_Saving_$M"] - r["Siting_Saving_$M"], 2)
    return rows


def val_prm():
    rows = []
    for mode in ("extreme", "all"):
        rows += block(load_michigan_data(prm_hours=mode), PRM_Hours=mode)
    return pd.DataFrame(rows)


def val_days():
    rows = []
    for k in (8, 18, 28):
        rows += block(load_michigan_data(n_clusters=k), Rep_Days=k + 2)
    return pd.DataFrame(rows)


def val_split():
    rows = block(load_michigan_data(), Zone_Split="40/60")
    rows += block(load_michigan_data(zone_split={"A": 0.47, "B": 0.53}), Zone_Split="47/53")
    return pd.DataFrame(rows)


def val_year():
    data = load_michigan_data()
    rows = []
    for lab, z, a in (SCENARIOS[0], SCENARIOS[3]):
        m, meta = solve_michigan_cem(data, z, DC_MW, a, SOLVER)
        builds = {
            "b_gen": {n: pyo.value(m.b_gen[n]) for n in m.N},
            "b_stor": {s: pyo.value(m.b_stor[s]) for s in m.S},
            "b_trans": pyo.value(m.b_trans),
        }
        data["day_weights"]
        op_rep = (
            pyo.value(m.obj)
            - sum(data["cand_gens"][n]["inv_cost"] * builds["b_gen"][n] for n in m.N)
            - sum(data["cand_stor"][s]["inv_cost"] * builds["b_stor"][s] for s in m.S)
            - data["trans_inv_cost"] * builds["b_trans"]
        )

        fy = load_michigan_data(full_year=True, prm_hours="none")
        fy["fixed_builds"] = builds
        t0 = time.time()
        mf, mmeta = solve_michigan_cem(fy, z, DC_MW, a, SOLVER)
        v = pyo.value
        nse = sum(v(mf.nse[zz, d, t]) for zz in mf.Z for d in mf.D for t in mf.T)
        co2 = sum(fy["exist_gens"][g]["er"] * v(mf.p_exist[g, d, t]) for g in mf.G for d in mf.D for t in mf.T) + sum(
            fy["cand_gens"][n]["er"] * v(mf.p_cand[n, d, t]) for n in mf.N for d in mf.D for t in mf.T
        )
        cap = fy["trans_exist_mw"] + builds["b_trans"]
        cong = sum(1 for d in mf.D for t in mf.T if max(v(mf.f_pos[d, t]), v(mf.f_neg[d, t])) >= cap - 1e-3)
        # Realized reserve margin with nominal (unshifted) DC load: conservative, since the
        # dispatch-only run has no capacity incentive to shift load away from tight hours
        for d in mf.D:
            for t in mf.T:
                mf.dc_shift[z, d, t].value = 0.0
        rms = reserve_margins(mf, fy, mmeta)
        below = [k for k, r in rms.items() if r < 0.15 - 1e-6]
        kmin = min(rms, key=rms.get)
        # Same check if a flexible campus curtails its full alpha share in those shortfall hours
        for d, t in below:
            mf.dc_shift[z, d, t].value = -a * DC_MW
        rms_flex = reserve_margins(mf, fy, mmeta)
        op_fy = (
            v(mf.obj)
            - sum(fy["cand_gens"][n]["inv_cost"] * builds["b_gen"][n] for n in mf.N)
            - sum(fy["cand_stor"][s]["inv_cost"] * builds["b_stor"][s] for s in mf.S)
            - fy["trans_inv_cost"] * builds["b_trans"]
        )
        dmin = int(kmin[0][1:]) - 1
        rows.append(
            {
                "Scenario": lab,
                "NSE_MWh": round(nse, 3),
                "CO2_Mt": round(co2 / 1e6, 3),
                "CO2_Price_$/t": round(-mf.dual[mf.c_co2], 2),
                "OpCost_RepDays_$M": round(op_rep / 1e6, 1),
                "OpCost_8760_$M": round(op_fy / 1e6, 1),
                "OpCost_Diff_%": round(100 * (op_fy / op_rep - 1), 2),
                "Corridor_Congested_h": cong,
                "Min_RM_%": round(100 * rms[kmin], 2),
                "Min_RM_Date": str((pd.Timestamp("2023-01-01") + pd.Timedelta(days=dmin)).date()),
                "Min_RM_Hour": kmin[1],
                "Hours_Below_15%": len(below),
                "Shortfall_Dates": "; ".join(
                    sorted(
                        {
                            str((pd.Timestamp("2023-01-01") + pd.Timedelta(days=int(d[1:]) - 1)).date()) + f" h{t}"
                            for d, t in below
                        }
                    )
                ),
                "Min_RM_if_Curtailed_%": round(100 * min(rms_flex.values()), 2),
                "Solve_s": round(time.time() - t0, 1),
            }
        )
        print(rows[-1])
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="prm,days,year,split")
    which = set(ap.parse_args().only.split(","))
    pd.set_option("display.width", 320)
    pd.set_option("display.max_columns", 40)
    for key, fn, name in (
        ("prm", val_prm, "validation_prm_hours.csv"),
        ("days", val_days, "validation_rep_days.csv"),
        ("split", val_split, "validation_zone_split.csv"),
        ("year", val_year, "validation_full_year.csv"),
    ):
        if key in which:
            t0 = time.time()
            df = fn()
            df.to_csv(OUT / name, index=False)
            print(f"\n=== {name} ({time.time() - t0:.0f}s) ===")
            print(df.to_string(index=False))


if __name__ == "__main__":
    main()
