"""
Real-data pipeline: 2030 Michigan (MISO LRZ 7) two-zone CEM inputs.

  raw (data/raw/)                         processed (data/processed/)
  needs_v6.xlsx  -> existing fleet         exist_gens_mi.csv, exist_stor_mi.csv
  ATBe_subset.csv -> candidate costs      cand_gens_mi.csv, cand_stor_mi.csv
  MISO-0027.csv  -> 2023 hourly demand  \\
  nsrdb_2023_*   -> solar CF (pvlib)     >  hourly_2023_mi.csv (8,760 h, naive EST)
  wtk_2023_*     -> wind CF (power curve)/  rep_days_mi.csv, rep_day_weights.csv

All hourly series use hour-beginning, naive EST (UTC-5, no DST), 2023-01-01 00:00 to
2023-12-31 23:00. load_michigan_data() turns the processed CSVs into the same `data` dict
schema as toy_data.build_toy_data(), plus "exist_stor".

Usage:  python -m src.data_pipeline       (rebuilds data/processed/ and prints diagnostics)
"""

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"


def atb_path():
    """ATB 2024 electricity CSV: the committed subset (2030, Moderate, the four candidate
    technologies) if present, otherwise the full ATBe.csv (download: python src/fetch_atb.py)."""
    subset = RAW / "ATBe_subset.csv"
    return subset if subset.exists() else RAW / "ATBe.csv"


ZONES = ["A", "B"]  # A = Rural Renewable Hub (Thumb/outstate), B = Urban SE Michigan
SITES = {"A": (43.80, -83.00), "B": (42.28, -83.74)}
ZONE_B_COUNTIES = {"wayne", "oakland", "macomb", "washtenaw", "monroe", "st clair", "livingston", "genesee"}
YEAR = 2023
MODEL_YEAR = 2030

# --- Demand -----------------------------------------------------------------------------
LRZ7_SCALE = 0.68  # MISO LRZ 2+7 (EIA-930 "MISO-0027") -> Michigan LRZ 7
ZONE_SPLIT = {"A": 0.40, "B": 0.60}
UTC_TO_EST_HOURS = -5

# --- Fuel / emissions (2030 ReEDS / AEO assumptions) ------------------------------------
GAS_PRICE, GAS_CO2 = 3.75, 0.05306  # $/MMBtu, tCO2/MMBtu
COAL_PRICE, COAL_CO2 = 2.00, 0.09552
NUC_FUEL, NUC_VOM = 0.70, 4.0  # $/MMBtu, $/MWh
HYDRO_BIO_MC = 5.0  # $/MWh, 0 tCO2 (biogenic / hydro)

# TechGroup -> (fuel $/MMBtu, tCO2/MMBtu, VOM $/MWh, FOR, is_vre)
TECH_PARAMS = {
    "Nuclear": (NUC_FUEL, 0.0, NUC_VOM, 0.04, False),
    "Coal": (COAL_PRICE, COAL_CO2, 2.5, 0.05, False),
    "Gas_CC": (GAS_PRICE, GAS_CO2, 2.5, 0.05, False),
    "Gas_CT": (GAS_PRICE, GAS_CO2, 6.0, 0.05, False),
    "OG_Steam": (GAS_PRICE, GAS_CO2, 6.0, 0.05, False),
    "Hydro_Bio": (0.0, 0.0, HYDRO_BIO_MC, 0.05, False),
    "Exist_Wind": (0.0, 0.0, 0.0, 0.0, True),
    "Exist_Solar": (0.0, 0.0, 0.0, 0.0, True),
}
PLANT_TO_TECH = {
    "Nuclear": "Nuclear",
    "Coal Steam": "Coal",
    "Combined Cycle": "Gas_CC",
    "Fossil Waste": "Gas_CC",  # Dearborn Industrial Generation: gas/BFG cogeneration
    "Combustion Turbine": "Gas_CT",
    "O/G Steam": "OG_Steam",
    "Hydro": "Hydro_Bio",
    "Biomass": "Hydro_Bio",
    "Landfill Gas": "Hydro_Bio",
    "Municipal Solid Waste": "Hydro_Bio",
    "Non-Fossil Waste": "Hydro_Bio",
    "Onshore Wind": "Exist_Wind",
    "Solar PV": "Exist_Solar",
    # "Pumped Storage" -> exist_stor; "Energy Storage" (1.3 MW) dropped
}
HYDRO_BIO_AVAIL = 0.50  # max hourly output as share of nameplate (run-of-river hydro, biogas)
AVAIL = {"Hydro_Bio": HYDRO_BIO_AVAIL}
PSH = {"duration_hr": 8.0, "rte": 0.80, "cap_credit": 0.95}  # NREL ReEDS pumped hydro

