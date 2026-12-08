"""
Core 2-zone Michigan capacity expansion model (data-agnostic Pyomo LP).

Co-optimizes generation, storage and transmission builds with hourly dispatch:
new and existing storage with daily cyclic state of charge, capacity expansion with a
planning reserve margin and an annual CO2 cap, a two-zone transport network with continuous
corridor expansion, weighted representative days, and flexible (shiftable) AI data center load.
"""

import math

import pandas as pd
import pyomo.environ as pyo

DEFAULT_SOLVER = "appsi_highs"  # HiGHS: pinned for reproducibility; GLPK is used only as a cross-check


def pick_solver(preferred=DEFAULT_SOLVER):
    """Selects preferred solver if installed, otherwise falls back cleanly."""
    candidates = [preferred, "appsi_highs", "glpk", "cbc"]
    seen = set()
    for name in candidates:
        if name in seen:
            continue
        seen.add(name)
        try:
            opt = pyo.SolverFactory(name)
            if opt is not None and opt.available(exception_flag=False):
                return name, opt
        except Exception:
            continue
    raise RuntimeError("No supported LP solver found! Install 'glpk' or 'highspy'.")


def solve_michigan_cem(data, dc_zone="B", dc_mw=300.0, alpha=0.0, solver_name=DEFAULT_SOLVER):
    """
    Builds and solves the unified 2-Zone Michigan CEM Linear Program.

    Parameters
    ----------
    data : dict
        Standardized system input dictionary (from toy_data or real pipeline).
    dc_zone : str
        Zone where the AI data center is sited ("A" = Rural, "B" = Urban).
    dc_mw : float
        Nominal constant power draw of the new AI data center (MW).
    alpha : float
        Temporal flexibility fraction (0.0 = rigid 24/7; 0.20 = +/-20% shiftable).
    solver_name : str
        Preferred Pyomo solver (default "appsi_highs"; "glpk" also supported).
    """
    m = pyo.ConcreteModel(name=f"MI_CEM_Zone{dc_zone}_alpha{int(alpha * 100)}")

    # --- Sets ---
    m.Z = pyo.Set(initialize=data["zones"])
    m.D = pyo.Set(initialize=data["days"])
    m.T = pyo.Set(initialize=data["hours"], ordered=True)
    m.G = pyo.Set(initialize=list(data["exist_gens"].keys()))
    m.N = pyo.Set(initialize=list(data["cand_gens"].keys()))
    m.S = pyo.Set(initialize=list(data["cand_stor"].keys()))
    exist_stor = data.get("exist_stor", {})  # optional fixed-capacity storage (e.g. Ludington PSH)
    m.ES = pyo.Set(initialize=list(exist_stor.keys()))

    # Helper lookups by zone
    G_z = {z: [g for g, v in data["exist_gens"].items() if v["zone"] == z] for z in data["zones"]}
    N_z = {z: [n for n, v in data["cand_gens"].items() if v["zone"] == z] for z in data["zones"]}
    S_z = {z: [s for s, v in data["cand_stor"].items() if v["zone"] == z] for z in data["zones"]}
    ES_z = {z: [e for e, v in exist_stor.items() if v["zone"] == z] for z in data["zones"]}

    # Corridor orientation: f_pos flows from zones[0] -> zones[1]; f_neg is the reverse
    from_zone = data["zones"][0]

    # Nominal data center load by zone
    dc_total = {z: (dc_mw if z == dc_zone else 0.0) for z in data["zones"]}

    # Automatically identify system peak-demand day & hour (d*, t*)
    peak_d, peak_t = max(
        ((d, t) for d in data["days"] for t in data["hours"]),
        key=lambda dt: sum(data["base_demand"][(z, dt[0], dt[1])] for z in data["zones"]),
    )

    # Optional peak-net-load stress hour: max of total base demand minus existing VRE output
    def _net_load(dt_):
        d_, t_ = dt_
        vre = sum(v["cap_mw"] * data["cf_exist"][(g, d_, t_)] for g, v in data["exist_gens"].items() if v["is_vre"])
        return sum(data["base_demand"][(z, d_, t_)] for z in data["zones"]) - vre

    net_d, net_t = max(((d, t) for d in data["days"] for t in data["hours"]), key=_net_load)
    use_dual_peak = data.get("use_dual_peak_prm", False)
    use_lcr = data.get("use_zonal_lcr", False)
    lcr_zone = data.get("lcr_zone", data["zones"][1])
    stress = [("dem", peak_d, peak_t)]
    if use_dual_peak and (net_d, net_t) != (peak_d, peak_t):
        stress.append(("net", net_d, net_t))

    # Reserve-margin hours: "stress" = legacy (peak-demand + ex-ante peak-net-load hour);
    # "extreme" = every hour of the extreme days; "all" = every modeled hour (default for
    # Michigan: the binding hour moves once new VRE is built, so it cannot be fixed ex ante);
    # "none" = no PRM/LCR (used for fixed-build dispatch checks).
    prm_mode = data.get("prm_hours", "stress")
    if prm_mode == "all":
        prm_set = [(d, t) for d in data["days"] for t in data["hours"]]
    elif prm_mode == "extreme":
        prm_set = [(d, t) for d in data["extreme_days"] for t in data["hours"]]
    elif prm_mode == "none":
        prm_set = []
    else:
        prm_set = [(d_, t_) for _, d_, t_ in stress]

    dt = 1.0  # 1-hour timestep
    w = data["day_weights"]
    eps = data["eps_tie"]

    # --- Decision Variables (all continuous -> pure LP with exact dual prices) ---
    m.p_exist = pyo.Var(m.G, m.D, m.T, domain=pyo.NonNegativeReals)  # Existing gen dispatch (MW)
    m.p_cand = pyo.Var(m.N, m.D, m.T, domain=pyo.NonNegativeReals)  # Candidate gen dispatch (MW)
    m.b_gen = pyo.Var(m.N, domain=pyo.NonNegativeReals)  # New gen capacity built (MW)
    m.b_stor = pyo.Var(m.S, domain=pyo.NonNegativeReals)  # New battery power built (MW)
    m.b_trans = pyo.Var(domain=pyo.NonNegativeReals)  # New corridor capacity (MW)

    m.charge = pyo.Var(m.S, m.D, m.T, domain=pyo.NonNegativeReals)  # Battery charging (MW)
    m.discharge = pyo.Var(m.S, m.D, m.T, domain=pyo.NonNegativeReals)  # Battery discharging (MW)
    m.soc = pyo.Var(m.S, m.D, m.T, domain=pyo.NonNegativeReals)  # Battery SOC (MWh)

    m.charge_ex = pyo.Var(m.ES, m.D, m.T, domain=pyo.NonNegativeReals)  # Existing storage charging (MW)
    m.discharge_ex = pyo.Var(m.ES, m.D, m.T, domain=pyo.NonNegativeReals)  # Existing storage discharging (MW)
    m.soc_ex = pyo.Var(m.ES, m.D, m.T, domain=pyo.NonNegativeReals)  # Existing storage SOC (MWh)

    m.f_pos = pyo.Var(m.D, m.T, domain=pyo.NonNegativeReals)  # Flow A -> B (MW)
    m.f_neg = pyo.Var(m.D, m.T, domain=pyo.NonNegativeReals)  # Flow B -> A (MW)

    m.dc_shift = pyo.Var(m.Z, m.D, m.T, domain=pyo.Reals)  # Net AI load shift (MW)
    m.nse = pyo.Var(m.Z, m.D, m.T, domain=pyo.NonNegativeReals)  # Non-served energy (MW)

    # Optional fixed capacities (fixed-build dispatch validation runs)
    fixed = data.get("fixed_builds")
    if fixed:
        for n, val in fixed.get("b_gen", {}).items():
            m.b_gen[n].fix(val)
        for s_, val in fixed.get("b_stor", {}).items():
            m.b_stor[s_].fix(val)
        m.b_trans.fix(fixed.get("b_trans", 0.0))

    # --- Objective Function: Minimize Total Annualized System Cost ($/yr) ---
    def obj_rule(m):
        inv_gen = sum(data["cand_gens"][n]["inv_cost"] * m.b_gen[n] for n in m.N)
        inv_stor = sum(data["cand_stor"][s]["inv_cost"] * m.b_stor[s] for s in m.S)
        inv_trans = data["trans_inv_cost"] * m.b_trans

        op_cost = sum(
            w[d]
            * dt
            * (
                sum(data["exist_gens"][g]["mc"] * m.p_exist[g, d, t] for g in m.G)
                + sum(data["cand_gens"][n]["op_cost"] * m.p_cand[n, d, t] for n in m.N)
                + sum(data["voll"] * m.nse[z, d, t] for z in m.Z)
                + sum(eps * m.discharge[s, d, t] for s in m.S)
                + sum(eps * m.discharge_ex[e, d, t] for e in m.ES)
                + eps * (m.f_pos[d, t] + m.f_neg[d, t])
            )
            for d in m.D
            for t in m.T
        )
        return inv_gen + inv_stor + inv_trans + op_cost

    m.obj = pyo.Objective(rule=obj_rule, sense=pyo.minimize)

    # --- Constraint 1: Zonal Supply-Demand Balance (LHS = vars, RHS = fixed demand) ---
    def balance_rule(m, z, d, t):
        local_gen = sum(m.p_exist[g, d, t] for g in G_z[z]) + sum(m.p_cand[n, d, t] for n in N_z[z])
        stor_net = sum(m.discharge[s, d, t] - m.charge[s, d, t] for s in S_z[z])
        if ES_z[z]:
            stor_net += sum(m.discharge_ex[e, d, t] - m.charge_ex[e, d, t] for e in ES_z[z])
        # from_zone exports f_pos and imports f_neg; the other zone is the mirror image
        net_imports = (-m.f_pos[d, t] + m.f_neg[d, t]) if z == from_zone else (m.f_pos[d, t] - m.f_neg[d, t])
        fixed_demand = data["base_demand"][(z, d, t)] + dc_total[z]
        return local_gen + stor_net + net_imports + m.nse[z, d, t] - m.dc_shift[z, d, t] == fixed_demand

    m.c_balance = pyo.Constraint(m.Z, m.D, m.T, rule=balance_rule)

    # --- Constraint 2: Bidirectional Transmission Corridor Capacity Limits ---
    m.c_flow_pos = pyo.Constraint(m.D, m.T, rule=lambda m, d, t: m.f_pos[d, t] - m.b_trans <= data["trans_exist_mw"])
    m.c_flow_neg = pyo.Constraint(m.D, m.T, rule=lambda m, d, t: m.f_neg[d, t] - m.b_trans <= data["trans_exist_mw"])

    # --- Constraint 3: Existing Generator Capacity & Weather Limits ---
    def exist_cap_rule(m, g, d, t):
        info = data["exist_gens"][g]
        max_avail = info["cap_mw"] * (data["cf_exist"][(g, d, t)] if info["is_vre"] else info.get("avail", 1.0))
        return m.p_exist[g, d, t] <= max_avail

    m.c_exist_cap = pyo.Constraint(m.G, m.D, m.T, rule=exist_cap_rule)

    # --- Constraint 4: Candidate New Generator Capacity & Weather Limits ---
    def cand_cap_rule(m, n, d, t):
        info = data["cand_gens"][n]
        cf = data["cf_cand"][(n, d, t)] if info["is_vre"] else 1.0
        return m.p_cand[n, d, t] - cf * m.b_gen[n] <= 0.0

    m.c_cand_cap = pyo.Constraint(m.N, m.D, m.T, rule=cand_cap_rule)

    # --- Constraint 4b: Optional candidate build limits (land / interconnection) ---
    def max_build_rule(m, n):
        ub = data["cand_gens"][n].get("max_build_mw")
        return pyo.Constraint.Skip if ub is None else m.b_gen[n] <= ub

    m.c_max_build = pyo.Constraint(m.N, rule=max_build_rule)

    # --- Constraint 5: Battery Power & Energy Tank Capacity Limits ---
    m.c_stor_chg = pyo.Constraint(m.S, m.D, m.T, rule=lambda m, s, d, t: m.charge[s, d, t] - m.b_stor[s] <= 0.0)
    m.c_stor_dis = pyo.Constraint(m.S, m.D, m.T, rule=lambda m, s, d, t: m.discharge[s, d, t] - m.b_stor[s] <= 0.0)
    m.c_stor_soc = pyo.Constraint(
        m.S,
        m.D,
        m.T,
        rule=lambda m, s, d, t: m.soc[s, d, t] - data["cand_stor"][s]["duration_hr"] * m.b_stor[s] <= 0.0,
    )

    # --- Constraint 6: Battery State-of-Charge Dynamics (Daily Cyclic Wrap-Around) ---
    def soc_balance_rule(m, s, d, t):
        # Symmetric split: sqrt(RTE) loss on charge, 1/sqrt(RTE) on discharge
        eta_half = math.sqrt(data["cand_stor"][s]["rte"])
        prev_t = m.T.prevw(t)  # cyclic: first hour wraps to last hour
        return (
            m.soc[s, d, t] - m.soc[s, d, prev_t] - (eta_half * m.charge[s, d, t] - m.discharge[s, d, t] / eta_half) * dt
            == 0.0
        )

    m.c_soc_bal = pyo.Constraint(m.S, m.D, m.T, rule=soc_balance_rule)

    # --- Constraints 5b/6b: Existing Storage (same physics, fixed power capacity cap_mw) ---
    m.c_ex_chg = pyo.Constraint(m.ES, m.D, m.T, rule=lambda m, e, d, t: m.charge_ex[e, d, t] <= exist_stor[e]["cap_mw"])
    m.c_ex_dis = pyo.Constraint(
        m.ES, m.D, m.T, rule=lambda m, e, d, t: m.discharge_ex[e, d, t] <= exist_stor[e]["cap_mw"]
    )
    m.c_ex_soc = pyo.Constraint(
        m.ES,
        m.D,
        m.T,
        rule=lambda m, e, d, t: m.soc_ex[e, d, t] <= exist_stor[e]["duration_hr"] * exist_stor[e]["cap_mw"],
    )

    def soc_ex_balance_rule(m, e, d, t):
        eta_half = math.sqrt(exist_stor[e]["rte"])  # same symmetric sqrt(RTE) split
        prev_t = m.T.prevw(t)
        return (
            m.soc_ex[e, d, t]
            - m.soc_ex[e, d, prev_t]
            - (eta_half * m.charge_ex[e, d, t] - m.discharge_ex[e, d, t] / eta_half) * dt
            == 0.0
        )

    m.c_soc_ex_bal = pyo.Constraint(m.ES, m.D, m.T, rule=soc_ex_balance_rule)

    # --- Constraint 7: Flexible AI Data Center Hourly Shift Bounds (+/- alpha%) ---
    m.c_dc_max = pyo.Constraint(m.Z, m.D, m.T, rule=lambda m, z, d, t: m.dc_shift[z, d, t] <= alpha * dc_total[z])
    m.c_dc_min = pyo.Constraint(m.Z, m.D, m.T, rule=lambda m, z, d, t: -m.dc_shift[z, d, t] <= alpha * dc_total[z])

    # --- Constraint 8: Flexible AI Data Center Daily Energy-Neutrality ---
    m.c_dc_neutral = pyo.Constraint(m.Z, m.D, rule=lambda m, z, d: sum(m.dc_shift[z, d, t] * dt for t in m.T) == 0.0)

    # --- Constraint 9: System 15% Planning Reserve Margin at stress hour(s) ---
    # Move flexible peak shaving -(1+PRM)*dc_shift to LHS so RHS is purely constant!
    def _exist_firm(g, info, d, t):
        if info["is_vre"]:
            return info["cap_mw"] * data["cf_exist"][(g, d, t)]
        return info["cap_mw"] * info.get("avail", 1.0) * (1.0 - info["for_rate"])

    def _cand_firm(n, info, d, t):
        return m.b_gen[n] * (data["cf_cand"][(n, d, t)] if info["is_vre"] else (1.0 - info["for_rate"]))

    def prm_expr(d, t):
        exist_firm = sum(_exist_firm(g, info, d, t) for g, info in data["exist_gens"].items())
        cand_firm = sum(_cand_firm(n, info, d, t) for n, info in data["cand_gens"].items())
        stor_firm = sum(data["cand_stor"][s]["cap_credit"] * m.b_stor[s] for s in m.S)

        if exist_stor:  # fixed existing storage counts toward firm existing capacity
            exist_firm += sum(v["cap_credit"] * v["cap_mw"] for v in exist_stor.values())

        fixed_peak_demand = sum(data["base_demand"][(z, d, t)] + dc_total[z] for z in m.Z)
        shift_peak_effect = (1.0 + data["prm"]) * sum(m.dc_shift[z, d, t] for z in m.Z)

        # (cand_firm + stor_firm - shift_peak_effect) >= (1+PRM)*fixed_peak_demand - exist_firm
        return cand_firm + stor_firm - shift_peak_effect >= (1.0 + data["prm"]) * fixed_peak_demand - exist_firm

    if prm_mode == "stress":
        m.c_prm = pyo.Constraint(rule=lambda m: prm_expr(peak_d, peak_t))
        if len(stress) > 1:
            m.c_prm_net = pyo.Constraint(rule=lambda m: prm_expr(net_d, net_t))
    elif prm_set:
        m.PRM_H = pyo.Set(initialize=prm_set, dimen=2, ordered=True)
        m.c_prm = pyo.Constraint(m.PRM_H, rule=lambda m, d, t: prm_expr(d, t))

    # --- Constraint 9b: Optional Local Clearing Requirement in lcr_zone (MISO LRZ style) ---
    # firm_local + (trans_exist + b_trans) - (1+PRM)*dc_shift_z >= (1+PRM)*(BaseDem_z + DC_z)
    if use_lcr and prm_set:
        z = lcr_zone

        def lcr_expr(d, t):
            exist_firm = sum(_exist_firm(g, data["exist_gens"][g], d, t) for g in G_z[z])
            exist_firm += sum(exist_stor[e]["cap_credit"] * exist_stor[e]["cap_mw"] for e in ES_z[z])
            cand_firm = sum(_cand_firm(n, data["cand_gens"][n], d, t) for n in N_z[z])
            stor_firm = sum(data["cand_stor"][s]["cap_credit"] * m.b_stor[s] for s in S_z[z])
            lhs = cand_firm + stor_firm + m.b_trans - (1.0 + data["prm"]) * m.dc_shift[z, d, t]
            rhs = (
                (1.0 + data["prm"]) * (data["base_demand"][(z, d, t)] + dc_total[z])
                - exist_firm
                - data["trans_exist_mw"]
            )
            return lhs >= rhs

        if prm_mode == "stress":
            m.c_lcr = pyo.Constraint(range(len(stress)), rule=lambda m, k: lcr_expr(stress[k][1], stress[k][2]))
        else:
            m.c_lcr = pyo.Constraint(m.PRM_H, rule=lambda m, d, t: lcr_expr(d, t))

    # --- Constraint 10: Annual Weighted CO2 Emissions Cap (skipped if co2_cap_tons is None) ---
    co2_cap = data.get("co2_cap_tons")

    def co2_rule(m):
        if co2_cap is None:
            return pyo.Constraint.Skip
        annual_co2 = sum(
            w[d]
            * dt
            * (
                sum(data["exist_gens"][g]["er"] * m.p_exist[g, d, t] for g in m.G)
                + sum(data["cand_gens"][n]["er"] * m.p_cand[n, d, t] for n in m.N)
            )
            for d in m.D
            for t in m.T
        )
        return annual_co2 <= co2_cap

    m.c_co2 = pyo.Constraint(rule=co2_rule)

    # --- Request Dual Variables (Shadow Prices) & Solve ---
    m.dual = pyo.Suffix(direction=pyo.Suffix.IMPORT)
    used_solver, opt = pick_solver(solver_name)
    res = opt.solve(m, tee=False)

    if res.solver.termination_condition != pyo.TerminationCondition.optimal:
        raise RuntimeError(f"Solve failed ({res.solver.termination_condition}) for {m.name}")

    return m, {
        "solver": used_solver,
        "dc_zone": dc_zone,
        "dc_mw": dc_mw,
        "alpha": alpha,
        "dc_total": dc_total,
        "peak_d": peak_d,
        "peak_t": peak_t,
        "G_z": G_z,
        "N_z": N_z,
        "S_z": S_z,
        "ES_z": ES_z,
        "co2_capped": co2_cap is not None,
        "net_d": net_d,
        "net_t": net_t,
        "stress": stress,
        "lcr_zone": lcr_zone if use_lcr else None,
        "prm_mode": prm_mode,
        "prm_set": prm_set,
    }


