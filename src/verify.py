"""
Automated verification (checks 1-5) and summary-row extraction for a solved CEM.
Check 6 (economic dominance ranking) runs across scenarios in run_toy.py.
"""

import pyomo.environ as pyo

GAS_TECHS = ("CC", "CT")


def _built_by(data, m, tech=None, zone=None):
    """Total new candidate generator capacity (MW) filtered by tech and/or zone."""
    return sum(
        pyo.value(m.b_gen[n])
        for n, v in data["cand_gens"].items()
        if (tech is None or v["tech"] in ((tech,) if isinstance(tech, str) else tech))
        and (zone is None or v["zone"] == zone)
    )


def _stor_built_by(data, m, zone):
    return sum(pyo.value(m.b_stor[s]) for s, v in data["cand_stor"].items() if v["zone"] == zone)


def _duals(m, name):
    """List of (index, dual) for a scalar or indexed constraint; [] if absent."""
    if not hasattr(m, name):
        return []
    c = getattr(m, name)
    if c.is_indexed():
        return [(k, m.dual[c[k]]) for k in c]
    return [(None, m.dual[c])]


def reserve_margins(m, data, meta):
    """Realized system reserve margin ((firm capacity / load) - 1) at every modeled hour,
    using the same firm-capacity accounting as the PRM constraint and the DC load after
    shifting. Returns {(d, t): margin}."""
    v = pyo.value
    exist_stor = data.get("exist_stor", {})
    out = {}
    for d in m.D:
        for t in m.T:
            firm = 0.0
            for g, info in data["exist_gens"].items():
                firm += info["cap_mw"] * (
                    data["cf_exist"][(g, d, t)] if info["is_vre"] else info.get("avail", 1.0) * (1.0 - info["for_rate"])
                )
            for n, info in data["cand_gens"].items():
                firm += v(m.b_gen[n]) * (data["cf_cand"][(n, d, t)] if info["is_vre"] else (1.0 - info["for_rate"]))
            firm += sum(data["cand_stor"][s]["cap_credit"] * v(m.b_stor[s]) for s in m.S)
            firm += sum(e["cap_credit"] * e["cap_mw"] for e in exist_stor.values())
            load = sum(data["base_demand"][(z, d, t)] + meta["dc_total"][z] + v(m.dc_shift[z, d, t]) for z in m.Z)
            out[(d, t)] = firm / load - 1.0
    return out


