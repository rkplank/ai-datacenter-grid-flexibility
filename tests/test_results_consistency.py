"""Fast checks on the committed results/ CSVs (no solver needed).

1. Every column of every result file is classified as UNIQUE, NON-UNIQUE or ignored metadata.
2. UNIQUE quantities (costs, builds, wire, dual prices, savings, breakeven, interaction) match
   the values in the submitted report to 1e-6 (tests/reference/submitted_unique/).
3. Internal consistency: check 6 holds in every S1-S4 block, the core case reappears unchanged
   in the sweeps, and the headline-findings script runs.
"""

import pandas as pd
import pytest

from tests import unique_columns as U

TOL = 1e-6


def _read(rel):
    return pd.read_csv(U.RESULTS / rel)


@pytest.mark.parametrize("rel", U.ALL_FILES)
def test_every_column_is_classified(rel):
    known = set(
        U.SUMMARY_UNIQUE_NUM + U.SUMMARY_UNIQUE_TEXT + U.SUMMARY_NONUNIQUE + U.IGNORED
        + U.VALIDATION_UNIQUE_NUM + U.VALIDATION_UNIQUE_TEXT + U.VALIDATION_NONUNIQUE
        + U.FULL_YEAR_UNIQUE_NUM + U.FULL_YEAR_UNIQUE_TEXT + U.FULL_YEAR_NONUNIQUE
        + U.TOY_UNIQUE + U.TOY_NONUNIQUE + ["Scenario", "DC_Zone"]
        + U.HOURLY_UNIQUE_NUM + U.HOURLY_UNIQUE_TEXT
    )  # fmt: skip
    df = _read(rel)
    if rel in U.HOURLY_FILES:  # hourly dispatch columns are non-unique by construction
        return
    unknown = [c for c in df.columns if c not in known]
    assert not unknown, f"{rel}: classify these columns in tests/unique_columns.py: {unknown}"


@pytest.mark.parametrize("rel", U.ALL_FILES)
def test_unique_quantities_match_submitted(rel):
    ref_path = U.REFERENCE / rel.replace("/", "__")
    ref = pd.read_csv(ref_path)
    df = _read(rel)
    num, txt = U.unique_columns(rel, df.columns)
    assert len(df) == len(ref), f"{rel}: row count changed"
    for c in txt:
        a, b = df[c].fillna("<NA>").astype(str), ref[c].fillna("<NA>").astype(str)
        assert (a == b).all(), f"{rel}: {c} differs: {a[a != b].tolist()} vs {b[a != b].tolist()}"
    for c in num:
        diff = (df[c].astype(float) - ref[c].astype(float)).abs().max()
        assert not diff > TOL, f"{rel}: {c} max |diff| = {diff}"


def test_check6_in_every_block():
    for rel in U.SUMMARY_FILES[1:]:
        df = _read(rel)
        key = df["Scenario"].str.extract(r"^(S\d)")[0]
        for start in range(0, len(df), 4):
            block = df.iloc[start : start + 4]
            if len(block) < 4 or list(key.iloc[start : start + 4]) != ["S1", "S2", "S3", "S4"]:
                continue
            c = dict(zip(key.iloc[start : start + 4], block["Total_Cost_$M"]))
            assert c["S2"] <= c["S1"] + 1e-2 and c["S4"] <= c["S3"] + 1e-2, f"{rel} rows {start}-{start + 3}"


def test_core_case_reappears_in_sweeps():
    core = _read("michigan/core_summary.csv").set_index("Scenario")["Total_Cost_$M"]
    co2 = _read("michigan/sens_co2_cap.csv")
    at15 = co2[co2["CO2_Cap_Mt"].astype(str) == "15.0"].set_index("Scenario")["Total_Cost_$M"]
    assert (at15.reindex(core.index) - core).abs().max() < TOL
    for rel in ("michigan/validation_prm_hours.csv", "michigan/validation_rep_days.csv"):
        v = _read(rel)
        key = "PRM_Hours" if "prm" in rel else "Rep_Days"
        sel = v[v[key].astype(str).isin(["all", "30"])].set_index("Scenario")["Total_Cost_$M"]
        assert (sel.reindex(core.index) - core).abs().max() < TOL, rel


def test_key_findings_script_runs(capsys):
    from src import key_findings

    key_findings.main()
    out = capsys.readouterr().out
    assert "breakeven" in out and "interaction" in out