def extract_hourly_dispatch(m, data, meta):
    """
    Tidy hourly results for plotting: one row per (day, hour) with weight, net corridor flow,
    and per-zone columns <zone>_<field> for demand, DC load/shift, generation by technology,
    storage charge/discharge/SOC, VRE curtailment, NSE and LMP ($/MWh = balance dual / weight).
    """
    v = pyo.value
    w = data["day_weights"]
    data.get("exist_stor", {})
    from_zone = data["zones"][0]
    has_dual = hasattr(m, "dual")
    rows = []
    for d in m.D:
        for t in m.T:
            r = {
                "day": d,
                "hour": t,
                "weight": w[d],
                f"flow_{from_zone}_to_{data['zones'][1]}_MW": v(m.f_pos[d, t]) - v(m.f_neg[d, t]),
                "wire_cap_MW": data["trans_exist_mw"] + v(m.b_trans),
            }
            for z in m.Z:
                r[f"{z}_base_demand_MW"] = data["base_demand"][(z, d, t)]
                r[f"{z}_dc_nominal_MW"] = meta["dc_total"][z]
                r[f"{z}_dc_shift_MW"] = v(m.dc_shift[z, d, t])
                r[f"{z}_dc_load_MW"] = meta["dc_total"][z] + v(m.dc_shift[z, d, t])
                curt = 0.0
                for g in meta["G_z"][z]:
                    info = data["exist_gens"][g]
                    p = v(m.p_exist[g, d, t])
                    key = f"{z}_gen_{info.get('tech', g)}_MW"
                    r[key] = r.get(key, 0.0) + p
                    if info["is_vre"]:
                        curt += info["cap_mw"] * data["cf_exist"][(g, d, t)] - p
                for n in meta["N_z"][z]:
                    info = data["cand_gens"][n]
                    p = v(m.p_cand[n, d, t])
                    key = f"{z}_gen_New_{info.get('tech', n)}_MW"
                    r[key] = r.get(key, 0.0) + p
                    if info["is_vre"]:
                        curt += v(m.b_gen[n]) * data["cf_cand"][(n, d, t)] - p
                for s_ in meta["S_z"][z]:
                    r[f"{z}_{s_}_charge_MW"] = v(m.charge[s_, d, t])
                    r[f"{z}_{s_}_discharge_MW"] = v(m.discharge[s_, d, t])
                    r[f"{z}_{s_}_soc_MWh"] = v(m.soc[s_, d, t])
                for e in meta.get("ES_z", {}).get(z, []):
                    r[f"{z}_{e}_charge_MW"] = v(m.charge_ex[e, d, t])
                    r[f"{z}_{e}_discharge_MW"] = v(m.discharge_ex[e, d, t])
                    r[f"{z}_{e}_soc_MWh"] = v(m.soc_ex[e, d, t])
                r[f"{z}_curtail_MW"] = max(0.0, curt)
                r[f"{z}_nse_MW"] = v(m.nse[z, d, t])
                r[f"{z}_lmp_$/MWh"] = m.dual[m.c_balance[z, d, t]] / w[d] if has_dual else float("nan")
            rows.append(r)
    return pd.DataFrame(rows)
