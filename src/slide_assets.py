"""Room-readable slide assets for the 3-minute Lightning Talk slide.

Reads the verified model outputs and writes three transparent 300-DPI PNGs to
results/michigan/slide_assets/ (results/michigan/figures/ is never touched):

  slide_fig1_savings.png    annual savings vs. S1 (core case)
  slide_fig2_breakeven.png  S2 vs. S3 savings across transmission costs
  slide_mi_map.png          stylized 2-zone Lower Peninsula map (no text)

Run:  python src/slide_assets.py
"""

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results" / "michigan"
OUT = RES / "slide_assets"

# ---- palette -----------------------------------------------------------------
TEAL, AMBER, NAVY, CORAL = "#0D9488", "#D97706", "#1B365D", "#DC2626"
SLATE, GRAY, GRID, SUBGRAY, BASE = "#0F172A", "#64748B", "#E2E8F0", "#475569", "#CBD5E1"
TEAL_FILL, NAVY_FILL = "#CCFBF1", "#DBEAFE"

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Calibri", "Arial", "DejaVu Sans"],
        "axes.edgecolor": GRAY,
        "axes.labelcolor": SLATE,
        "xtick.color": GRAY,
        "ytick.color": GRAY,
        "text.color": SLATE,
        "svg.fonttype": "none",
    }
)
SAVE = dict(dpi=300, transparent=True, facecolor="none", bbox_inches="tight", pad_inches=0.05)


def cost(df, scen):
    """Total cost ($M/yr) of one scenario in a single-case table."""
    return float(df.loc[df["Scenario"] == scen, "Total_Cost_$M"].iloc[0])


def col(df, scen, c):
    return float(df.loc[df["Scenario"] == scen, c].iloc[0])


def fit_to_canvas(fig, ax, pad=0.05):
    """Move the axes so every artist (incl. free text) sits inside the figure.

    Keeps the saved PNG at the requested figsize even with bbox_inches='tight'."""
    W, H = fig.get_size_inches()
    for _ in range(4):
        fig.canvas.draw()
        bb = fig.get_tightbbox(fig.canvas.get_renderer())  # inches
        pos = ax.get_position()
        x0 = pos.x0 + (pad - bb.x0) / W
        x1 = pos.x1 - (bb.x1 - (W - pad)) / W
        y0 = pos.y0 + (pad - bb.y0) / H
        y1 = pos.y1 - (bb.y1 - (H - pad)) / H
        ax.set_position([x0, y0, x1 - x0, y1 - y0])


# ==============================================================================
# Asset 1 — savings bars
# ==============================================================================
def fig_savings():
    core = pd.read_csv(RES / "core_summary.csv")
    s1 = cost(core, "S1_StatusQuo")
    sav = {s: s1 - cost(core, s) for s in ("S2_TempFlex", "S3_SpatialA", "S4_JointFlexA")}
    gas = col(core, "S2_TempFlex", "New_CC_MW") - col(core, "S1_StatusQuo", "New_CC_MW")
    wire = (col(core, "S3_SpatialA", "New_Wire_MW") - col(core, "S1_StatusQuo", "New_Wire_MW")) / 1000

    rows = [  # (label, value, colour, sub-label) — top to bottom
        ("Urban Flex (S2)", sav["S2_TempFlex"], AMBER, f" (−{abs(gas):.0f} MW Gas)"),
        ("Rural Siting (S3)", sav["S3_SpatialA"], TEAL, f" (−{abs(wire):.1f} GW Wire)"),
        ("Joint (S4)", sav["S4_JointFlexA"], NAVY, " (Site + Shift)"),
    ]
    print(f"[fig1] S1 total cost = ${s1:,.2f}M/yr")
    for lbl, v, _, sub in rows:
        print(f"[fig1] {lbl:<18} saves ${v:6.2f}M/yr{sub.replace(chr(0x2212), '-')}")

    fig, ax = plt.subplots(figsize=(7.10, 2.05))
    y = np.arange(len(rows))
    ax.barh(y, [r[1] for r in rows], height=0.58, color=[r[2] for r in rows], zorder=2)
    ax.set_yticks(y, [r[0] for r in rows], fontsize=15, fontweight="bold", color=SLATE)
    ax.invert_yaxis()
    ax.tick_params(axis="y", length=0, pad=8)
    ax.set_xticks([])
    for s in ("top", "right", "bottom", "left"):
        ax.spines[s].set_visible(False)
    ax.axvline(0, color=BASE, lw=1.5, zorder=3)
    ax.set_xlim(0, 228)
    ax.set_ylim(len(rows) - 0.45, -0.55)

    for yi, (_, v, _, sub) in zip(y, rows):
        t = ax.text(
            v + 3, yi, f"${v:.0f}M/yr", fontsize=17, fontweight="bold", color=SLATE, va="center_baseline", ha="left"
        )
        ax.annotate(sub, xy=(1, 0), xycoords=t, fontsize=13, color=SUBGRAY, va="bottom", ha="left")
    fit_to_canvas(fig, ax)
    return fig