# --- Candidate technologies (ATB 2024, 2030, Moderate, Market, 2022$) --------------------
WACC = 0.0536
LIFE_GEN, LIFE_BATT = 30, 15
URBAN_SOLAR_PREMIUM = 1.10
MAX_BUILD_MW = {"New_Wind_A": 10_000.0}  # land / interconnection limit (MW); others unbounded
CAND_FOR = 0.05
ATB_CANDS = {
    # key: (technology, techdetail, techdetail2 or None)
    "Wind": ("LandbasedWind", "Class5", "Wind Turbine Technology 1"),
    "Solar": ("UtilityPV", "Class6", "Tracking PV"),
    "CC": ("NaturalGas_FE", "NG 2-on-1 Combined Cycle (F-Frame)", None),
    "CT": ("NaturalGas_FE", "NG Combustion Turbine (F-Frame)", None),
    "Batt": ("Utility-Scale Battery Storage", "4Hr Battery Storage", None),
}
BATT = {"duration_hr": 4.0, "rte": 0.85, "cap_credit": 0.90}

# --- Weather -> CF --------------------------------------------------------------------
PV_ILR, PV_GAMMA, PV_GCR, PV_MAX_ANGLE, PV_ETA_INV = 1.3, -0.0035, 0.35, 60.0, 0.96
# IEC Class III low-wind Midwest turbine: rated 10 m/s, 8% wake/availability loss (max CF 0.92)
WT_CUT_IN, WT_RATED, WT_CUT_OUT, WT_LOSS = 3.0, 10.0, 25.0, 0.08

# --- Representative days --------------------------------------------------------------
N_CLUSTERS = 28  # 2 extreme + 28 medoids = 30 days (converged: see run_validation.py)
# EIA SEDS Table F53: Michigan 2024 wind capacity factor 30.0% (2023 was a weaker wind year).
# The single-site Huron Co. profile gives the existing 3.7 GW fleet ~40%, so its hourly CF is
# scaled down to this target. New Class III turbines keep the unscaled profile (ATB 2024
# Class 5 2030 Moderate CF = 46%, so ~40% is already conservative for new builds).
EXIST_WIND_CF_TARGET = 0.30
CLUSTER_FEATURES = ["Dem_A", "Dem_B", "Wind_A", "Solar_A", "Solar_B"]
SCALED_SERIES = ["Dem_A", "Dem_B", "Wind_A", "Wind_B", "Solar_A", "Solar_B"]


def crf(r, n):
    return r * (1 + r) ** n / ((1 + r) ** n - 1)


# ======================================================================================
# 1. Existing fleet (EPA NEEDS v6)
# ======================================================================================
def _norm_county(c):
    return " ".join(str(c).lower().replace(".", "").split())


def build_existing_fleet():
    df = pd.read_excel(RAW / "needs_v6.xlsx", sheet_name="NEEDS_Active")
    mi = df[(df["Region Name"] == "MIS_LMI") & (df["State Name"] == "Michigan")].copy()
    retired = mi[mi["Retirement Year"] <= MODEL_YEAR]
    mi = mi[mi["Retirement Year"] > MODEL_YEAR]
    mi["Zone"] = np.where(mi["County"].map(_norm_county).isin(ZONE_B_COUNTIES), "B", "A")

    # Existing storage (Ludington PSH) kept separate with fixed power capacity
    psh = mi[mi["PlantType"] == "Pumped Storage"]
    exist_stor = (
        psh.groupby("Zone")["Capacity (MW)"]
        .sum()
        .reset_index()
        .rename(columns={"Zone": "zone", "Capacity (MW)": "cap_mw"})
    )
    exist_stor.insert(0, "name", "Exist_PSH_" + exist_stor["zone"])
    for k, v in PSH.items():
        exist_stor[k] = v

    dropped = mi[~mi["PlantType"].isin(list(PLANT_TO_TECH) + ["Pumped Storage"])]
    gens = mi[mi["PlantType"].isin(PLANT_TO_TECH)].copy()
    gens["tech"] = gens["PlantType"].map(PLANT_TO_TECH)
    gens["hr_x_mw"] = gens["Heat Rate (Btu/kWh)"] / 1000.0 * gens["Capacity (MW)"]

    agg = (
        gens.groupby(["Zone", "tech"])
        .agg(
            cap_mw=("Capacity (MW)", "sum"),
            hr_x_mw=("hr_x_mw", "sum"),
            n_units=("Capacity (MW)", "size"),
            n_plants=("ORIS Plant Code", "nunique"),
        )
        .reset_index()
    )
    agg["heat_rate"] = agg["hr_x_mw"] / agg["cap_mw"]  # capacity-weighted MMBtu/MWh
    rows = []
    for _, r in agg.iterrows():
        fuel, co2, vom, for_rate, is_vre = TECH_PARAMS[r["tech"]]
        hr = r["heat_rate"] if fuel > 0 else 0.0
        vre_kind = {"Exist_Wind": "Wind", "Exist_Solar": "Solar"}.get(r["tech"])
        rows.append(
            {
                "name": f"{r['tech']}_{r['Zone']}",
                "zone": r["Zone"],
                "tech": r["tech"],
                "is_vre": is_vre,
                "cap_mw": round(r["cap_mw"], 3),
                "n_units": r["n_units"],
                "n_plants": r["n_plants"],
                "heat_rate": round(hr, 4),
                "fuel_price": fuel,
                "vom": vom,
                "mc": round(hr * fuel + vom, 4),
                "er": round(hr * co2, 5),
                "for_rate": for_rate,
                "avail": AVAIL.get(r["tech"], 1.0),
                "cf_profile": f"{vre_kind}_{r['Zone']}" if vre_kind else "",
            }
        )
    exist = pd.DataFrame(rows).sort_values(["zone", "tech"]).reset_index(drop=True)
    info = {"retired": retired, "dropped": dropped, "n_units": len(mi)}
    return exist, exist_stor, info


