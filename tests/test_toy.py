"""Fast tests: the 1/10-scale two-zone toy system (S1-S4) solved with HiGHS.

verify_and_summarize() raises on any failure of checks 1-5; check 6 is the cost
ranking asserted inside run_toy.run_matrix(). On top of that, two analytic
properties of the LP optimum are tested.
"""

import pandas as pd
import pytest

from run_toy import DC_MW, run_matrix
from src import build_toy_data

HOURS_PER_YEAR = 8760


@pytest.fixture(scope="module")
def toy():
    data = build_toy_data()
    df = run_matrix(data, solver_name="appsi_highs")  # checks 1-6 raise on failure
    return data, df.set_index("Scenario")


def test_all_four_scenarios_solve_with_highs(toy):
    _, df = toy
    assert list(df.index) == ["S1_StatusQuo", "S2_TempFlex", "S3_SpatialA", "S4_JointFlexA"]
    assert (df["Max_Resid_MW"] < 1e-5).all()


def test_check6_flexibility_and_siting_never_raise_cost(toy):
    _, df = toy
    c = df["Total_Cost_$M"]
    assert c["S2_TempFlex"] <= c["S1_StatusQuo"] + 1e-4
    assert c["S4_JointFlexA"] <= c["S3_SpatialA"] + 1e-4
    assert c["S4_JointFlexA"] <= c["S1_StatusQuo"] + 1e-4


def test_day_weights_cover_one_year(toy):
    data, _ = toy
    assert sum(data["day_weights"].values()) * len(data["hours"]) == pytest.approx(HOURS_PER_YEAR)


@pytest.mark.parametrize("scenario", ["S1_StatusQuo", "S2_TempFlex", "S3_SpatialA", "S4_JointFlexA"])
def test_lmp_spread_times_8760_equals_wire_cost(toy, scenario):
    """With the corridor expanded, the Zone B - Zone A average LMP spread x 8,760 h must
    recover the marginal wire cost ($/MW-yr). Averages in the summary are rounded to
    0.01 $/MWh, so allow 1%."""
    data, df = toy
    row = df.loc[scenario]
    assert row["New_Wire_MW"] > 0
    spread_value = (row["Avg_LMP_B"] - row["Avg_LMP_A"]) * HOURS_PER_YEAR
    assert spread_value == pytest.approx(data["trans_inv_cost"], rel=0.01)


def test_rural_siting_cuts_wire_one_for_one(toy):
    """Moving the rigid campus from Zone B to Zone A removes exactly DC_MW of new wire."""
    _, df = toy
    saved = df.loc["S1_StatusQuo", "New_Wire_MW"] - df.loc["S3_SpatialA", "New_Wire_MW"]
    assert saved == pytest.approx(DC_MW, abs=1e-3)


def test_matches_committed_toy_summary(toy):
    """Toy builds and costs reproduce results/toy/toy_summary.csv."""
    from tests.unique_columns import ROOT, TOY_UNIQUE

    _, df = toy
    ref = pd.read_csv(ROOT / "results" / "toy" / "toy_summary.csv").set_index("Scenario")
    for col in TOY_UNIQUE:
        assert df[col].to_numpy() == pytest.approx(ref[col].to_numpy(), abs=1e-6), col