# ==============================================================================
# Asset 2 — breakeven curves
# ==============================================================================
def fig_breakeven():
    tc = pd.read_csv(RES / "sens_trans_cost.csv")
    piv = tc.pivot_table(index="Trans_Cost_$/MWyr", columns="Scenario", values="Total_Cost_$M")
    x = piv.index.to_numpy() / 1000.0  # k$/MW-yr
    s2 = (piv["S1_StatusQuo"] - piv["S2_TempFlex"]).to_numpy()
    s3 = (piv["S1_StatusQuo"] - piv["S3_SpatialA"]).to_numpy()

    # Breakeven: model's own value (CSV) and the crossing of the plotted segments.
    be_csv = float(tc["Breakeven_S3_vs_S2_$/MWyr"].iloc[0]) / 1000.0
    d = s3 - s2
    i = int(np.where(np.diff(np.sign(d)) > 0)[0][0])
    be_lin = x[i] + (x[i + 1] - x[i]) * (-d[i]) / (d[i + 1] - d[i])
    be = be_csv
    be_y = float(np.interp(be, x, (s2 + s3) / 2))
    gap = s3[-1] - s2[-1]
    for xi, a, b in zip(x, s2, s3):
        print(f"[fig2] ${xi:5.0f}k  S2 saves {a:7.2f}  S3 saves {b:7.2f}  (S3-S2 {b - a:+7.2f}) $M/yr")
    print(f"[fig2] breakeven (CSV, model) = ${be_csv:.2f}k/MW-yr; crossing of linear segments = ${be_lin:.2f}k/MW-yr")
    print(f"[fig2] gap at ${x[-1]:.0f}k = ${gap:.2f}M/yr")

    fig, ax = plt.subplots(figsize=(7.10, 2.35))
    xf = np.linspace(x[0], x[-1], 600)
    s2f, s3f = np.interp(xf, x, s2), np.interp(xf, x, s3)
    ax.fill_between(xf, s2f, s3f, where=(xf >= be) & (s3f >= s2f), color=TEAL, alpha=0.10, lw=0, zorder=1)
    ax.plot(x, s3, color=TEAL, lw=3.5, marker="o", ms=6, zorder=3, solid_capstyle="round")
    ax.plot(x, s2, color=AMBER, lw=3.5, marker="s", ms=6, zorder=3, solid_capstyle="round")

    # breakeven pin + drop line + callout
    ax.plot([be, be], [0, be_y], color=CORAL, lw=1.6, ls=(0, (4, 3)), zorder=2)
    ax.plot(be, be_y, "o", color=CORAL, ms=10, mec="white", mew=1.8, zorder=5)
    ax.annotate(
        f"${be:.1f}k/MW-yr\nBreakeven",
        xy=(be, be_y),
        xytext=(40, 225),
        fontsize=14,
        fontweight="bold",
        color=CORAL,
        ha="left",
        va="center",
        linespacing=1.05,
        arrowprops=dict(
            arrowstyle="-|>",
            color=CORAL,
            lw=1.6,
            mutation_scale=14,
            shrinkA=2,
            shrinkB=7,
            connectionstyle="arc3,rad=0.25",
        ),
        zorder=6,
    )

    # end-of-line labels
    xe = x[-1]
    ax.text(xe - 2, s3[-1] + 16, "Rural Siting", fontsize=14, fontweight="bold", color=TEAL, ha="right", va="bottom")
    ax.text(xe - 2, s2[-1] - 14, "Urban Flex", fontsize=14, fontweight="bold", color=AMBER, ha="right", va="top")

    # gap bracket at the right edge
    xb = xe + 5
    ax.annotate(
        "",
        xy=(xb, s3[-1]),
        xytext=(xb, s2[-1]),
        arrowprops=dict(arrowstyle="<|-|>", color=SLATE, lw=1.6, mutation_scale=12, shrinkA=0, shrinkB=0),
    )
    ax.text(
        xb + 2.5,
        (s2[-1] + s3[-1]) / 2,
        f"+${gap:.0f}M/yr",
        fontsize=14,
        fontweight="bold",
        color=SLATE,
        ha="left",
        va="center",
    )

    # axes
    ax.set_xlim(20, 178)
    ax.set_ylim(0, 362)  # headroom for the "Rural Siting" label
    ax.set_xticks([25, 50, 100, 150], ["$25k", "$50k", "$100k", "$150k"], fontsize=13)
    ax.set_yticks([0, 100, 200, 300], ["$0", "$100M", "$200M", "$300M"], fontsize=13)
    ax.set_xlabel("Transmission Expansion Cost ($k/MW-yr)", fontsize=13, fontweight="bold")
    ax.set_ylabel("Savings vs. S1 ($M/yr)", fontsize=13, fontweight="bold")
    ax.grid(axis="y", color=GRID, lw=1.0, zorder=0)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRAY)
    ax.tick_params(axis="y", length=0)
    ax.tick_params(axis="x", length=4, color=GRAY)
    fit_to_canvas(fig, ax)
    return fig