# ======================================================================================
# 2. Candidate technologies (NREL ATB 2024)
# ======================================================================================
def _atb_values(atb, tech, detail, detail2):
    s = atb[
        (atb["technology"] == tech)
        & (atb["techdetail"] == detail)
        & (atb["core_metric_variable"].astype(str) == str(MODEL_YEAR))
        & (atb["scenario"] == "Moderate")
        & (atb["core_metric_case"] == "Market")
        & (atb["crpyears"].astype(str) == "30")
    ]
    if detail2 is not None:
        s = s[s["techdetail2"] == detail2]
    vals = s.groupby("core_metric_parameter")["value"].first()
    return {k: float(vals[k]) if k in vals else 0.0 for k in ("CAPEX", "Fixed O&M", "Variable O&M", "Heat Rate")}


def build_candidates():
    atb = pd.read_csv(
        atb_path(),
        index_col=0,
        low_memory=False,
        usecols=lambda c: (
            c
            in {
                "",
                "Unnamed: 0",
                "core_metric_parameter",
                "core_metric_case",
                "crpyears",
                "technology",
                "techdetail",
                "techdetail2",
                "scenario",
                "core_metric_variable",
                "value",
            }
        ),
    )
    crf_gen, crf_batt = crf(WACC, LIFE_GEN), crf(WACC, LIFE_BATT)
    v = {k: _atb_values(atb, *spec) for k, spec in ATB_CANDS.items()}

    def gen_row(name, zone, tech, capex_mult=1.0):
        a = v[tech]
        is_vre = tech in ("Wind", "Solar")
        hr = 0.0 if is_vre else a["Heat Rate"]
        return {
            "name": name,
            "zone": zone,
            "tech": tech,
            "is_vre": is_vre,
            "capex_kw": round(a["CAPEX"] * capex_mult, 3),
            "fom_kw_yr": round(a["Fixed O&M"], 3),
            "crf": round(crf_gen, 6),
            "inv_cost": round(a["CAPEX"] * capex_mult * 1000 * crf_gen + a["Fixed O&M"] * 1000, 2),
            "heat_rate": hr,
            "vom": a["Variable O&M"],
            "op_cost": round(hr * GAS_PRICE + a["Variable O&M"], 4),
            "er": round(hr * GAS_CO2, 5),
            "for_rate": 0.0 if is_vre else CAND_FOR,
            "cf_profile": f"{tech}_{zone}" if is_vre else "",
            "max_build_mw": MAX_BUILD_MW.get(name, np.nan),
        }

    cand = pd.DataFrame(
        [
            gen_row("New_Wind_A", "A", "Wind"),
            gen_row("New_Solar_A", "A", "Solar"),
            gen_row("New_Solar_B", "B", "Solar", URBAN_SOLAR_PREMIUM),
            gen_row("New_CC_A", "A", "CC"),
            gen_row("New_CC_B", "B", "CC"),
            gen_row("New_CT_A", "A", "CT"),
            gen_row("New_CT_B", "B", "CT"),
        ]
    )
    b = v["Batt"]
    stor = pd.DataFrame(
        [
            {
                "name": f"New_Batt_{z}",
                "zone": z,
                "capex_kw": round(b["CAPEX"], 3),
                "fom_kw_yr": round(b["Fixed O&M"], 3),
                "crf": round(crf_batt, 6),
                "inv_cost": round(b["CAPEX"] * 1000 * crf_batt + b["Fixed O&M"] * 1000, 2),
                **BATT,
            }
            for z in ZONES
        ]
    )
    return cand, stor


