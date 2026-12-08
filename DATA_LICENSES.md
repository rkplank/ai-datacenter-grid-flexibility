# Data sources and licenses

The **code** in this repository is MIT-licensed (see `LICENSE`). The MIT license does **not**
apply to the third-party data in `data/raw/`, which stays under its original terms. Derived
files in `data/processed/` and `results/` are produced from those inputs; please credit the
original sources if you reuse them.

| File(s) in `data/raw/` | Source | Terms | Cite |
|---|---|---|---|
| `needs_v6.xlsx` | U.S. EPA, National Electric Energy Data System (NEEDS) v6, Power Sector Modeling Platform | U.S. Government work (public domain in the U.S.) | U.S. EPA (2024). *NEEDS v6*. |
| `MISO-0027.csv` | Ruggles et al., *EIA Cleaned Hourly Electricity Demand Data* v1.4 (Zenodo), built from EIA Form 930 | **CC BY 4.0** (attribution required) | Ruggles, T.H., Farnham, D.J., Tong, D. et al. (2020). *Sci Data* 7, 155. doi:10.1038/s41597-020-0483-x; dataset doi:10.5281/zenodo.14768167 |
| `nsrdb_2023_zone{A,B}.csv` (+ `.meta.json`) | NREL/NLR National Solar Radiation Database (NSRDB) PSM4, 2023 | Publicly available NREL data; attribution requested. *Verify current NSRDB terms before redistributing.* | NREL (2024). *NSRDB PSM4*. https://nsrdb.nlr.gov/ |
| `wtk_2023_zone{A,B}.csv` | NREL/NLR WIND Toolkit, Bias-Corrected HRRR (BC-HRRR), 100 m, 2023 | Publicly available NREL data; attribution requested. *Verify current terms before redistributing.* | Buster, G., et al. (2024). doi:10.25984/2480349 |
| `ATBe_subset.csv` (subset of `ATBe.csv`) | NREL 2024 Annual Technology Baseline (ATB), electricity | Published by NREL via OEDI; *check the OEDI record's license (CC BY 4.0 at time of writing) before redistributing.* | Mirletz, B., et al. / NREL (2024). doi:10.25984/2377191 |

## Notes

- `ATBe.csv` (~94 MB) is **not** committed. `data/raw/ATBe_subset.csv` holds only the rows the
  pipeline reads. `python src/fetch_atb.py` downloads the full file.
- `MISO-0027.csv` is the only file used from the ~0.9 GB Zenodo archive. See the README for how
  to re-download it and check its SHA-256.
- Weather files were downloaded with `src/fetch_weather.py`. It reads API credentials only from
  the `NLR_API_KEY` / `NLR_EMAIL` environment variables, and no credentials are stored in this
  repository.