def verify_and_summarize(m, data, meta, label, schema="toy"):
    """
    Independently checks all physical/economic invariants of the solved LP
    and returns a clean summary row for the 2x2 scenario comparison table.

    Capacity columns are aggregated from each candidate's "tech" and "zone" fields.
    schema="toy" (toy table): New_Wind_<z>_MW for every zone offering wind, total
    New_Solar_MW, total New_Gas_MW (CC + CT), New_Batt_<z>_MW per zone.
    schema="michigan" (Michigan table): per-zone wind/solar/battery builds, CC and CT totals,
    CO2 in Mt, system-PRM and local-clearing (LCR) shadow prices (max across stress hours),
    DC shaves at the peak-demand and peak-net-load hours, then annual energy diagnostics.
    """
    tol = 1e-5
    w = data["day_weights"]
    zones = data["zones"]
    from_zone = zones[0]
    G_z, N_z, S_z = meta["G_z"], meta["N_z"], meta["S_z"]
    ES_z = meta.get("ES_z", {z: [] for z in zones})
    data.get("exist_stor", {})
    dc_total = meta["dc_total"]
    alpha = meta["alpha"]

    # Check 1: Zonal supply-demand residuals (all zone-day-hours must equal 0 MW) & NSE = 0
    max_resid = 0.0
    total_nse = 0.0
    for z in m.Z:
        for d in m.D:
            for t in m.T:
                gen = sum(pyo.value(m.p_exist[g, d, t]) for g in G_z[z]) + sum(
                    pyo.value(m.p_cand[n, d, t]) for n in N_z[z]
                )
                stor = sum(pyo.value(m.discharge[s, d, t]) - pyo.value(m.charge[s, d, t]) for s in S_z[z])
                stor += sum(pyo.value(m.discharge_ex[e, d, t]) - pyo.value(m.charge_ex[e, d, t]) for e in ES_z[z])
                imp = (
                    (-pyo.value(m.f_pos[d, t]) + pyo.value(m.f_neg[d, t]))
                    if z == from_zone
                    else (pyo.value(m.f_pos[d, t]) - pyo.value(m.f_neg[d, t]))
                )
                nse = pyo.value(m.nse[z, d, t])
                dem = data["base_demand"][(z, d, t)] + dc_total[z] + pyo.value(m.dc_shift[z, d, t])
                max_resid = max(max_resid, abs(gen + stor + imp + nse - dem))
                total_nse += w[d] * nse

    assert max_resid < tol, f"[{label}] Balance residual failed: {max_resid:.6f} MW"
    assert total_nse < tol, f"[{label}] Unserved energy detected: {total_nse:.2f} MWh/yr"

    # Check 2: Corridor capacity & single-direction flow
    total_line_cap = data["trans_exist_mw"] + pyo.value(m.b_trans)
    max_simul_flow = 0.0
    congested_hrs_yr = 0.0
    for d in m.D:
        for t in m.T:
            fp, fn = pyo.value(m.f_pos[d, t]), pyo.value(m.f_neg[d, t])
            max_simul_flow = max(max_simul_flow, min(fp, fn))
            assert fp <= total_line_cap + tol and fn <= total_line_cap + tol
            if max(fp, fn) >= total_line_cap - 1e-3:
                congested_hrs_yr += w[d]
    assert max_simul_flow < tol, f"[{label}] Simultaneous bidirectional flow: {max_simul_flow:.4f} MW"

    # Check 3: Storage physics (no simultaneous charge/discharge)
    max_simul_stor = max(
        [min(pyo.value(m.charge[s, d, t]), pyo.value(m.discharge[s, d, t])) for s in m.S for d in m.D for t in m.T]
        + [
            min(pyo.value(m.charge_ex[e, d, t]), pyo.value(m.discharge_ex[e, d, t]))
            for e in m.ES
            for d in m.D
            for t in m.T
        ],
        default=0.0,
    )
    assert max_simul_stor < tol, f"[{label}] Simultaneous storage charge & discharge: {max_simul_stor:.4f} MW"

    # Check 4: Flexible AI compute daily neutrality & hourly bounds
    max_dc_neutral_err = 0.0
    for z in m.Z:
        for d in m.D:
            daily_sum = sum(pyo.value(m.dc_shift[z, d, t]) for t in m.T)
            max_dc_neutral_err = max(max_dc_neutral_err, abs(daily_sum))
            for t in m.T:
                sh = pyo.value(m.dc_shift[z, d, t])
                assert abs(sh) <= alpha * dc_total[z] + tol
    assert max_dc_neutral_err < tol, f"[{label}] DC neutrality violated: {max_dc_neutral_err:.6f} MWh"

    # Check 5: Annual Renewable Curtailment & CO2
    vre_avail_yr = 0.0
    vre_disp_yr = 0.0
    co2_yr = 0.0
    for d in m.D:
        for t in m.T:
            for g, info in data["exist_gens"].items():
                p = pyo.value(m.p_exist[g, d, t])
                co2_yr += w[d] * info["er"] * p
                if info["is_vre"]:
                    vre_avail_yr += w[d] * info["cap_mw"] * data["cf_exist"][(g, d, t)]
                    vre_disp_yr += w[d] * p
            for n, info in data["cand_gens"].items():
                p = pyo.value(m.p_cand[n, d, t])
                co2_yr += w[d] * info["er"] * p
                if info["is_vre"]:
                    vre_avail_yr += w[d] * pyo.value(m.b_gen[n]) * data["cf_cand"][(n, d, t)]
                    vre_disp_yr += w[d] * p

    curt_mwh = max(0.0, vre_avail_yr - vre_disp_yr)
    curt_pct = 100.0 * curt_mwh / vre_avail_yr if vre_avail_yr > 0 else 0.0

    # Extract Dual Variables (Zonal LMPs, PRM shadow price, CO2 shadow price)
    # Divide zonal balance dual by day weight w[d] to get hourly $/MWh
    lmp_avg = {}
    for z in m.Z:
        weighted_sum = sum(w[d] * (m.dual[m.c_balance[z, d, t]] / w[d]) for d in m.D for t in m.T)
        lmp_avg[z] = weighted_sum / (365.0 * 24.0)

    # Positive $/ton CO2 (relaxing cap reduces cost); 0 when no cap is imposed
    co2_price = -m.dual[m.c_co2] if meta.get("co2_capped", True) else 0.0
    prm_price = sum(dv for _, dv in _duals(m, "c_prm") + _duals(m, "c_prm_net"))  # $/MW-yr

    # Peak-hour AI demand shave (negative dc_shift = load reduction)
    peak_shave_mw = -pyo.value(m.dc_shift[meta["dc_zone"], meta["peak_d"], meta["peak_t"]])

    if schema == "michigan":
        return _michigan_row(m, data, meta, label, w, zones, max_resid, curt_pct, co2_yr, co2_price, lmp_avg)

    wind_zones = [z for z in zones if any(v["tech"] == "Wind" and v["zone"] == z for v in data["cand_gens"].values())]

    row = {
        "Scenario": label,
        "DC_Zone": meta["dc_zone"],
        "Alpha_%": int(alpha * 100),
        "Total_Cost_$M": round(pyo.value(m.obj) / 1e6, 2) + 0.0,
        "New_Wire_MW": round(pyo.value(m.b_trans), 1) + 0.0,
    }
    for z in wind_zones:
        row[f"New_Wind_{z}_MW"] = round(_built_by(data, m, "Wind", z), 1) + 0.0
    row["New_Solar_MW"] = round(_built_by(data, m, "Solar"), 1) + 0.0
    row["New_Gas_MW"] = round(_built_by(data, m, GAS_TECHS), 1) + 0.0
    for z in zones:
        row[f"New_Batt_{z}_MW"] = round(_stor_built_by(data, m, z), 1) + 0.0
    row.update(
        {
            "Peak_DC_Shave_MW": round(peak_shave_mw, 1) + 0.0,
            "Curtail_%": round(curt_pct, 2) + 0.0,
            "CO2_kt": round(co2_yr / 1e3, 1) + 0.0,
            "CO2_Price_$/t": round(co2_price, 2) + 0.0,
            "PRM_Price_$/kWyr": round(prm_price / 1e3, 2) + 0.0,
        }
    )
    for z in zones:
        row[f"Avg_LMP_{z}"] = round(lmp_avg[z], 2) + 0.0
    row["Max_Resid_MW"] = round(max_resid, 8) + 0.0
    return row


