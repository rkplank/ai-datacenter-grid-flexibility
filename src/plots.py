"""
Publication figures (300 DPI PNG) for the project report.

Reads only verified outputs in results/michigan/ and writes results/michigan/figures/:
  fig1_core_2x2.png             core 15 Mt savings vs S1 + new capacity by technology
  fig2_peak_day_dispatch.png    Jul 28 binding reserve-margin day operations, S1 vs S4
  fig3_wire_breakeven_co2.png   wire-cost sweep with S3/S2 breakeven + savings decomposition vs CO2 cap
  fig4_flex_scale_storage.png   flexibility / DC-scale savings + Sensitivity 5 battery displacement

Style: Times New Roman (matches a 12-pt TNR report), Okabe-Ito colorblind-safe palette,
one y-scale per axes (paired measures get stacked sub-panels on a shared x), recessive grid.

Usage:  python -m src.plots
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results" / "michigan"
FIG = RES / "figures"

# Okabe-Ito
OI = {
    "black": "#000000",
    "orange": "#E69F00",
    "sky": "#56B4E9",
    "green": "#009E73",
    "yellow": "#F0E442",
    "blue": "#0072B2",
    "vermillion": "#D55E00",
    "purple": "#CC79A7",
    "grey": "#8C8C8C",
}
SCEN = ["S1_StatusQuo", "S2_TempFlex", "S3_SpatialA", "S4_JointFlexA"]
SCEN_LBL = {
    "S1_StatusQuo": "S1 Urban rigid",
    "S2_TempFlex": "S2 Urban flex",
    "S3_SpatialA": "S3 Rural rigid",
    "S4_JointFlexA": "S4 Rural flex",
}
SCEN_SHORT = {"S1_StatusQuo": "S1", "S2_TempFlex": "S2", "S3_SpatialA": "S3", "S4_JointFlexA": "S4"}
SCEN_COLOR = {
    "S1_StatusQuo": OI["grey"],
    "S2_TempFlex": OI["orange"],
    "S3_SpatialA": OI["sky"],
    "S4_JointFlexA": OI["blue"],
}
SCEN_MARK = {"S1_StatusQuo": "o", "S2_TempFlex": "s", "S3_SpatialA": "^", "S4_JointFlexA": "D"}
FULL_W = 6.5  # inches: text width of a 1-inch-margin letter page


def style():
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Times New Roman", "Liberation Serif", "Times", "DejaVu Serif"],
            "mathtext.fontset": "stix",
            "font.size": 9,
            "axes.titlesize": 10,
            "axes.labelsize": 9,
            "xtick.labelsize": 8,
            "ytick.labelsize": 8,
            "legend.fontsize": 8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.edgecolor": "#444444",
            "axes.linewidth": 0.6,
            "xtick.color": "#444444",
            "ytick.color": "#444444",
            "xtick.major.width": 0.6,
            "ytick.major.width": 0.6,
            "axes.grid": True,
            "axes.grid.axis": "y",
            "grid.color": "#E3E3E3",
            "grid.linewidth": 0.5,
            "axes.axisbelow": True,
            "legend.frameon": False,
            "lines.linewidth": 1.6,
            "savefig.dpi": 300,
            "savefig.bbox": "tight",
            "savefig.pad_inches": 0.04,
        }
    )


def _panel(ax, letter):
    """Prefix the axes title with a bold panel letter, left-aligned (never overlaps the title)."""
    t = ax.get_title().replace("$", r"\$")  # literal dollars must not open mathtext
    ax.set_title("")
    ax.set_title(rf"$\bf{{({letter})}}$ {t}".rstrip(), loc="left", fontsize=ax.title.get_fontsize())


def _save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    out = FIG / name
    fig.savefig(out)
    plt.close(fig)
    return out


def _bar_label(ax, rects, fmt, pad=2, **kw):
    for r in rects:
        h = r.get_height()
        ax.annotate(
            fmt(h),
            (r.get_x() + r.get_width() / 2, h),
            xytext=(0, pad if h >= 0 else -pad),
            textcoords="offset points",
            ha="center",
            va="bottom" if h >= 0 else "top",
            **kw,
        )


# ----------------------------------------------------------------------------- Fig 1
def fig1():
    core = pd.read_csv(RES / "core_summary.csv").set_index("Scenario").loc[SCEN]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(FULL_W, 2.9), gridspec_kw={"width_ratios": [1, 1.7]})

    s1 = core.loc["S1_StatusQuo", "Total_Cost_$M"]
    others = SCEN[1:]
    sav = [s1 - core.loc[s, "Total_Cost_$M"] for s in others]
    bars = a1.bar(range(3), sav, width=0.6, color=[SCEN_COLOR[s] for s in others], edgecolor="white", linewidth=1.0)
    _bar_label(a1, bars, lambda v: f"${v:,.1f}M")
    a1.set_xticks(range(3), ["S2\nUrban flex", "S3\nRural siting", "S4\nJoint"])
    a1.set_ylabel("Annual savings vs. S1 ($M/yr)")
    a1.set_ylim(0, max(sav) * 1.18)
    a1.set_title(f"Savings vs. S1 (${s1 / 1e3:,.2f}B/yr)")
    _panel(a1, "a")

    techs = [
        ("New_Wind_A_MW", "Wind (A)", OI["blue"]),
        ("New_Solar_A_MW", "Solar (A)", OI["orange"]),
        ("New_Solar_B_MW", "Solar (B)", OI["yellow"]),
        ("New_CC_MW", "Gas CC", OI["vermillion"]),
        ("New_CT_MW", "Gas CT", OI["purple"]),
        ("New_Wire_MW", "New wire A→B", OI["black"]),
    ]
    batt = core["New_Batt_A_MW"] + core["New_Batt_B_MW"]
    core = core.assign(New_Batt_MW=batt)
    if batt.max() > 0:
        techs.insert(5, ("New_Batt_MW", "Battery (4 h)", OI["green"]))
    techs = [t for t in techs if core[t[0]].max() > 0]
    n = len(techs)
    w = 0.8 / n
    x = np.arange(len(SCEN))
    for i, (col, lbl, c) in enumerate(techs):
        a2.bar(
            x + (i - (n - 1) / 2) * w,
            core[col] / 1e3,
            width=w * 0.92,
            color=c,
            label=lbl,
            edgecolor="white",
            linewidth=0.4,
        )
    a2.set_xticks(x, [SCEN_LBL[s].replace(" ", "\n", 1) for s in SCEN])
    a2.set_ylabel("New capacity built (GW)")
    a2.set_title("Capacity expansion by technology (15 Mt cap)")
    a2.legend(ncol=n, loc="upper center", bbox_to_anchor=(0.5, -0.2), handlelength=1.0, columnspacing=0.9)
    _panel(a2, "b")
    fig.tight_layout(w_pad=2.0)
    return _save(fig, "fig1_core_2x2.png")


# ----------------------------------------------------------------------------- Fig 2
GEN_GROUPS = [  # (label, color, column suffixes after "{zone}_gen_")
    ("Nuclear", OI["purple"], ["Nuclear"]),
    ("Coal / steam", OI["grey"], ["Coal", "OG_Steam"]),
    ("Hydro / bio", OI["green"], ["Hydro_Bio"]),
    ("Gas", OI["vermillion"], ["Gas_CC", "Gas_CT", "New_CC", "New_CT"]),
    ("Wind", OI["blue"], ["Exist_Wind", "New_Wind"]),
    ("Solar", OI["yellow"], ["Exist_Solar", "New_Solar"]),
]


def _day(df, day):
    return df[df["day"] == day].sort_values("hour").reset_index(drop=True)


def _sum_cols(df, cols):
    cols = [c for c in cols if c in df.columns]
    return df[cols].sum(axis=1) if cols else pd.Series(0.0, index=df.index)


def fig2(day="PeakNet_0728", net_hour=20):
    h = {s: _day(pd.read_csv(RES / f"hourly_S{i}.csv"), day) for i, s in ((1, "S1_StatusQuo"), (4, "S4_JointFlexA"))}
    fig, axes = plt.subplots(
        3,
        2,
        figsize=(FULL_W, 5.4),
        sharex=True,
        sharey="row",
        gridspec_kw={"height_ratios": [2.3, 1.0, 1.0], "hspace": 0.3, "wspace": 0.08},
    )
    hrs = h["S1_StatusQuo"]["hour"].to_numpy()

    for j, (s, d) in enumerate(h.items()):
        a = axes[0, j]
        stack = []
        for lbl, c, sfx in GEN_GROUPS:
            stack.append((lbl, c, _sum_cols(d, [f"{z}_gen_{x}_MW" for z in ("A", "B") for x in sfx]) / 1e3))
        dis = _sum_cols(d, [c for c in d.columns if c.endswith("_discharge_MW")])
        chg = _sum_cols(d, [c for c in d.columns if c.endswith("_charge_MW")])
        stack.append(("Ludington / storage net discharge", OI["sky"], (dis - chg).clip(lower=0) / 1e3))
        a.stackplot(
            hrs,
            *[v for _, _, v in stack],
            colors=[c for _, c, _ in stack],
            labels=[l for l, _, _ in stack],
            step=None,
            edgecolor="white",
            linewidth=0.4,
        )
        a.fill_between(
            hrs,
            0,
            -((chg - dis).clip(lower=0)) / 1e3,
            color=OI["sky"],
            alpha=0.5,
            linewidth=0,
            label="Storage net charging",
        )
        load = (d["A_base_demand_MW"] + d["B_base_demand_MW"] + d["A_dc_load_MW"] + d["B_dc_load_MW"]) / 1e3
        a.plot(hrs, load, color="black", lw=1.4, label="Total demand (incl. DC)")
        a.axhline(0, color="#444444", lw=0.5)
        a.set_title(f"{SCEN_LBL[s]} — DC in Zone {'B' if j == 0 else 'A'}", fontsize=9.5)
        if j == 0:
            a.set_ylabel("System supply (GW)")

        a = axes[1, j]
        a.plot(hrs, d["flow_A_to_B_MW"] / 1e3, color=OI["blue"], label="Flow A→B")
        a.plot(hrs, d["wire_cap_MW"] / 1e3, color="black", ls="--", lw=1.0, label="Corridor limit")
        cong = np.isclose(d["flow_A_to_B_MW"], d["wire_cap_MW"], atol=1.0)
        if cong.any():
            a.fill_between(
                hrs,
                0,
                d["flow_A_to_B_MW"] / 1e3,
                where=cong,
                color=OI["blue"],
                alpha=0.15,
                linewidth=0,
                label="Congested hour",
            )
        cap_gw = d["wire_cap_MW"].iloc[0] / 1e3
        a.set_ylim(0, cap_gw * 1.25 if j == 0 else axes[1, 0].get_ylim()[1])
        a.text(1.4, cap_gw + 0.15, f"{cap_gw:.2f} GW limit", ha="left", va="bottom", fontsize=7.2, color="#333333")
        if j == 0:
            a.set_ylabel("Corridor (GW)")

        a = axes[2, j]
        z = "B" if j == 0 else "A"
        a.axhline(d[f"{z}_dc_nominal_MW"].iloc[0], color="black", ls="--", lw=1.0, label="Nominal 2,000 MW")
        a.plot(hrs, d[f"{z}_dc_load_MW"], color=OI["vermillion"], marker="o", ms=2.8, label="Actual DC load")
        if j == 0:
            a.set_ylabel("AI DC load (MW)")
        nom = d[f"{z}_dc_nominal_MW"].iloc[0]
        shave = nom - d.loc[d["hour"] == net_hour, f"{z}_dc_load_MW"].iloc[0]
        a.set_ylim(nom * 0.625, nom * 1.29)  # 1,250-2,580 MW for the 2 GW core case
        if shave > 1:
            # contiguous run of hours at the full shave that contains the net-peak hour
            full = dict(zip(d["hour"], d[f"{z}_dc_load_MW"] <= nom - shave + 1))
            lo = hi = net_hour
            while full.get(lo - 1, False):
                lo -= 1
            while full.get(hi + 1, False):
                hi += 1
            wrap = ""
            if hi == 24 and full.get(1, False):
                k = 1
                while full.get(k + 1, False):
                    k += 1
                wrap = f" and h1–h{k}"
            a.text(
                12,
                nom * 0.72,
                f"−{shave:,.0f} MW, h{lo}–h{hi}{wrap}",
                ha="center",
                va="center",
                fontsize=7.2,
                color="#333333",
            )

        a.set_xlabel("Hour of day (EST, hour-ending)")
        a.set_xticks([1, 6, 12, 18, net_hour, 24])
        a.set_xlim(1, 24)
    for a in axes.flat:
        a.axvline(net_hour, color="#999999", lw=0.6, ls=":", zorder=0)
    axes[0, 0].text(
        net_hour - 0.3,
        axes[0, 0].get_ylim()[1],
        f"h{net_hour} binding\nreserve hour",
        ha="right",
        va="top",
        fontsize=7,
        color="#555555",
    )
    for r, (l0, l1) in enumerate((("a", "b"), ("c", "d"), ("e", "f"))):
        _panel(axes[r, 0], l0)
        _panel(axes[r, 1], l1)
    # one legend per row, placed to the right
    for r in range(3):
        hnd, lab = axes[r, 0].get_legend_handles_labels()
        axes[r, 1].legend(hnd, lab, loc="center left", bbox_to_anchor=(1.02, 0.5), handlelength=1.4)
    fig.suptitle("Binding reserve-margin day (Jul 28, 2023 weather, 2030 system, 15 Mt cap)", y=0.95, fontsize=10)
    return _save(fig, "fig2_peak_day_dispatch.png")


# ----------------------------------------------------------------------------- Fig 3
def fig3():
    tr = pd.read_csv(RES / "sens_trans_cost.csv")
    co = pd.read_csv(RES / "sens_co2_cap.csv")
    bt = pd.read_csv(RES / "sens_batt_deep_decarb.csv")
    be = float(tr["Breakeven_S3_vs_S2_$/MWyr"].iloc[0])

    fig = plt.figure(figsize=(FULL_W, 3.4))
    gs = fig.add_gridspec(2, 2, width_ratios=[1, 1.15], height_ratios=[1.15, 1], hspace=0.45, wspace=0.42)
    a1 = fig.add_subplot(gs[:, 0])
    for s in SCEN:
        d = tr[tr["Scenario"] == s].sort_values("Trans_Cost_$/MWyr")
        a1.plot(
            d["Trans_Cost_$/MWyr"] / 1e3,
            d["Total_Cost_$M"] / 1e3,
            color=SCEN_COLOR[s],
            marker=SCEN_MARK[s],
            ms=4,
            label=SCEN_LBL[s],
        )
    a1.axvline(be / 1e3, color="black", ls="--", lw=0.9)
    yl = a1.get_ylim()
    a1.annotate(
        f"S3 = S2 breakeven\n${be / 1e3:,.1f}k/MW-yr",
        (be / 1e3, yl[1]),
        xytext=(6, -4),
        textcoords="offset points",
        ha="left",
        va="top",
        fontsize=7.5,
    )
    a1.set_xlabel("Corridor expansion cost ($k/MW-yr)")
    a1.set_ylabel("Total system cost ($B/yr)")
    a1.set_xticks([25, 50, 100, 150])
    a1.set_title("Wire-cost sensitivity (15 Mt cap)")
    a1.legend(loc="lower right", handlelength=1.6)
    _panel(a1, "a")

    rows = []
    for cap in ["Uncapped", "20.0", "15.0", "11.5"]:
        d = co[co["CO2_Cap_Mt"].astype(str) == cap].set_index("Scenario")
        rows.append(("No cap" if cap == "Uncapped" else f"{float(cap):g} Mt", d))
    d5 = bt[bt["CO2_Cap_Mt"] == 5.0].set_index("Scenario")
    rows.append(("5 Mt\n+ ITC", d5))
    labels = [r[0] for r in rows]
    sav = [r[1].loc["S1_StatusQuo", "Total_Cost_$M"] - r[1].loc["S4_JointFlexA", "Total_Cost_$M"] for r in rows]
    p1 = [r[1].loc["S1_StatusQuo", "CO2_Price_$/t"] for r in rows]
    p4 = [r[1].loc["S4_JointFlexA", "CO2_Price_$/t"] for r in rows]
    x = np.arange(len(rows))

    a2 = fig.add_subplot(gs[0, 1])
    flex = [r[1].loc["S1_StatusQuo", "Total_Cost_$M"] - r[1].loc["S2_TempFlex", "Total_Cost_$M"] for r in rows]
    site = [r[1].loc["S1_StatusQuo", "Total_Cost_$M"] - r[1].loc["S3_SpatialA", "Total_Cost_$M"] for r in rows]
    inter = [j - f - si for j, f, si in zip(sav, flex, site)]
    for k, (lbl, vals, c) in enumerate(
        (("Flex (S1−S2)", flex, OI["orange"]), ("Siting (S1−S3)", site, OI["sky"]), ("Joint (S1−S4)", sav, OI["blue"]))
    ):
        a2.bar(x + (k - 1) * 0.26, vals, width=0.24, color=c, label=lbl, edgecolor="white", linewidth=0.4)
    top = max(sav)
    for xi, j, it in zip(x, sav, inter):
        a2.annotate(
            f"{it:+,.0f}".replace("-", "−"),
            (xi + 0.26, j),
            xytext=(0, 2),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=6.8,
            color="#333333",
        )
    a2.set_ylim(0, top * 1.38)
    a2.set_ylabel("Savings vs. S1\n($M/yr)")
    a2.set_title("Savings by lever vs. CO₂ cap (labels: interaction)")
    a2.legend(loc="upper left", ncol=3, fontsize=6.5, handlelength=0.9, columnspacing=0.6)
    a2.tick_params(labelbottom=False)
    _panel(a2, "b")

    a3 = fig.add_subplot(gs[1, 1], sharex=a2)
    a3.plot(x, p1, color=SCEN_COLOR["S1_StatusQuo"], marker="o", ms=4, label="S1")
    a3.plot(x, p4, color=SCEN_COLOR["S4_JointFlexA"], marker="D", ms=3.5, ls="--", label="S4")
    a3.set_yscale("symlog", linthresh=100)
    a3.set_ylim(-5, 3000)
    a3.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    for xi, v in zip(x, p1):
        a3.annotate(f"${v:,.0f}", (xi, v), xytext=(0, 5), textcoords="offset points", ha="center", fontsize=7)
    a3.set_ylabel("CO₂ price\n($/t)")
    a3.set_title("CO₂ shadow price", fontsize=9)
    _panel(a3, "c")
    a3.set_xticks(x, labels)
    a3.legend(loc="upper left", ncol=2, handlelength=1.6)
    return _save(fig, "fig3_wire_breakeven_co2.png")


# ----------------------------------------------------------------------------- Fig 4
def fig4():
    al = pd.read_csv(RES / "sens_alpha.csv")
    dc = pd.read_csv(RES / "sens_dc_scale.csv")
    bt = pd.read_csv(RES / "sens_batt_deep_decarb.csv")

    fig = plt.figure(figsize=(FULL_W, 3.3))
    gs = fig.add_gridspec(2, 2, width_ratios=[1, 1.15], height_ratios=[1.35, 1], hspace=0.85, wspace=0.3)
    a1 = fig.add_subplot(gs[0, 0])
    for z, c, mk, lbl in (
        ("B", OI["orange"], "s", "DC in Zone B (urban)"),
        ("A", OI["blue"], "D", "DC in Zone A (rural)"),
    ):
        d = al[al["DC_Zone"] == z].sort_values("Alpha_%")
        a1.plot(d["Alpha_%"], d["Saving_vs_alpha0_$M"], color=c, marker=mk, ms=4, label=lbl)
        last = d.iloc[-1]
        a1.annotate(
            f"${last['Saving_vs_alpha0_$M']:,.1f}M",
            (last["Alpha_%"], last["Saving_vs_alpha0_$M"]),
            xytext=(4, 4 if z == "B" else -4),
            textcoords="offset points",
            va="center",
            fontsize=7.5,
        )
    a1.set_xlabel("Temporal flexibility α (% of DC load shiftable)", labelpad=1)
    a1.set_ylabel("Savings vs. α = 0\n($M/yr)")
    a1.set_xticks([0, 10, 20, 30])
    a1.set_xlim(-1.5, 36)
    a1.set_title("Flexibility value (2 GW DC, 15 Mt)")
    a1.set_ylim(-3, al["Saving_vs_alpha0_$M"].max() * 1.45)
    a1.legend(loc="upper left", handlelength=1.4, fontsize=7.5)
    _panel(a1, "a")

    a2 = fig.add_subplot(gs[1, 0])
    piv = dc.pivot_table(index="DC_MW", columns="Scenario", values="Total_Cost_$M")
    comps = [
        ("S1 − S2 (flex)", piv["S1_StatusQuo"] - piv["S2_TempFlex"], OI["orange"]),
        ("S1 − S3 (siting)", piv["S1_StatusQuo"] - piv["S3_SpatialA"], OI["sky"]),
        ("S1 − S4 (joint)", piv["S1_StatusQuo"] - piv["S4_JointFlexA"], OI["blue"]),
    ]
    xx = np.arange(len(piv.index))
    for i, (lbl, v, c) in enumerate(comps):
        a2.bar(xx + (i - 1) * 0.26, v, width=0.24, color=c, label=lbl, edgecolor="white", linewidth=0.4)
    a2.set_xticks(xx, [f"{mw / 1e3:g} GW" for mw in piv.index])
    a2.set_xlabel("AI data center size", labelpad=1)
    a2.set_title("Scale (α = 20%, 15 Mt)")
    a2.set_ylabel("Savings vs. S1\n($M/yr)")
    a2.legend(loc="upper left", fontsize=7, handlelength=1.0, ncol=1)
    a2.set_ylim(0, (piv["S1_StatusQuo"] - piv["S4_JointFlexA"]).max() * 1.15)
    _panel(a2, "b")

    a3 = fig.add_subplot(gs[:, 1])
    d = bt[bt["CO2_Cap_Mt"] == 5.0].set_index("Scenario").loc[SCEN]
    batt = (d["New_Batt_A_MW"] + d["New_Batt_B_MW"]) / 1e3
    wire = d["New_Wire_MW"] / 1e3
    x = np.arange(len(SCEN))
    b1 = a3.bar(x - 0.19, batt, width=0.36, color=OI["green"], label="New 4-h battery", edgecolor="white")
    b2 = a3.bar(x + 0.19, wire, width=0.36, color=OI["black"], label="New wire A→B", edgecolor="white")
    _bar_label(a3, b1, lambda v: f"{v:.1f}", fontsize=7.5)
    _bar_label(a3, b2, lambda v: f"{v:.1f}", fontsize=7.5)
    for base, flex in ((0, 1), (2, 3)):
        dlt = (batt.iloc[flex] - batt.iloc[base]) * 1e3
        a3.annotate(
            f"{dlt:+,.0f} MW\nvs. {SCEN_SHORT[SCEN[base]]}".replace("-", "−"),
            xy=(x[flex] - 0.19, batt.iloc[flex] + 2.4),
            ha="center",
            va="bottom",
            fontsize=7,
            color="#333333",
        )
    a3.set_xticks(x, [SCEN_LBL[s].replace(" ", "\n", 1) for s in SCEN])
    a3.set_ylabel("New capacity (GW)")
    a3.set_ylim(0, batt.max() * 1.3)
    a3.set_title("Deep decarb: 5 Mt cap + 30% battery ITC")
    a3.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)
    _panel(a3, "c")
    return _save(fig, "fig4_flex_scale_storage.png")


def main():
    style()
    for f in (fig1, fig2, fig3, fig4):
        print("saved", f().relative_to(ROOT))


if __name__ == "__main__":
    main()