# ==============================================================================
# Asset 3 — stylized 2-zone Lower Peninsula
# ==============================================================================
KX = np.cos(np.radians(43.8))  # equirectangular x-scale at mid-latitude


def proj(lon, lat):
    return np.asarray(lon) * KX, np.asarray(lat)


# Coastline, clockwise from the Indiana line at Lake Michigan to the Ohio line at Toledo.
COAST = [
    (-86.82, 41.76),
    (-86.62, 41.93),
    (-86.47, 42.12),
    (-86.28, 42.42),
    (-86.21, 42.77),
    (-86.23, 43.06),
    (-86.33, 43.25),
    (-86.45, 43.50),
    (-86.54, 43.66),
    (-86.46, 43.95),
    (-86.51, 44.07),
    (-86.34, 44.26),
    (-86.24, 44.62),
    (-86.26, 44.70),
    (-86.07, 44.90),
    (-85.78, 45.02),
    (-85.58, 45.20),
    (-85.60, 44.97),
    (-85.62, 44.78),
    (-85.47, 44.84),
    (-85.39, 45.00),
    (-85.30, 45.27),
    (-85.00, 45.37),
    (-85.05, 45.47),
    (-85.10, 45.63),
    (-84.98, 45.75),
    (-84.73, 45.78),
    (-84.47, 45.66),
    (-84.18, 45.61),
    (-83.83, 45.42),
    (-83.50, 45.33),
    (-83.40, 45.12),
    (-83.31, 44.95),
    (-83.30, 44.66),
    (-83.32, 44.42),
    (-83.46, 44.26),
    (-83.72, 44.07),
    (-83.87, 43.88),
    (-83.91, 43.66),
    (-83.70, 43.62),
    (-83.46, 43.73),
    (-83.32, 43.90),
    (-83.05, 44.04),
    (-82.75, 44.04),
    (-82.64, 43.90),
    (-82.56, 43.55),
    (-82.52, 43.26),
    (-82.43, 42.99),
    (-82.49, 42.72),
    (-82.62, 42.58),
    (-82.80, 42.62),
    (-82.90, 42.48),
    (-83.06, 42.32),
    (-83.15, 42.18),
    (-83.17, 42.04),
    (-83.36, 41.88),
    (-83.46, 41.73),
]
SOUTH = [(-84.81, 41.70)]  # Ohio/Indiana corner; straight borders join the coast ends


def chaikin(pts, n=4):
    """Corner-cutting smoothing of an open polyline (endpoints fixed)."""
    p = np.asarray(pts, float)
    for _ in range(n):
        q = 0.75 * p[:-1] + 0.25 * p[1:]
        r = 0.25 * p[:-1] + 0.75 * p[1:]
        mid = np.empty((2 * len(q), 2))
        mid[0::2], mid[1::2] = q, r
        p = np.vstack([p[0], mid, p[-1]])
    return p


# SE-8 county block (Genesee, Livingston, Washtenaw, Monroe, Oakland, Macomb, St. Clair,
# Wayne) — straight county lines, Lapeer notched out; extended past the coast for clipping.
ZONE_B_LINE = [
    (-83.77, 41.00),
    (-83.77, 42.07),
    (-84.13, 42.07),
    (-84.16, 42.78),
    (-83.93, 42.78),
    (-83.93, 43.22),
    (-83.46, 43.22),
    (-83.46, 42.89),
    (-82.99, 42.89),
    (-82.99, 43.20),
    (-81.50, 43.20),
]
ZONE_B_POLY = ZONE_B_LINE + [(-81.50, 41.00)]