def _michigan_row(m, data, meta, label, w, zones, max_resid, curt_pct, co2_yr, co2_price, lmp_avg):
    v = pyo.value
    dz = meta["dc_zone"]
    prm_d = _duals(m, "c_prm") + _duals(m, "c_prm_net")
    lcr_d = _duals(m, "c_lcr")
    # Capacity price = sum of hourly PRM duals (each binding hour adds its scarcity value)
    prm_sum = sum(dv for _, dv in prm_d)
    lcr_sum = sum(dv for _, dv in lcr_d)
    binding = [(k, dv) for k, dv in prm_d if dv > 1.0 and isinstance(k, tuple)]
    rms = reserve_margins(m, data, meta)
    min_rm_key = min(rms, key=rms.get)
    row = {
        "Scenario": label,
        "DC_Zone": dz,
        "DC_MW": meta["dc_mw"],
        "Alpha_%": int(round(meta["alpha"] * 100)),
        "Total_Cost_$M": round(v(m.obj) / 1e6, 2) + 0.0,
    }
    for z in zones:
        row[f"New_Batt_{z}_MW"] = round(_stor_built_by(data, m, z), 1) + 0.0
    for tech in ("Wind", "Solar"):
        for z in zones:
            if any(c["tech"] == tech and c["zone"] == z for c in data["cand_gens"].values()):
                row[f"New_{tech}_{z}_MW"] = round(_built_by(data, m, tech, z), 1) + 0.0
    for tech in GAS_TECHS:
        row[f"New_{tech}_MW"] = round(_built_by(data, m, tech), 1) + 0.0
    row.update(
        {
            "New_Wire_MW": round(v(m.b_trans), 1) + 0.0,
            "Curtail_%": round(curt_pct, 2) + 0.0,
            "CO2_Mt": round(co2_yr / 1e6, 3) + 0.0,
            "CO2_Price_$/t": round(co2_price, 2) + 0.0,
            "PRM_Sys_$/kWyr": round(prm_sum / 1e3, 2) + 0.0,
            "LCR_B_$/kWyr": round(lcr_sum / 1e3, 2) + 0.0,
            "PRM_Binding": "; ".join(f"{d} h{t} ({dv / 1e3:.1f})" for (d, t), dv in binding),
            "Min_RM_%": round(100 * rms[min_rm_key], 2) + 0.0,
            "Min_RM_Hour": f"{min_rm_key[0]} h{min_rm_key[1]}",
            "WindCap_Dual_$/kWyr": round(-sum(dv for _, dv in _duals(m, "c_max_build")) / 1e3, 2) + 0.0,
        }
    )
    for z in zones:
        row[f"Avg_LMP_{z}"] = round(lmp_avg[z], 2) + 0.0
    row["PeakDem_Shave_MW"] = round(-v(m.dc_shift[dz, meta["peak_d"], meta["peak_t"]]), 1) + 0.0
    row["PeakNet_Shave_MW"] = round(-v(m.dc_shift[dz, meta["net_d"], meta["net_t"]]), 1) + 0.0
    row["Binding_Shave_MW"] = "; ".join(f"{d} h{t}: {-v(m.dc_shift[dz, d, t]):.0f}" for (d, t), _ in binding)
    row["Max_Resid_MW"] = round(max_resid, 8) + 0.0

    # Annual energy diagnostics (TWh)
    for g, info in data["exist_gens"].items():
        e = sum(w[d] * v(m.p_exist[g, d, t]) for d in m.D for t in m.T)
        key = f"E_{info.get('tech', g)}_TWh"
        row[key] = round(row.get(key, 0.0) + e / 1e6, 3) + 0.0
    for tech in sorted({c["tech"] for c in data["cand_gens"].values()}):
        e = sum(
            w[d] * v(m.p_cand[n, d, t])
            for n, c in data["cand_gens"].items()
            if c["tech"] == tech
            for d in m.D
            for t in m.T
        )
        row[f"E_New_{tech}_TWh"] = round(e / 1e6, 3) + 0.0
    for e_name in data.get("exist_stor", {}):
        row[f"{e_name}_Dis_TWh"] = (
            round(sum(w[d] * v(m.discharge_ex[e_name, d, t]) for d in m.D for t in m.T) / 1e6, 3) + 0.0
        )
    for s_ in data["cand_stor"]:
        row[f"{s_}_Dis_TWh"] = round(sum(w[d] * v(m.discharge[s_, d, t]) for d in m.D for t in m.T) / 1e6, 3) + 0.0
    return row
