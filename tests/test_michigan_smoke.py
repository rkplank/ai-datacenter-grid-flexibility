"""Slow smoke test: the core Michigan S1 case reproduces the published results.

Run with:  pytest -m slow     (about 15-30 s with HiGHS)

UNIQUE quantities (cost, builds, wire, prices) must match the published values. The hourly
dispatch is NON-UNIQUE across solvers, so it is compared only with the committed snapshot,
which was produced by the same pinned solver (HiGHS via highspy 1.15.1).
"""

import pandas as pd
import pytest

from run_michigan import DC_MW, solve_and_verify
from src import extract_hourly_dispatch
from src.data_pipeline import load_michigan_data
from tests import unique_columns as U

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def s1():
    data = load_michigan_data()
    row, m, meta = solve_and_verify(data, "S1_StatusQuo", "B", DC_MW, 0.0, solver="appsi_highs", quiet=True)
    return data, row, m, meta


def test_core_s1_reproduces_published_cost(s1):
    _, row, _, meta = s1
    assert meta["solver"] == "appsi_highs"
    assert row["Total_Cost_$M"] == pytest.approx(4760.43, abs=0.01)
    assert row["New_Wire_MW"] == pytest.approx(5419.8, abs=0.1)
    assert row["CO2_Mt"] == pytest.approx(15.0, abs=1e-3)


def test_core_s1_unique_columns_match_committed(s1):
    _, row, _, _ = s1
    ref = pd.read_csv(U.RESULTS / "michigan" / "core_summary.csv").set_index("Scenario").loc["S1_StatusQuo"]
    for c in U.SUMMARY_UNIQUE_NUM:
        if c in ref.index and c in row:
            assert row[c] == pytest.approx(ref[c], abs=1e-6), c


def test_core_s1_dispatch_matches_pinned_snapshot(s1):
    data, _, m, meta = s1
    new = extract_hourly_dispatch(m, data, meta).reset_index(drop=True)
    ref = pd.read_csv(U.RESULTS / "michigan" / "hourly_S1.csv")
    assert list(new.columns) == list(ref.columns)
    num = [c for c in ref.columns if c != "day"]
    assert (new["day"].astype(str) == ref["day"].astype(str)).all()
    assert (new[num].astype(float) - ref[num].astype(float)).abs().max().max() < 1e-6
