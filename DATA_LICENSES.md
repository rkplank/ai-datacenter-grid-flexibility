# Data sources and licenses

The **code** in this repository is MIT-licensed (see `LICENSE`). The MIT license does **not**
apply to the third-party data in `data/raw/`, which stays under its original terms. Derived
files in `data/processed/` and `results/` are produced from those inputs; please credit the
original sources if you reuse them.

| File(s) in `data/raw/` | Source | Terms | Cite |
|---|---|---|---|
| `needs_v6.xlsx` | U.S. EPA, National Electric Energy Data System (NEEDS) v6, Power Sector Modeling Platform | U.S. Government work (public domain in the U.S.) | U.S. EPA (2024). *NEEDS v6*. |
| `MISO-0027.csv` | Ruggles et al., *EIA Cleaned Hourly Electricity Demand Data* v1.4 (Zenodo), built from EIA Form 930 | **CC BY 4.0** (attribution required) | Ruggles, T.H., Farnham, D.J., Tong, D. et al. (2020). *Sci Data* 7, 155. doi:10.1038/s41597-020-0483-x; dataset doi:10.5281/zenodo.14768167 |
| `nsrdb_2023_zone{A,B}.csv` (+ `.meta.json`) | NREL/NLR National Solar Radiation Database (NSRDB) PSM4, 2023 | **CC BY 3.0 US** per the AWS Open Data Registry entry (see note 1); NLR disclaimer also applies (see note 4) | NREL (2024). *NSRDB PSM4*. https://nsrdb.nlr.gov/ ; accessed via https://registry.opendata.aws/nrel-pds-nsrdb/ |
| `wtk_2023_zone{A,B}.csv` | NREL/NLR WIND Toolkit, Bias-Corrected HRRR (BC-HRRR), 100 m, 2023 | **CC BY 4.0** per the OEDI dataset record; the AWS registry lists the same bucket as CC BY 3.0 US (see note 2) | Buster, G., et al. (2024). *Bias Corrected NOAA HRRR Wind Resource Data for Grid Integration Applications.* NREL. doi:10.25984/2480349 |
| `ATBe_subset.csv` (subset of `ATBe.csv`) | NREL 2024 Annual Technology Baseline (ATB), electricity | **CC BY 4.0** per the OEDI dataset record (see note 3) | Mirletz, B., et al. (2024). *2024 Annual Technology Baseline (ATB) Cost and Performance Data for Electricity Generation Technologies.* NREL. doi:10.25984/2377191 |

## NREL/NLR terms: sources checked (December 2026)

NREL is now also branded NLR; the old `nrel.gov` hosts no longer resolve, so the `nlr.gov`
equivalents are cited.

1. **NSRDB.** The AWS Open Data Registry entry (https://registry.opendata.aws/nrel-pds-nsrdb/)
   lists the license as "Creative Commons Attribution 3.0 United States License".
   https://nsrdb.nlr.gov/ itself shows no terms of use.
2. **WIND Toolkit BC-HRRR.** The OEDI record that the DOI resolves to
   (https://data.openei.org/submissions/6218) lists the license as CC BY 4.0
   (https://creativecommons.org/licenses/by/4.0/). The AWS registry entry for the same bucket
   (https://registry.opendata.aws/nrel-pds-wtk/) lists "Creative Commons Attribution 3.0 United
   States License". **This is ambiguous:** the two official pages give different CC versions.
   Both are attribution licenses that allow redistribution, so the citation above is given in
   either case. The WIND Toolkit page (https://www.nlr.gov/grid/wind-toolkit.html) gives
   citations but no license.
3. **ATB 2024.** The OEDI record the DOI resolves to (https://data.openei.org/submissions/6006)
   lists the license as CC BY 4.0. https://atb.nlr.gov/ says the datasets "are freely
   available" and states no other license.
4. **NLR disclaimer** (https://www.nlr.gov/disclaimer.html). It asks users of NLR data to
   credit "the U.S. Department of Energy (DOE)/NLR/ALLIANCE in any publication", to keep the
   notice in copies, not to use those names for endorsement, and it contains an indemnity
   clause. **It is unclear** whether it covers data hosted on AWS or OEDI rather than on NLR's
   own servers. In either case, this repository credits the U.S. Department of Energy (DOE)/NLR/ALLIANCE
   as the source of the NSRDB, WIND Toolkit and ATB data.
5. None of these pages explicitly addresses redistributing **subsets** of the data; the
   files here are small subsets shared under the CC attribution licenses named above. This
   is a good-faith reading of the published terms, not legal advice.

## Notes

- `ATBe.csv` (~94 MB) is **not** committed. `data/raw/ATBe_subset.csv` holds only the rows the
  pipeline reads. `python src/fetch_atb.py` downloads the full file.
- `MISO-0027.csv` is the only file used from the ~0.9 GB Zenodo archive. See the README for how
  to re-download it and check its SHA-256.
- Weather files were downloaded with `src/fetch_weather.py`. It reads API credentials only from
  the `NLR_API_KEY` / `NLR_EMAIL` environment variables, and no credentials are stored in this
  repository.