# ======================================================================================
# 3. Hourly 2023 demand, solar CF, wind CF (naive EST, hour-beginning)
# ======================================================================================
EST_INDEX = pd.date_range(f"{YEAR}-01-01 00:00", f"{YEAR}-12-31 23:00", freq="h")


def load_demand():
    d = pd.read_csv(RAW / "MISO-0027.csv", parse_dates=["date_time"])
    d.index = d["date_time"] + pd.Timedelta(hours=UTC_TO_EST_HOURS)  # UTC -> EST
    y = d.loc[EST_INDEX[0] : EST_INDEX[-1], "cleaned demand (MW)"].astype(float)
    assert len(y) == 8760 and y.index.equals(EST_INDEX) and not y.isna().any(), "Demand slice not 8,760 clean hours"
    lrz7 = y * LRZ7_SCALE
    return pd.DataFrame({f"Dem_{z}": lrz7 * ZONE_SPLIT[z] for z in ZONES}), y


def solar_cf(zone):
    """Single-axis tracking PV AC capacity factor (per MW_ac) from NSRDB PSM4, pvlib PVWatts."""
    import pvlib

    lat, lon = SITES[zone]
    w = pd.read_csv(RAW / f"nsrdb_{YEAR}_zone{zone}.csv", index_col=0)
    w.index = pd.to_datetime(w.index)  # tz-aware :30 timestamps (UTC-05:00)
    times = w.index
    sp = pvlib.solarposition.get_solarposition(
        times, lat, lon, pressure=w["pressure"] * 100.0, temperature=w["temp_air"]
    )
    trk = pvlib.tracking.singleaxis(
        sp["apparent_zenith"],
        sp["azimuth"],
        axis_tilt=0,
        axis_azimuth=180,
        max_angle=PV_MAX_ANGLE,
        backtrack=True,
        gcr=PV_GCR,
    )
    tilt = trk["surface_tilt"].fillna(0.0)
    azim = trk["surface_azimuth"].fillna(180.0)
    aoi = pvlib.irradiance.aoi(tilt, azim, sp["apparent_zenith"], sp["azimuth"])
    poa = pvlib.irradiance.get_total_irradiance(
        tilt,
        azim,
        sp["apparent_zenith"],
        sp["azimuth"],
        w["dni"],
        w["ghi"],
        w["dhi"],
        dni_extra=pvlib.irradiance.get_extra_radiation(times),
        albedo=w["albedo"],
        model="haydavies",
    )
    poa = poa.fillna(0.0)
    iam = pvlib.iam.physical(aoi).fillna(0.0)
    eff = (poa["poa_direct"] * iam + poa["poa_diffuse"]).clip(lower=0.0)
    tp = pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"]["open_rack_glass_polymer"]
    tcell = pvlib.temperature.sapm_cell(poa["poa_global"], w["temp_air"], w["wind_speed"], **tp)
    pdc = pvlib.pvsystem.pvwatts_dc(eff, tcell, pdc0=PV_ILR, gamma_pdc=PV_GAMMA)
    pdc = pdc * (1.0 - pvlib.pvsystem.pvwatts_losses() / 100.0)
    pac = pvlib.inverter.pvwatts(pdc, pdc0=1.0 / PV_ETA_INV, eta_inv_nom=PV_ETA_INV)  # AC limit = 1.0
    cf = pd.Series(np.clip(np.nan_to_num(pac.to_numpy()), 0.0, 1.0), index=times)
    # :30 timestamps -> hour-beginning naive EST (00:00-23:00)
    cf.index = times.floor("h").tz_localize(None)
    assert cf.index.equals(EST_INDEX)
    return cf, w["ghi"].to_numpy()


def wind_power_curve(v):
    v = np.asarray(v, dtype=float)
    ramp = (v**3 - WT_CUT_IN**3) / (WT_RATED**3 - WT_CUT_IN**3)
    p = np.where((v >= WT_CUT_IN) & (v < WT_RATED), ramp, 0.0)
    p = np.where((v >= WT_RATED) & (v < WT_CUT_OUT), 1.0, p)
    return np.clip(p * (1.0 - WT_LOSS), 0.0, 1.0)


def wind_cf(zone):
    lines = (RAW / f"wtk_{YEAR}_zone{zone}.csv").read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("Year"))
    from io import StringIO

    w = pd.read_csv(StringIO("\n".join(lines[start:])))
    idx = pd.to_datetime(w[["Year", "Month", "Day", "Hour", "Minute"]])
    ws = w[[c for c in w.columns if "100m" in c][0]].to_numpy()
    s = pd.Series(wind_power_curve(ws), index=idx)
    assert s.index.equals(EST_INDEX)
    return s, ws


