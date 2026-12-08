"""Print the headline findings quoted in README.md, computed directly from results/michigan/*.csv.

Every number in the README's "Key findings" and "Validation" sections comes from this script,
so they can be re-derived after any rerun. All quantities printed here are UNIQUE across
alternative LP optima (costs, builds, wire, dual prices, and differences of these); see
tests/unique_columns.py.

Usage:  python -m src.key_findings
"""

from pathlib import Path

import pandas as pd

RES = Path(__file__).resolve().parents[1] / "results" / "michigan"
S1, S2, S3, S4 = "S1_StatusQuo", "S2_TempFlex", "S3_SpatialA", "S4_JointFlexA"


def decompose(cost):
    """Savings vs. S1 for flexibility (S2), siting (S3) and joint (S4), plus the interaction."""
    flex, siting, joint = cost[S1] - cost[S2], cost[S1] - cost[S3], cost[S1] - cost[S4]
    return {"flex": flex, "siting": siting, "joint": joint, "interaction": joint - flex - siting}


def by_scenario(df, col="Total_Cost_$M"):
    return df.set_index("Scenario")[col]


def scenario_key(df):
    """Map sweep rows (e.g. 'S1_StatusQuo_cap15') to the base scenario label."""
    return df["Scenario"].str.extract(r"^(S\d_[A-Za-z]+)")[0]


