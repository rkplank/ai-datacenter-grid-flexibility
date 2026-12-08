"""Stage 2A: fetch 2023 hourly Michigan weather (NSRDB PSM4 solar + WTK BC-HRRR wind).

Credentials are read from the environment (or a gitignored .env in the project root):
    NLR_API_KEY   developer.nlr.gov API key
    NLR_EMAIL     email registered with that key

Usage:
    python src/fetch_weather.py              # fetch anything missing, then summarize
    python src/fetch_weather.py --force      # re-download everything
    python src/fetch_weather.py --summary    # only summarize existing files
"""

import argparse
import io
import json
import os
import sys
from pathlib import Path

import pandas as pd
import requests

try:  # use the Windows certificate store (fixes CERTIFICATE_VERIFY_FAILED behind
    import truststore  # HTTPS-inspecting antivirus/proxies); pip install truststore

    truststore.inject_into_ssl()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
YEAR = 2023

SITES = {
    "zoneA": {"name": "Thumb Wind/Solar Hub (Huron County)", "lat": 43.80, "lon": -83.00},
    "zoneB": {"name": "SE Michigan Urban Hub (Ann Arbor/Detroit)", "lat": 42.28, "lon": -83.74},
}

WTK_BASE = "https://developer.nlr.gov/api/wind-toolkit/v2/wind/"
WTK_ENDPOINTS = [
    "wtk-bchrrr-v1-0-0-download.csv",  # BC-HRRR CONUS, 2015-2023
    "wtk-hrrr-met-toolkit-v1-0-0-download.csv",  # fallback
]
WTK_ATTRS = ["windspeed_100m"]


# ---------------------------------------------------------------- credentials
def load_dotenv(path=ROOT / ".env"):
    """Minimal .env reader (KEY=VALUE lines); never overrides real env vars."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def get_credentials():
    load_dotenv()
    key, email = os.environ.get("NLR_API_KEY"), os.environ.get("NLR_EMAIL")
    if not key or not email:
        missing = [n for n, v in (("NLR_API_KEY", key), ("NLR_EMAIL", email)) if not v]
        sys.exit(
            f"Missing {', '.join(missing)}. Either create a .env in {ROOT} with\n"
            "  NLR_API_KEY=your_key\n  NLR_EMAIL=you@example.edu\n"
            "or run (Git Bash):\n"
            "  NLR_API_KEY='your_key' NLR_EMAIL='you@example.edu' \\\n"
            "    python src/fetch_weather.py   (inside the activated ioe491 env)"
        )
    return key, email


def _redact(text, key):
    return text.replace(key, "***") if key else text


# ---------------------------------------------------------------- solar
def fetch_nsrdb(zone, site, key, email, force=False):
    out = RAW / f"nsrdb_{YEAR}_{zone}.csv"
    if out.exists() and not force:
        print(f"[skip] {out.name} exists")
        return out
    from pvlib.iotools import get_nsrdb_psm4_aggregated

    print(f"[NSRDB] {zone} ({site['lat']}, {site['lon']}) ...", flush=True)
    try:
        data, meta = get_nsrdb_psm4_aggregated(
            site["lat"],
            site["lon"],
            key,
            email,
            year=YEAR,
            time_step=60,
            utc=False,
            leap_day=False,
            timeout=120,
        )
    except Exception as e:  # pvlib/requests errors can echo the request URL
        raise RuntimeError(_redact(f"NSRDB request failed for {zone}: {e}", key)) from None
    data.index.name = "time_local_standard"
    data.to_csv(out)
    out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2, default=str))
    print(f"[NSRDB] saved {out.name}: {len(data)} rows")
    return out


# ---------------------------------------------------------------- wind
def fetch_wtk(zone, site, key, email, force=False):
    out = RAW / f"wtk_{YEAR}_{zone}.csv"
    if out.exists() and not force:
        print(f"[skip] {out.name} exists")
        return out
    params = {
        "api_key": key,
        "email": email,
        "wkt": f"POINT({site['lon']:.2f} {site['lat']:.2f})",
        "names": str(YEAR),
        "interval": "60",
        "utc": "false",
        "leap_day": "false",
        "attributes": ",".join(WTK_ATTRS),
    }
    errors = []
    for ep in WTK_ENDPOINTS:
        print(f"[WTK] {zone} via {ep} ...", flush=True)
        try:
            r = requests.get(WTK_BASE + ep, params=params, timeout=300)
        except requests.RequestException as e:
            errors.append(_redact(f"{ep}: {e}", key))
            continue
        if r.ok and r.text and not r.text.lstrip().startswith("{"):
            out.write_text(r.text)
            print(f"[WTK] saved {out.name} from {ep} ({len(r.text) / 1e3:.0f} kB)")
            return out
        errors.append(f"{ep}: HTTP {r.status_code} {_redact(r.text[:400], key)}")
    raise RuntimeError(f"WTK fetch failed for {zone}:\n  " + "\n  ".join(errors))


# ---------------------------------------------------------------- summaries
def read_wtk(path):
    """WTK CSV: 2 metadata lines, then a header row starting with 'Year'."""
    lines = Path(path).read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("Year"))
    df = pd.read_csv(io.StringIO("\n".join(lines[start:])))
    df.index = pd.to_datetime(df[["Year", "Month", "Day", "Hour", "Minute"]])
    return df, lines[:start]


def summarize():
    print("\n" + "=" * 80 + f"\nWEATHER {YEAR} SANITY CHECKS\n" + "=" * 80)
    for zone in SITES:
        p = RAW / f"nsrdb_{YEAR}_{zone}.csv"
        if p.exists():
            d = pd.read_csv(p, index_col=0, parse_dates=True)
            g = d["ghi"]
            print(
                f"{p.name}: rows={len(d)}, {d.index.min()} -> {d.index.max()}, "
                f"NaN(ghi)={g.isna().sum()}, GHI min/mean/max = "
                f"{g.min():.0f}/{g.mean():.1f}/{g.max():.0f} W/m2, "
                f"annual GHI={g.sum() / 1e3:.0f} kWh/m2"
            )
            print(f"    columns: {list(d.columns)}")
        else:
            print(f"{p.name}: MISSING")
        p = RAW / f"wtk_{YEAR}_{zone}.csv"
        if p.exists():
            d, meta = read_wtk(p)
            col = next(c for c in d.columns if "100m" in c)
            w = d[col]
            print(
                f"{p.name}: rows={len(d)}, {d.index.min()} -> {d.index.max()}, "
                f"NaN={w.isna().sum()}, {col} min/mean/max = "
                f"{w.min():.2f}/{w.mean():.2f}/{w.max():.2f}"
            )
            print(f"    metadata: {' | '.join(meta)[:200]}")
        else:
            print(f"{p.name}: MISSING")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--summary", action="store_true")
    args = ap.parse_args()
    if not args.summary:
        key, email = get_credentials()
        RAW.mkdir(parents=True, exist_ok=True)
        failures = []
        for zone, site in SITES.items():
            for fn in (fetch_nsrdb, fetch_wtk):
                try:
                    fn(zone, site, key, email, force=args.force)
                except Exception as e:
                    failures.append(str(e))
                    print(f"[ERROR] {e}")
        if failures:
            print(f"\n{len(failures)} download(s) failed (see above).")
    summarize()


if __name__ == "__main__":
    main()