def build_hourly():
    dem, miso_raw = load_demand()
    h = dem.copy()
    stats = {}
    for z in ZONES:
        h[f"Wind_{z}"], ws = wind_cf(z)
        h[f"Solar_{z}"], ghi = solar_cf(z)
        stats[z] = {"ghi": ghi, "ws100": ws}
    h.index.name = "time_est"
    return h, miso_raw, stats


# ======================================================================================
# 4. Representative days (Nahmmacher et al. 2016)
# ======================================================================================
def _daily(h, col):
    return h[col].to_numpy().reshape(365, 24)


def select_rep_days(h, exist, n_clusters=N_CLUSTERS):
    from sklearn.cluster import AgglomerativeClustering

    dates = pd.Index(sorted(set(h.index.normalize())))
    assert len(dates) == 365
    total = _daily(h, "Dem_A") + _daily(h, "Dem_B")
    vre = np.zeros_like(total)
    for _, g in exist[exist["is_vre"]].iterrows():
        vre += g["cap_mw"] * _daily(h, g["cf_profile"])
    net = total - vre

    peak_day = int(np.argmax(total.max(axis=1)))
    net_order = np.argsort(-net.max(axis=1))
    net_day = int(next(d for d in net_order if d != peak_day))
    extremes = [(peak_day, "PeakDem"), (net_day, "PeakNet")]

    rest = np.array([d for d in range(365) if d not in (peak_day, net_day)])
    feats = []
    for c in CLUSTER_FEATURES:
        x = _daily(h, c)
        lo, hi = x.min(), x.max()
        feats.append((x - lo) / (hi - lo))
    X = np.hstack(feats)[rest]
    labels = AgglomerativeClustering(n_clusters=n_clusters, linkage="ward").fit_predict(X)

    reps = [(d, name, 1.0) for d, name in extremes]
    clusters = []
    for k in range(n_clusters):
        members = np.where(labels == k)[0]
        Xm = X[members]
        dist = np.sqrt(((Xm[:, None, :] - Xm[None, :, :]) ** 2).sum(-1)).sum(1)
        clusters.append((int(rest[members[np.argmin(dist)]]), float(len(members))))
    clusters.sort(key=lambda c: c[0])
    reps += [(d, f"C{i + 1}", wgt) for i, (d, wgt) in enumerate(clusters)]

    weights = pd.DataFrame(
        [
            {
                "day": f"{name}_{dates[d]:%m%d}",
                "date": f"{dates[d]:%Y-%m-%d}",
                "type": "extreme" if name.startswith("Peak") else "cluster",
                "weight": wgt,
            }
            for d, name, wgt in reps
        ]
    )
    long = []
    for (d, _, _), day_id in zip(reps, weights["day"]):
        block = h.iloc[d * 24 : (d + 1) * 24]
        for t in range(24):
            long.append({"day": day_id, "hour": t + 1, **{c: block[c].iloc[t] for c in SCALED_SERIES}})
    rep = pd.DataFrame(long)
    return (
        rep,
        weights,
        {
            "peak_day": dates[peak_day],
            "net_day": dates[net_day],
            "net_peak_mw": float(net.max()),
            "dem_peak_mw": float(total.max()),
        },
    )


def scale_rep_days(rep, weights, h, tol=1e-9, iters=50):
    """Nahmmacher Step 6: scale cluster days (extreme days untouched) so weighted annual
    means match the 8,760-h means; CFs clamped to [0, 1] with re-iteration."""
    w = rep["day"].map(weights.set_index("day")["weight"])
    is_cl = rep["day"].map(weights.set_index("day")["type"]).eq("cluster")
    rep = rep.copy()
    check = []
    for c in SCALED_SERIES:
        target = h[c].sum()
        before = (w * rep[c]).sum()
        orig = rep[c].copy()
        k = 1.0
        for _ in range(iters):
            x = orig.where(~is_cl, orig * k)
            if c.startswith(("Wind", "Solar")):
                x = x.clip(0.0, 1.0)
            got = (w * x).sum()
            if abs(got - target) / target < tol:
                break
            cl_sum = (w * x)[is_cl & (x < 1.0)].sum() if c.startswith(("Wind", "Solar")) else (w * x)[is_cl].sum()
            k *= 1.0 + (target - got) / cl_sum
        rep[c] = x
        check.append(
            {
                "series": c,
                "annual_mean_8760": h[c].mean(),
                "rep_mean_before": before / 8760,
                "rep_mean_after": (w * rep[c]).sum() / 8760,
                "err_before_%": 100 * (before / target - 1),
                "err_after_%": 100 * ((w * rep[c]).sum() / target - 1),
                "scale_k": k,
            }
        )
    return rep, pd.DataFrame(check)


