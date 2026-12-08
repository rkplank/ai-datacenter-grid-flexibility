"""Inspect the raw input files in data/raw/.

Run:  python src/inspect_raw.py
"""

from pathlib import Path

import pandas as pd

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 30)


def hdr(t):
    print("\n" + "=" * 90 + f"\n{t}\n" + "=" * 90)


def list_files():
    hdr("FILES IN data/raw/")
    for p in sorted(RAW.iterdir()):
        if p.is_file():
            print(f"{p.name:40s} {p.stat().st_size / 1e6:10.3f} MB")


def inspect_needs():
    hdr("EPA NEEDS v6 (needs_v6.xlsx)")
    xl = pd.ExcelFile(RAW / "needs_v6.xlsx")
    print("Sheets:", xl.sheet_names)
    for sheet in ("NEEDS_Active", "NEEDS_Retiredby2028"):
        df = pd.read_excel(xl, sheet)
        if sheet == "NEEDS_Active":
            print(f"\nColumns ({len(df.columns)}):", list(df.columns))
        mi = df[df["Region Name"] == "MIS_LMI"].copy()
        print(
            f"\n--- {sheet}: {len(df):,} units total; MIS_LMI units = {len(mi):,}, "
            f"capacity = {mi['Capacity (MW)'].sum():,.1f} MW"
        )
        if mi.empty:
            continue
        print("\nMW by PlantType:")
        print(
            mi.groupby("PlantType")["Capacity (MW)"]
            .agg(["count", "sum"])
            .sort_values("sum", ascending=False)
            .round(1)
            .to_string()
        )
        print("\nMW by Modeled Fuels (NEEDS has no 'FuelType' column):")
        print(
            mi.groupby("Modeled Fuels", dropna=False)["Capacity (MW)"]
            .agg(["count", "sum"])
            .sort_values("sum", ascending=False)
            .round(1)
            .to_string()
        )
        print("\nState(s):", mi["State Name"].value_counts().to_dict())
        print("Unique counties:", mi["County"].nunique(), "| unique FIPS5:", mi["FIPS5"].nunique())
        ry = mi["Retirement Year"]
        print(f"Retirement Year dtype={ry.dtype}; NaN={ry.isna().sum()}; value counts (top 15):")
        print(ry.value_counts(dropna=False).sort_index().tail(15).to_string())


def inspect_miso():
    hdr("EIA-930 MISO Zones 2 & 7 (MISO-0027.csv)")
    df = pd.read_csv(RAW / "MISO-0027.csv")
    print("Columns:", list(df.columns))
    print(df.head(3).to_string())
    ts = pd.to_datetime(df["date_time"])
    print(f"Timestamp tz-aware: {ts.dt.tz is not None}; range {ts.min()} -> {ts.max()}; rows {len(df):,}")
    print("Category counts:", df["category"].value_counts().to_dict())
    df.index = ts
    y = df.loc["2023", "cleaned demand (MW)"]
    full = pd.date_range("2023-01-01 00:00", "2023-12-31 23:00", freq="h")
    print(
        f"\n2023: rows={len(y)}, expected 8760, missing hours={len(full.difference(y.index))}, "
        f"duplicate stamps={y.index.duplicated().sum()}, NaN={y.isna().sum()}"
    )
    print(
        f"2023 cleaned demand: min={y.min():,.0f} MW  mean={y.mean():,.0f} MW  "
        f"peak={y.max():,.0f} MW (at {y.idxmax()})  total={y.sum() / 1e6:.2f} TWh"
    )
    # Timezone check: daily minimum in UTC would fall ~08-10h; local ~03-05h
    print(
        "Hour-of-day of mean minimum load (2023):",
        y.groupby(y.index.hour).mean().idxmin(),
        "| of mean peak:",
        y.groupby(y.index.hour).mean().idxmax(),
    )
    return y


ATB_SPECS = {
    # label: (technology, techdetail list)
    "Land-Based Wind": ("LandbasedWind", ["Class4", "Class5", "Class6"]),
    "Utility PV": ("UtilityPV", ["Class5", "Class6", "Class7"]),
    "NG Combined Cycle": (
        "NaturalGas_FE",
        [
            "NG 2-on-1 Combined Cycle (F-Frame)",
            "NG 2-on-1 Combined Cycle (H-Frame)",
            "NG 1-on-1 Combined Cycle (H-Frame)",
        ],
    ),
    "NG Combustion Turbine": ("NaturalGas_FE", ["NG Combustion Turbine (F-Frame)"]),
    "Battery 4hr": ("Utility-Scale Battery Storage", ["4Hr Battery Storage"]),
}
ATB_PARAMS = ["CAPEX", "Fixed O&M", "Variable O&M", "FCR", "CRF", "Heat Rate", "CF"]


def inspect_atb(crp=30, case="Market"):
    hdr(f"NREL ATB 2024 (ATBe.csv): 2030, Moderate, {case}, CRP={crp} yr")
    atb_file = RAW / "ATBe_subset.csv" if (RAW / "ATBe_subset.csv").exists() else RAW / "ATBe.csv"
    a = pd.read_csv(atb_file, index_col=0, low_memory=False)
    print("Columns:", list(a.columns), "| rows:", f"{len(a):,}")
    a = a[
        (a["core_metric_variable"].astype(str) == "2030")
        & (a["scenario"] == "Moderate")
        & (a["core_metric_case"] == case)
        & (a["crpyears"] == crp)
        & (a["core_metric_parameter"].isin(ATB_PARAMS))
    ]
    out = []
    for label, (tech, details) in ATB_SPECS.items():
        s = a[(a["technology"] == tech) & (a["techdetail"].isin(details))]
        if tech in ("LandbasedWind", "UtilityPV"):
            # keep the no-tax-credit rows only (tax_credit_case NaN), see report
            s = s[s["tax_credit_case"].isna()] if s["tax_credit_case"].isna().any() else s
        piv = s.pivot_table(
            index=["techdetail", "techdetail2"],
            columns="core_metric_parameter",
            values="value",
            aggfunc="first",
            dropna=False,
        )
        piv = piv.dropna(how="all")
        piv.insert(0, "group", label)
        out.append(piv)
    res = pd.concat(out)
    cols = ["group"] + [c for c in ATB_PARAMS if c in res.columns]
    print(
        "\nUnits (ATB 2024 convention, 2022$): CAPEX $/kW, Fixed O&M $/kW-yr, "
        "Variable O&M $/MWh, Heat Rate MMBtu/MWh, FCR/CRF fraction"
    )
    print(res[cols].round(4).to_string())
    return res


if __name__ == "__main__":
    list_files()
    inspect_needs()
    inspect_miso()
    inspect_atb()
