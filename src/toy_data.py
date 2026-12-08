"""
Toy dataset: compact ~1/10th-scale 2-zone Michigan test system.
Outputs the same dict schema as the real-data pipeline (src/data_pipeline.py).
"""


def build_toy_data():
    """
    Creates a compact, ~1/10th-scale 2-Zone Michigan test system:
      - Zone A: Rural Renewable Hub (Thumb / Northern MI)
      - Zone B: Urban Load Hub (SE Michigan / Metro Detroit)
    All parameters use the same schema as the real-data pipeline output.
    """
    zones = ["A", "B"]
    hours = list(range(1, 25))  # t = 1..24 (chronological hours)

    # Representative days and annual weights summing to 365 days/year
    day_weights = {
        "Typical": 355.0,
        "Peak": 10.0,
    }
    days = list(day_weights.keys())

    # Existing generators: {name: {zone, is_vre, cap_mw, mc, er, for_rate}}
    # MC = HeatRate * FuelCost + VOM ($/MWh); ER = tons CO2 / MWh
    exist_gens = {
        "Exist_Wind_A": {"zone": "A", "is_vre": True, "cap_mw": 400.0, "mc": 0.0, "er": 0.00, "for_rate": 0.00},
        "Exist_Solar_A": {"zone": "A", "is_vre": True, "cap_mw": 100.0, "mc": 0.0, "er": 0.00, "for_rate": 0.00},
        "Exist_Nuc_B": {"zone": "B", "is_vre": False, "cap_mw": 300.0, "mc": 10.0, "er": 0.00, "for_rate": 0.00},
        "Exist_Coal_B": {"zone": "B", "is_vre": False, "cap_mw": 400.0, "mc": 34.0, "er": 1.00, "for_rate": 0.00},
        "Exist_CC_B": {"zone": "B", "is_vre": False, "cap_mw": 400.0, "mc": 38.0, "er": 0.40, "for_rate": 0.00},
        "Exist_CT_B": {"zone": "B", "is_vre": False, "cap_mw": 150.0, "mc": 65.0, "er": 0.65, "for_rate": 0.00},
    }

    # Candidate new generators: {name: {zone, is_vre, tech, inv_cost, op_cost, er, for_rate}}
    # inv_cost = Annualized Capital + Fixed O&M ($/MW-yr)
    cand_gens = {
        "New_Wind_A": {
            "zone": "A",
            "is_vre": True,
            "tech": "Wind",
            "inv_cost": 130000.0,
            "op_cost": 0.0,
            "er": 0.00,
            "for_rate": 0.00,
        },
        "New_Solar_A": {
            "zone": "A",
            "is_vre": True,
            "tech": "Solar",
            "inv_cost": 95000.0,
            "op_cost": 0.0,
            "er": 0.00,
            "for_rate": 0.00,
        },
        "New_Solar_B": {
            "zone": "B",
            "is_vre": True,
            "tech": "Solar",
            "inv_cost": 110000.0,
            "op_cost": 0.0,
            "er": 0.00,
            "for_rate": 0.00,
        },
        "New_CC_B": {
            "zone": "B",
            "is_vre": False,
            "tech": "CC",
            "inv_cost": 115000.0,
            "op_cost": 32.0,
            "er": 0.35,
            "for_rate": 0.00,
        },
        "New_CT_B": {
            "zone": "B",
            "is_vre": False,
            "tech": "CT",
            "inv_cost": 75000.0,
            "op_cost": 55.0,
            "er": 0.60,
            "for_rate": 0.00,
        },
    }

    # Candidate 4-hour lithium-ion battery storage in each zone
    cand_stor = {
        "New_Batt_A": {"zone": "A", "inv_cost": 120000.0, "duration_hr": 4.0, "rte": 0.85, "cap_credit": 0.90},
        "New_Batt_B": {"zone": "B", "inv_cost": 120000.0, "duration_hr": 4.0, "rte": 0.85, "cap_credit": 0.90},
    }

    # Hourly baseline (non-data-center) demand shapes (MW)
    # Typical day: smooth morning ramp + afternoon/evening peak around hours 15-19
    # Peak day: hot summer afternoon peak at hour 16 (Zone A = 300 MW, Zone B = 1,300 MW)
    typ_shape = [
        0.65,
        0.62,
        0.60,
        0.60,
        0.62,
        0.68,
        0.76,
        0.84,
        0.88,
        0.91,
        0.93,
        0.95,
        0.96,
        0.98,
        0.99,
        1.00,
        0.99,
        0.97,
        0.94,
        0.90,
        0.85,
        0.80,
        0.74,
        0.69,
    ]
    peak_shape = [
        0.62,
        0.60,
        0.58,
        0.58,
        0.60,
        0.65,
        0.72,
        0.80,
        0.85,
        0.89,
        0.92,
        0.95,
        0.97,
        0.98,
        0.99,
        1.00,
        0.98,
        0.95,
        0.91,
        0.86,
        0.81,
        0.76,
        0.70,
        0.65,
    ]

    base_demand = {}
    for t in hours:
        base_demand[("A", "Typical", t)] = round(250.0 * typ_shape[t - 1], 2)
        base_demand[("B", "Typical", t)] = round(1000.0 * typ_shape[t - 1], 2)
        base_demand[("A", "Peak", t)] = round(300.0 * peak_shape[t - 1], 2)
        base_demand[("B", "Peak", t)] = round(1300.0 * peak_shape[t - 1], 2)

    # Hourly renewable capacity factors (0.0 to 1.0)
    # Wind: strong overnight/morning in Michigan's Thumb, drops on hot peak afternoon (CF=0.10 at t=16)
    wind_typ = [
        0.78,
        0.80,
        0.80,
        0.76,
        0.72,
        0.68,
        0.60,
        0.50,
        0.42,
        0.36,
        0.32,
        0.30,
        0.28,
        0.28,
        0.30,
        0.34,
        0.40,
        0.48,
        0.56,
        0.64,
        0.70,
        0.74,
        0.76,
        0.78,
    ]
    wind_peak = [
        0.45,
        0.45,
        0.42,
        0.40,
        0.36,
        0.32,
        0.28,
        0.22,
        0.18,
        0.15,
        0.14,
        0.12,
        0.12,
        0.10,
        0.10,
        0.10,
        0.12,
        0.16,
        0.22,
        0.28,
        0.34,
        0.38,
        0.40,
        0.42,
    ]
    # Solar: bell curve from hour 7 to 19; fading to CF=0.40 at Peak Hour 16
    solar_typ = [
        0.00,
        0.00,
        0.00,
        0.00,
        0.00,
        0.00,
        0.08,
        0.22,
        0.38,
        0.54,
        0.65,
        0.70,
        0.72,
        0.68,
        0.60,
        0.45,
        0.28,
        0.12,
        0.02,
        0.00,
        0.00,
        0.00,
        0.00,
        0.00,
    ]
    solar_peak = [
        0.00,
        0.00,
        0.00,
        0.00,
        0.00,
        0.00,
        0.10,
        0.25,
        0.42,
        0.58,
        0.70,
        0.75,
        0.75,
        0.70,
        0.58,
        0.40,
        0.24,
        0.10,
        0.02,
        0.00,
        0.00,
        0.00,
        0.00,
        0.00,
    ]

    cf_exist = {}
    cf_cand = {}
    for d in days:
        w_prof = wind_typ if d == "Typical" else wind_peak
        s_prof = solar_typ if d == "Typical" else solar_peak
        for t in hours:
            cf_exist[("Exist_Wind_A", d, t)] = w_prof[t - 1]
            cf_exist[("Exist_Solar_A", d, t)] = s_prof[t - 1]
            cf_cand[("New_Wind_A", d, t)] = w_prof[t - 1]
            cf_cand[("New_Solar_A", d, t)] = s_prof[t - 1]
            cf_cand[("New_Solar_B", d, t)] = s_prof[t - 1]

    return {
        "zones": zones,
        "days": days,
        "hours": hours,
        "day_weights": day_weights,
        "exist_gens": exist_gens,
        "cand_gens": cand_gens,
        "cand_stor": cand_stor,
        "base_demand": base_demand,
        "cf_exist": cf_exist,
        "cf_cand": cf_cand,
        "trans_exist_mw": 250.0,  # Tight initial corridor, so wire expansion is exercised
        "trans_inv_cost": 80000.0,  # $/MW-yr to expand corridor A <-> B
        "prm": 0.15,  # 15% Planning Reserve Margin
        "co2_cap_tons": 1_000_000.0,  # Annual CO2 cap (tons/yr)
        "voll": 10_000.0,  # Penalty for unserved energy ($/MWh)
        "eps_tie": 0.001,  # Tiny tie-breaker ($/MWh) to prevent LP degeneracy
    }