# ======================================================================================
# 5. Build + save, and the model loader
# ======================================================================================
def run_pipeline(verbose=True):
    PROC.mkdir(parents=True, exist_ok=True)
    exist, exist_stor, info = build_existing_fleet()
    cand, cand_stor = build_candidates()
    h, miso_raw, wstats = build_hourly()
    rep_raw, weights, ext = select_rep_days(h, exist)
    rep, check = scale_rep_days(rep_raw, weights, h)
    assert abs(weights["weight"].sum() - 365.0) < 1e-9

    exist.to_csv(PROC / "exist_gens_mi.csv", index=False)
    exist_stor.to_csv(PROC / "exist_stor_mi.csv", index=False)
    cand.to_csv(PROC / "cand_gens_mi.csv", index=False)
    cand_stor.to_csv(PROC / "cand_stor_mi.csv", index=False)
    h.round(6).to_csv(PROC / "hourly_2023_mi.csv")
    rep.round(6).to_csv(PROC / "rep_days_mi.csv", index=False)
    weights.to_csv(PROC / "rep_day_weights.csv", index=False)
    check.to_csv(PROC / "rep_day_scaling_check.csv", index=False)

    if verbose:
        _report(exist, exist_stor, info, cand, cand_stor, h, miso_raw, wstats, weights, ext, check)
    return {
        "exist": exist,
        "exist_stor": exist_stor,
        "cand": cand,
        "cand_stor": cand_stor,
        "hourly": h,
        "rep": rep,
        "weights": weights,
        "check": check,
        "extremes": ext,
    }


def _report(exist, exist_stor, info, cand, cand_stor, h, miso_raw, wstats, weights, ext, check):
    pd.set_option("display.width", 220)
    print("=" * 100 + "\n(a) 2023 WEATHER + CAPACITY FACTORS (hour-beginning naive EST)\n" + "=" * 100)
    for z in ZONES:
        g, ws = wstats[z]["ghi"], wstats[z]["ws100"]
        print(
            f"Zone {z} {SITES[z]}: GHI min/mean/max {g.min():.0f}/{g.mean():.1f}/{g.max():.0f} W/m2 "
            f"(annual {g.sum() / 1e3:.0f} kWh/m2) | WS100 min/mean/max {ws.min():.2f}/{ws.mean():.2f}/{ws.max():.2f} m/s"
        )
        print(
            f"         annual CF: Wind_{z} = {h[f'Wind_{z}'].mean():.3f}, Solar_{z} (1-axis, ILR {PV_ILR}) = "
            f"{h[f'Solar_{z}'].mean():.3f}"
        )
    tot = h["Dem_A"] + h["Dem_B"]
    print(
        f"\nMISO 0027 EST-2023 slice: {len(miso_raw)} h, NaN={miso_raw.isna().sum()}, peak {miso_raw.max():,.0f} MW, "
        f"{miso_raw.sum() / 1e6:.2f} TWh"
    )
    print(
        f"LRZ 7 (x{LRZ7_SCALE}): min/mean/peak {tot.min():,.0f}/{tot.mean():,.0f}/{tot.max():,.0f} MW "
        f"(peak {tot.idxmax()} EST), {tot.sum() / 1e6:.2f} TWh;  A {h['Dem_A'].sum() / 1e6:.2f} / B {h['Dem_B'].sum() / 1e6:.2f} TWh"
    )

    print(
        "\n" + "=" * 100 + "\n(b) EXISTING 2030 MICHIGAN FLEET (NEEDS v6 MIS_LMI, MI only, retire > 2030)\n" + "=" * 100
    )
    print(
        f"Retired by {MODEL_YEAR}: "
        + "; ".join(
            f"{r['Plant Name']} {r['Unit ID']} ({r['Capacity (MW)']:.0f} MW, {r['Retirement Year']})"
            for _, r in info["retired"].iterrows()
        )
    )
    print(
        "Dropped (no tech group): "
        + "; ".join(
            f"{r['Plant Name']} {r['PlantType']} {r['Capacity (MW)']} MW" for _, r in info["dropped"].iterrows()
        )
    )
    cols = [
        "name",
        "zone",
        "tech",
        "cap_mw",
        "n_units",
        "n_plants",
        "heat_rate",
        "mc",
        "er",
        "for_rate",
        "avail",
        "cf_profile",
    ]
    print(exist[cols].to_string(index=False))
    piv = exist.pivot_table(index="tech", columns="zone", values="cap_mw", aggfunc="sum", fill_value=0.0)
    piv.loc["Pumped_Storage"] = exist_stor.set_index("zone")["cap_mw"].reindex(piv.columns).fillna(0.0)
    piv["Total"] = piv.sum(axis=1)
    piv.loc["TOTAL"] = piv.sum()
    print("\nCapacity by zone (MW):\n" + piv.round(1).to_string())
    print("\nExisting storage:\n" + exist_stor.to_string(index=False))
    print("\nCandidates (ATB 2024, 2030 Moderate Market, 2022$; inv_cost = CAPEX*CRF + FOM, $/MW-yr):")
    print(
        cand[
            [
                "name",
                "tech",
                "capex_kw",
                "fom_kw_yr",
                "crf",
                "inv_cost",
                "heat_rate",
                "op_cost",
                "er",
                "for_rate",
                "max_build_mw",
            ]
        ].to_string(index=False)
    )
    print(cand_stor.to_string(index=False))

    print("\n" + "=" * 100 + f"\n(c) REPRESENTATIVE DAYS (2 extreme + {N_CLUSTERS} Ward medoids)\n" + "=" * 100)
    print(
        f"Peak-demand day {ext['peak_day']:%Y-%m-%d} ({ext['dem_peak_mw']:,.0f} MW); "
        f"peak-net-load day {ext['net_day']:%Y-%m-%d} (net {ext['net_peak_mw']:,.0f} MW)"
    )
    print(weights.to_string(index=False))
    print(f"sum(weights) = {weights['weight'].sum():.1f}")
    print("\nAnnual-average scaling check (cluster days scaled; extreme days unchanged):")
    print(check.round(4).to_string(index=False))