def main():
    core = pd.read_csv(RES / "core_summary.csv")
    base = pd.read_csv(RES / "core_baselines.csv")
    c = by_scenario(core)
    dec = decompose(c)
    row = core.set_index("Scenario")
    dc_mw = float(row.loc[S1, "DC_MW"])
    shift_mw = float(row.loc[S2, "Alpha_%"]) / 100 * dc_mw

    print("== Core 2x2, 15 Mt CO2 cap ==")
    for s in (S1, S2, S3, S4):
        print(
            f"  {s:<14} cost ${c[s]:,.2f}M/yr | wire {row.loc[s, 'New_Wire_MW']:,.1f} MW | "
            f"wind A {row.loc[s, 'New_Wind_A_MW']:,.0f} | solar {row.loc[s, 'New_Solar_A_MW'] + row.loc[s, 'New_Solar_B_MW']:,.1f} | "
            f"CC {row.loc[s, 'New_CC_MW']:,.1f} MW | CO2 price ${row.loc[s, 'CO2_Price_$/t']:.2f}/t | "
            f"PRM ${row.loc[s, 'PRM_Sys_$/kWyr']:.2f}/kW-yr | LMP A/B {row.loc[s, 'Avg_LMP_A']:.2f}/{row.loc[s, 'Avg_LMP_B']:.2f}"
        )
    print(
        f"  savings vs S1: flex ${dec['flex']:.2f}M | siting ${dec['siting']:.2f}M | joint ${dec['joint']:.2f}M | "
        f"interaction ${dec['interaction']:+.2f}M"
    )
    flex_b, flex_a = dec["flex"], c[S3] - c[S4]
    print(
        f"  per MW moved: flex ${flex_a / shift_mw * 1e3:,.1f}k-${flex_b / shift_mw * 1e3:,.1f}k/MW-yr "
        f"({shift_mw:.0f} MW shifted) vs siting ${dec['siting'] / dc_mw * 1e3:,.1f}k/MW-yr ({dc_mw:.0f} MW moved); "
        f"ratio {flex_a / shift_mw / (dec['siting'] / dc_mw):.2f}x-{flex_b / shift_mw / (dec['siting'] / dc_mw):.2f}x"
    )
    print(
        f"  Gas CC avoided by flex (S1-S2): {row.loc[S1, 'New_CC_MW'] - row.loc[S2, 'New_CC_MW']:.1f} MW; "
        f"wire avoided by siting (S1-S3): {row.loc[S1, 'New_Wire_MW'] - row.loc[S3, 'New_Wire_MW']:.1f} MW"
    )
    spread = row.loc[S1, "Avg_LMP_B"] - row.loc[S1, "Avg_LMP_A"]
    print(f"  S1 LMP spread B-A ${spread:.2f}/MWh x 8,760 h = ${spread * 8760 / 1e3:.1f}k/MW-yr (wire cost $50k/MW-yr)")
    print(f"  binding reserve hour: {', '.join(sorted(set(core['PRM_Binding'].astype(str))))}")
    b = by_scenario(base)
    print(
        f"  uncapped baselines: B0 ${b['B0_NoDC_Uncapped']:,.2f}M ({base.set_index('Scenario').loc['B0_NoDC_Uncapped', 'CO2_Mt']:.2f} Mt), "
        f"B1 ${b['B1_DC2000B_Uncapped']:,.2f}M ({base.set_index('Scenario').loc['B1_DC2000B_Uncapped', 'CO2_Mt']:.2f} Mt)"
    )

    tc = pd.read_csv(RES / "sens_trans_cost.csv")
    be = float(tc["Breakeven_S3_vs_S2_$/MWyr"].dropna().iloc[0])
    print("\n== Wire-cost sweep ==")
    print(f"  S3 (rigid rural) = S2 (flexible urban) breakeven: ${be / 1e3:.2f}k/MW-yr")
    for tcost, g in tc.groupby("Trans_Cost_$/MWyr"):
        k = g.assign(S=scenario_key(g)).set_index("S")["Total_Cost_$M"]
        print(f"  wire ${tcost / 1e3:>5.0f}k/MW-yr: S2 - S3 = ${k[S2] - k[S3]:+.2f}M/yr")

    co2 = pd.read_csv(RES / "sens_co2_cap.csv")
    print("\n== CO2-cap sweep ==")
    for cap, g in co2.groupby("CO2_Cap_Mt", dropna=False):
        k = g.assign(S=scenario_key(g)).set_index("S")
        d = decompose(k["Total_Cost_$M"])
        print(
            f"  cap {cap if str(cap) == 'Uncapped' else f'{float(cap):g} Mt'}: flex ${d['flex']:.2f}M | siting ${d['siting']:.2f}M | "
            f"joint ${d['joint']:.2f}M | interaction ${d['interaction']:+.2f}M | "
            f"CO2 price ${k['CO2_Price_$/t'].min():.0f}-${k['CO2_Price_$/t'].max():.0f}/t | "
            f"batteries {(k['New_Batt_A_MW'] + k['New_Batt_B_MW']).min():,.0f}-{(k['New_Batt_A_MW'] + k['New_Batt_B_MW']).max():,.0f} MW"
        )

    bt = pd.read_csv(RES / "sens_batt_deep_decarb.csv")
    print("\n== Battery ITC / deep decarbonization ==")
    for case, g in bt.groupby("Case", sort=False):
        k = g.assign(S=scenario_key(g)).set_index("S")
        d = decompose(k["Total_Cost_$M"])
        batt = k["New_Batt_Total_MW"]
        print(
            f"  {case}: joint ${d['joint']:.2f}M | interaction ${d['interaction']:+.2f}M | "
            f"batteries {batt.min():,.0f}-{batt.max():,.0f} MW | CO2 price ${k['CO2_Price_$/t'].min():,.0f}-${k['CO2_Price_$/t'].max():,.0f}/t | "
            f"battery MW displaced by flex: B {batt[S1] - batt[S2]:,.0f}, A {batt[S3] - batt[S4]:,.0f}"
        )

    al = pd.read_csv(RES / "sens_alpha.csv")
    print("\n== Flexibility (alpha) sweep ==")
    for _, r in al[al["Alpha_%"] > 0].iterrows():
        print(f"  zone {r['DC_Zone']} alpha {r['Alpha_%']:.0f}%: saving ${r['Saving_vs_alpha0_$M']:.2f}M/yr")

    dc = pd.read_csv(RES / "sens_dc_scale.csv")
    print("\n== Campus-size sweep ==")
    for mw, g in dc.groupby("DC_MW"):
        d = decompose(g.assign(S=scenario_key(g)).set_index("S")["Total_Cost_$M"])
        print(f"  {mw:,.0f} MW: flex ${d['flex']:.2f}M | siting ${d['siting']:.2f}M | joint ${d['joint']:.2f}M")

    print("\n== Validation ==")
    for name, key in (("prm_hours", "PRM_Hours"), ("rep_days", "Rep_Days"), ("zone_split", "Zone_Split")):
        v = pd.read_csv(RES / f"validation_{name}.csv")
        for val, g in v.groupby(key, sort=False):
            k = g.set_index("Scenario")
            print(
                f"  {name} {val}: S1 ${k.loc[S1, 'Total_Cost_$M']:,.2f}M | flex ${k.loc[S2, 'Flex_Saving_$M']:.2f}M | "
                f"siting ${k.loc[S3, 'Siting_Saving_$M']:.2f}M | joint ${k.loc[S4, 'Joint_Saving_$M']:.2f}M | "
                f"interaction ${k.loc[S4, 'Interaction_$M']:+.2f}M"
            )
    fy = pd.read_csv(RES / "validation_full_year.csv")
    print(fy.drop(columns=["Solve_s"]).to_string(index=False))


if __name__ == "__main__":
    main()
