"""Classification of result columns as UNIQUE or NON-UNIQUE across alternative LP optima.

The capacity-expansion LP is degenerate: many hourly dispatch patterns achieve the same
minimum cost. Quantities fixed by the optimal objective, the optimal builds or the dual prices
are UNIQUE. They reproduce exactly across solvers (GLPK, HiGHS) and solver versions, and are
the only numbers quoted as findings. Quantities computed from hourly dispatch are NON-UNIQUE:
they are compared only against a snapshot produced by the pinned solver (HiGHS).

Empirical basis: every UNIQUE column below matched to <1e-6 across the submitted results
(HiGHS, Dec 2026), a pinned-HiGHS rerun and a full GLPK rerun. Every NON-UNIQUE column differed
in at least one file, or is dispatch-derived by construction.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
REFERENCE = Path(__file__).resolve().parent / "reference" / "submitted_unique"

# --- Summary rows (core_baselines, core_summary, sens_*) ---------------------------------
SUMMARY_UNIQUE_NUM = [
    "DC_MW", "Alpha_%", "Total_Cost_$M",
    "New_Batt_A_MW", "New_Batt_B_MW", "New_Wind_A_MW", "New_Solar_A_MW", "New_Solar_B_MW",
    "New_CC_MW", "New_CT_MW", "New_Wire_MW",
    "CO2_Mt", "CO2_Price_$/t", "PRM_Sys_$/kWyr", "LCR_B_$/kWyr", "WindCap_Dual_$/kWyr",
    "Avg_LMP_A", "Avg_LMP_B",
    # sweep-specific
    "Saving_vs_alpha0_$M", "Trans_Cost_$/MWyr", "S3_minus_S2_$M", "Breakeven_S3_vs_S2_$/MWyr",
    "Batt_ITC_%", "Batt_Inv_$/MWyr", "New_Batt_Total_MW",
]  # fmt: skip
SUMMARY_UNIQUE_TEXT = ["Scenario", "DC_Zone", "PRM_Binding", "Case", "CO2_Cap_Mt"]
SUMMARY_NONUNIQUE = [
    # realized reserve margin uses the shifted AI load (dispatch), so it is not unique when the
    # reserve-margin constraint is slack (e.g. 5 Mt + ITC: GLPK vs HiGHS differ by 1.84 points)
    "Min_RM_%", "Min_RM_Hour",
    "Curtail_%", "PeakDem_Shave_MW", "PeakNet_Shave_MW", "Binding_Shave_MW", "Max_Resid_MW",
    "E_Exist_Solar_TWh", "E_Exist_Wind_TWh", "E_Gas_CC_TWh", "E_Gas_CT_TWh", "E_Hydro_Bio_TWh",
    "E_Nuclear_TWh", "E_OG_Steam_TWh", "E_Coal_TWh", "E_New_CC_TWh", "E_New_CT_TWh",
    "E_New_Solar_TWh", "E_New_Wind_TWh", "Exist_PSH_A_Dis_TWh", "New_Batt_A_Dis_TWh",
    "New_Batt_B_Dis_TWh",
]  # fmt: skip
IGNORED = ["Solver", "Solve_s"]  # run metadata

# --- Validation tables --------------------------------------------------------------------
VALIDATION_UNIQUE_NUM = [
    "Total_Cost_$M", "New_Wire_MW", "New_Wind_A_MW", "New_Solar_A_MW", "New_Solar_B_MW",
    "New_CC_MW", "New_CT_MW", "New_Batt_A_MW", "New_Batt_B_MW", "CO2_Price_$/t",
    "PRM_Sys_$/kWyr", "Flex_Saving_$M", "Siting_Saving_$M", "Joint_Saving_$M",
    "Interaction_$M", "Rep_Days",
]  # fmt: skip
VALIDATION_UNIQUE_TEXT = ["Scenario", "PRM_Hours", "Zone_Split", "PRM_Binding"]
VALIDATION_NONUNIQUE = ["Min_RM_%", "Min_RM_Hour"]
FULL_YEAR_UNIQUE_NUM = ["NSE_MWh", "CO2_Mt", "CO2_Price_$/t", "OpCost_RepDays_$M", "OpCost_8760_$M", "OpCost_Diff_%"]
FULL_YEAR_UNIQUE_TEXT = ["Scenario"]
# Dispatch-dependent (identical in the submitted, HiGHS and GLPK runs except Corridor_Congested_h,
# which ranged 690-727 h for S1 and 815-847 h for S4):
FULL_YEAR_NONUNIQUE = [
    "Corridor_Congested_h", "Min_RM_%", "Min_RM_Date", "Min_RM_Hour", "Hours_Below_15%",
    "Shortfall_Dates", "Min_RM_if_Curtailed_%",
]  # fmt: skip

# --- Toy summary ----------------------------------------------------------------------------
TOY_UNIQUE = [
    "Alpha_%", "Total_Cost_$M", "New_Wire_MW", "New_Wind_A_MW", "New_Solar_MW", "New_Gas_MW",
    "New_Batt_A_MW", "New_Batt_B_MW", "CO2_kt", "CO2_Price_$/t", "PRM_Price_$/kWyr",
    "Avg_LMP_A", "Avg_LMP_B",
]  # fmt: skip
TOY_NONUNIQUE = ["Peak_DC_Shave_MW", "Curtail_%", "Max_Resid_MW"]

# Hourly dispatch files: only inputs and build-derived columns are unique.
HOURLY_UNIQUE_NUM = [
    "hour", "weight", "wire_cap_MW", "A_base_demand_MW", "A_dc_nominal_MW", "B_base_demand_MW", "B_dc_nominal_MW",
]  # fmt: skip
HOURLY_UNIQUE_TEXT = ["day"]

SUMMARY_FILES = [
    "michigan/core_baselines.csv", "michigan/core_summary.csv", "michigan/sens_alpha.csv",
    "michigan/sens_trans_cost.csv", "michigan/sens_co2_cap.csv", "michigan/sens_dc_scale.csv",
    "michigan/sens_batt_deep_decarb.csv",
]  # fmt: skip
VALIDATION_FILES = [
    "michigan/validation_prm_hours.csv", "michigan/validation_rep_days.csv", "michigan/validation_zone_split.csv",
]  # fmt: skip
HOURLY_FILES = [f"michigan/hourly_S{i}.csv" for i in range(1, 5)]


def unique_columns(rel_path, columns):
    """(numeric, text) UNIQUE columns of a result file that are present in `columns`."""
    if rel_path == "toy/toy_summary.csv":
        num, txt = TOY_UNIQUE, ["Scenario", "DC_Zone"]
    elif rel_path in SUMMARY_FILES:
        num, txt = SUMMARY_UNIQUE_NUM, SUMMARY_UNIQUE_TEXT
    elif rel_path in VALIDATION_FILES:
        num, txt = VALIDATION_UNIQUE_NUM, VALIDATION_UNIQUE_TEXT
    elif rel_path == "michigan/validation_full_year.csv":
        num, txt = FULL_YEAR_UNIQUE_NUM, FULL_YEAR_UNIQUE_TEXT
    elif rel_path in HOURLY_FILES:
        num, txt = HOURLY_UNIQUE_NUM, HOURLY_UNIQUE_TEXT
    else:
        raise KeyError(rel_path)
    return [c for c in num if c in columns], [c for c in txt if c in columns]


ALL_FILES = [
    "toy/toy_summary.csv",
    *SUMMARY_FILES,
    *VALIDATION_FILES,
    "michigan/validation_full_year.csv",
    *HOURLY_FILES,
]
