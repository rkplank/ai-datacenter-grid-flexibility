"""Download the full NREL 2024 ATB electricity CSV (ATBe.csv, ~94 MB) into data/raw/.

The repository ships only data/raw/ATBe_subset.csv: the 2030 Moderate-scenario rows for the
four candidate technologies, which is everything data_pipeline.py reads. Run this script only
to inspect other ATB rows or to rebuild the subset from the original file.

Source: NREL Annual Technology Baseline 2024 (v3.0.0) on the Open Energy Data Initiative
(OEDI) data lake. doi:10.25984/2377191

Usage:  python src/fetch_atb.py [--force] [--make-subset]
"""

import argparse
import hashlib
import shutil
import urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
URL = "https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv"
SHA256 = "beb07e64aa4d43a9388fc75d19912bc13e1a30e0effa8bd593c0a3e5bba59302"
SUBSET_TECHS = ["LandbasedWind", "UtilityPV", "NaturalGas_FE", "Utility-Scale Battery Storage"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(dest, force=False):
    if dest.exists() and not force:
        print(f"{dest} already exists (use --force to re-download)")
    else:
        tmp = dest.with_suffix(".part")
        print(f"Downloading {URL}\n  -> {dest}")
        with urllib.request.urlopen(URL) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        tmp.replace(dest)
    digest = sha256(dest)
    if digest != SHA256:
        raise SystemExit(f"SHA-256 mismatch for {dest}: {digest} (expected {SHA256})")
    print(f"SHA-256 verified: {digest}")


def make_subset(full, out):
    """Rebuild ATBe_subset.csv (2030, Moderate, candidate technologies; original row order)."""
    import pandas as pd

    a = pd.read_csv(full, index_col=0, low_memory=False)
    s = a[
        (a["core_metric_variable"].astype(str) == "2030")
        & (a["scenario"] == "Moderate")
        & a["technology"].isin(SUBSET_TECHS)
    ]
    s.to_csv(out, lineterminator="\n")
    print(f"Wrote {out} ({len(s):,} of {len(a):,} rows)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="re-download even if the file exists")
    ap.add_argument("--make-subset", action="store_true", help="also rebuild ATBe_subset.csv")
    args = ap.parse_args()
    full = RAW / "ATBe.csv"
    download(full, force=args.force)
    if args.make_subset:
        make_subset(full, RAW / "ATBe_subset.csv")


if __name__ == "__main__":
    main()