def double_arrow(p0, p1, shaft, head_w, head_l):
    """Polygon of a double-headed arrow from p0 to p1 (projected coords)."""
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    u = (p1 - p0) / np.linalg.norm(p1 - p0)
    n = np.array([-u[1], u[0]])
    a, b = p0 + u * head_l, p1 - u * head_l
    return np.array(
        [
            p0,
            a + n * head_w,
            a + n * shaft,
            b + n * shaft,
            b + n * head_w,
            p1,
            b - n * head_w,
            b - n * shaft,
            a - n * shaft,
            a - n * head_w,
        ]
    )


def fig_map():
    coast = chaikin(COAST, 4)
    outline = np.vstack([coast, SOUTH])
    ox, oy = proj(outline[:, 0], outline[:, 1])
    xy = np.column_stack([ox, oy])
    bx, by = proj(*np.array(ZONE_B_POLY).T)
    lx, ly = proj(*np.array(ZONE_B_LINE).T)

    fig, ax = plt.subplots(figsize=(4.65, 3.60))
    ax.set_aspect("equal")
    ax.axis("off")

    mitten = Polygon(xy, closed=True, fc=TEAL_FILL, ec="none", zorder=1)
    ax.add_patch(mitten)
    zb_clip = Polygon(np.column_stack([bx, by]), closed=True, transform=ax.transData)

    zb = Polygon(xy, closed=True, fc=NAVY_FILL, ec="none", zorder=2)
    ax.add_patch(zb)
    zb.set_clip_path(zb_clip)

    # outlines: teal everywhere, navy over the SE block, plus the internal border
    ax.add_patch(Polygon(xy, closed=True, fc="none", ec=TEAL, lw=2.5, joinstyle="round", zorder=4))
    nav = Polygon(xy, closed=True, fc="none", ec=NAVY, lw=2.5, joinstyle="round", zorder=5)
    ax.add_patch(nav)
    nav.set_clip_path(zb_clip)
    (border,) = ax.plot(lx, ly, color=NAVY, lw=2.5, solid_joinstyle="miter", zorder=5)
    border.set_clip_path(Polygon(xy, closed=True, transform=ax.transData))

    # transmission corridor: translucent teal expansion band with dashed teal edges
    # (expandable capacity) around a solid navy bi-directional core arrow
    p0, p1 = np.array(proj(-84.90, 43.42)), np.array(proj(-83.60, 42.64))
    u = (p1 - p0) / np.linalg.norm(p1 - p0)
    nrm = np.array([-u[1], u[0]])
    ax.plot(*np.array([p0, p1]).T, color=TEAL, lw=26, alpha=0.18, solid_capstyle="round", zorder=6)
    for sgn in (1, -1):
        q0, q1 = p0 + u * 0.10 + sgn * nrm * 0.115, p1 - u * 0.10 + sgn * nrm * 0.115
        ax.plot(*np.array([q0, q1]).T, color=TEAL, lw=2.0, ls=(0, (3, 2.2)), dash_capstyle="round", zorder=7)
    core = double_arrow(p0 + u * 0.02, p1 - u * 0.02, shaft=0.05, head_w=0.135, head_l=0.19)
    ax.add_patch(Polygon(core, closed=True, fc=NAVY, ec="white", lw=1.2, joinstyle="miter", zorder=8))

    # location pins (no text)
    pins = [
        ((-83.00, 43.80), TEAL),
        ((-86.44, 43.89), TEAL),  # Thumb Wind, Ludington PSH
        ((-83.05, 42.36), NAVY),
        ((-83.74, 42.28), NAVY),
    ]  # Detroit, Ann Arbor
    for (lon, lat), c in pins:
        px, py = proj(lon, lat)
        ax.plot(px, py, "o", ms=9, color=c, mec="white", mew=1.8, zorder=9)

    pad = 0.12
    ax.set_xlim(ox.min() - pad, ox.max() + pad)
    ax.set_ylim(oy.min() - pad, oy.max() + pad)
    fig.subplots_adjust(0, 0, 1, 1)
    return fig


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn, bbox in (
        ("slide_fig1_savings.png", fig_savings, "tight"),
        ("slide_fig2_breakeven.png", fig_breakeven, "tight"),
        ("slide_mi_map.png", fig_map, None),
    ):
        fig = fn()
        kw = dict(SAVE)
        if bbox is None:  # map keeps its exact 4.65 x 3.60 in canvas
            kw.pop("bbox_inches"), kw.pop("pad_inches")
        fig.savefig(OUT / name, **kw)
        plt.close(fig)
        print(f"saved {OUT / name}")


if __name__ == "__main__":
    main()