def _hourly():
    return pd.read_csv(PROC / "hourly_2023_mi.csv", index_col=0, parse_dates=True)


def rep_days_for(n_clusters):
    """Representative days with `n_clusters` Ward medoids + the 2 extreme days, scaled to
    8,760-h annual means (used for the representative-day convergence check)."""
    exist = pd.read_csv(PROC / "exist_gens_mi.csv")
    h = _hourly()
    rep_raw, weights, _ = select_rep_days(h, exist, n_clusters=n_clusters)
    rep, _ = scale_rep_days(rep_raw, weights, h)
    return rep, weights


def full_year_days():
    """All 365 days as weight-1 'days' (fixed-build 8,760-h dispatch check)."""
    h = _hourly()
    h = h.reset_index(drop=True)
    h["day"] = [f"D{1 + i // 24:03d}" for i in range(len(h))]
    h["hour"] = [1 + i % 24 for i in range(len(h))]
    rep = h[["day", "hour"] + SCALED_SERIES]
    weights = pd.DataFrame({"day": rep["day"].unique(), "type": "cluster", "weight": 1.0})
    return rep, weights


def load_michigan_data(
    co2_cap_tons=15_000_000.0,
    trans_exist_mw=2500.0,
    trans_inv_cost=50000.0,
    prm=0.15,
    voll=100_000.0,
    eps_tie=0.001,
    use_dual_peak_prm=True,
    use_zonal_lcr=True,
    batt_itc=0.0,
    rebuild=False,
    prm_hours="all",
    exist_wind_cf=EXIST_WIND_CF_TARGET,
    n_clusters=None,
    full_year=False,
    zone_split=None,
):
    """Return the solve_michigan_cem() data dict built from data/processed/ CSVs.

    Defaults are the locked core case: 15 Mt CO2 cap, 2,500 MW corridor at $50k/MW-yr
    expansion, 15% PRM and a Zone B local clearing requirement at every modeled hour
    (prm_hours="all"; "extreme" = the 48 extreme-day hours; "stress" = the original two
    ex-ante stress hours), existing wind calibrated to the EIA Michigan fleet CF.
    Pass co2_cap_tons=None for an uncapped run.
    batt_itc (e.g. 0.30) cuts new-battery CAPEX by that share before annualizing:
    inv_cost = (1 - batt_itc) * CAPEX * CRF + FOM.
    n_clusters: rebuild representative days with this many medoids (validation).
    full_year: use all 365 days at weight 1 (fixed-build validation; set prm_hours="none").
    zone_split: e.g. {"A": 0.47, "B": 0.53} re-splits total demand between zones (robustness).
    exist_wind_cf: target annual CF for the existing wind fleet (None = unscaled profile).
    """
    needed = [
        "exist_gens_mi.csv",
        "exist_stor_mi.csv",
        "cand_gens_mi.csv",
        "cand_stor_mi.csv",
        "rep_days_mi.csv",
        "rep_day_weights.csv",
    ]
    if rebuild or not all((PROC / f).exists() for f in needed):
        run_pipeline(verbose=False)
    exist = pd.read_csv(PROC / "exist_gens_mi.csv", keep_default_na=False)
    exist_stor = pd.read_csv(PROC / "exist_stor_mi.csv")
    cand = pd.read_csv(PROC / "cand_gens_mi.csv", keep_default_na=False)
    cand_stor = pd.read_csv(PROC / "cand_stor_mi.csv")
    if full_year:
        rep, wts = full_year_days()
    elif n_clusters is not None:
        rep, wts = rep_days_for(n_clusters)
    else:
        rep = pd.read_csv(PROC / "rep_days_mi.csv")
        wts = pd.read_csv(PROC / "rep_day_weights.csv")
    if zone_split is not None:
        tot = rep["Dem_A"] + rep["Dem_B"]
        rep = rep.assign(Dem_A=tot * zone_split["A"], Dem_B=tot * zone_split["B"])

    days = list(wts["day"])
    hours = list(range(1, 25))
    rep = rep.set_index(["day", "hour"])

    def as_bool(x):
        return x if isinstance(x, bool) else str(x).strip().lower() == "true"

    exist_gens = {
        r["name"]: {
            "zone": r["zone"],
            "tech": r["tech"],
            "is_vre": as_bool(r["is_vre"]),
            "cap_mw": float(r["cap_mw"]),
            "mc": float(r["mc"]),
            "er": float(r["er"]),
            "for_rate": float(r["for_rate"]),
            "avail": float(r["avail"]),
            "cf_profile": r["cf_profile"],
        }
        for _, r in exist.iterrows()
    }
    cand_gens = {
        r["name"]: {
            "zone": r["zone"],
            "tech": r["tech"],
            "is_vre": as_bool(r["is_vre"]),
            "inv_cost": float(r["inv_cost"]),
            "op_cost": float(r["op_cost"]),
            "er": float(r["er"]),
            "for_rate": float(r["for_rate"]),
            "cf_profile": r["cf_profile"],
            "max_build_mw": float(r["max_build_mw"]) if str(r["max_build_mw"]).strip() not in ("", "nan") else None,
        }
        for _, r in cand.iterrows()
    }

    def batt_inv(r):
        if not batt_itc:
            return float(r["inv_cost"])
        return (1.0 - batt_itc) * float(r["capex_kw"]) * 1000.0 * float(r["crf"]) + float(r["fom_kw_yr"]) * 1000.0

    cand_st = {
        r["name"]: {
            "zone": r["zone"],
            "inv_cost": batt_inv(r),
            "duration_hr": float(r["duration_hr"]),
            "rte": float(r["rte"]),
            "cap_credit": float(r["cap_credit"]),
        }
        for _, r in cand_stor.iterrows()
    }
    exist_st = {
        r["name"]: {
            "zone": r["zone"],
            "cap_mw": float(r["cap_mw"]),
            "duration_hr": float(r["duration_hr"]),
            "rte": float(r["rte"]),
            "cap_credit": float(r["cap_credit"]),
        }
        for _, r in exist_stor.iterrows()
    }

    # Existing-wind calibration: one scale factor so the fleet's 8,760-h CF hits the EIA target
    wind_scale = {}
    if exist_wind_cf is not None:
        h = _hourly()
        for g, v in exist_gens.items():
            if v["tech"] == "Exist_Wind":
                wind_scale[g] = exist_wind_cf / float(h[v["cf_profile"]].mean())

    base_demand = {(z, d, t): float(rep.at[(d, t), f"Dem_{z}"]) for z in ZONES for d in days for t in hours}
    cf_exist = {
        (g, d, t): min(1.0, wind_scale.get(g, 1.0) * float(rep.at[(d, t), v["cf_profile"]]))
        for g, v in exist_gens.items()
        if v["is_vre"]
        for d in days
        for t in hours
    }
    cf_cand = {
        (n, d, t): float(rep.at[(d, t), v["cf_profile"]])
        for n, v in cand_gens.items()
        if v["is_vre"]
        for d in days
        for t in hours
    }

    return {
        "zones": list(ZONES),
        "days": days,
        "hours": hours,
        "day_weights": dict(zip(wts["day"], wts["weight"].astype(float))),
        "extreme_days": [d for d, ty in zip(wts["day"], wts["type"]) if ty == "extreme"],
        "exist_gens": exist_gens,
        "cand_gens": cand_gens,
        "cand_stor": cand_st,
        "exist_stor": exist_st,
        "base_demand": base_demand,
        "cf_exist": cf_exist,
        "cf_cand": cf_cand,
        "trans_exist_mw": trans_exist_mw,
        "trans_inv_cost": trans_inv_cost,
        "prm": prm,
        "co2_cap_tons": co2_cap_tons,
        "voll": voll,
        "eps_tie": eps_tie,
        "use_dual_peak_prm": use_dual_peak_prm,
        "use_zonal_lcr": use_zonal_lcr,
        "lcr_zone": "B",
        "prm_hours": prm_hours,
        "exist_wind_scale": wind_scale,
    }


if __name__ == "__main__":
    run_pipeline(verbose=True)
