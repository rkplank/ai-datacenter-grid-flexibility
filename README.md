# AI Data Centers on a Decarbonizing Grid: Siting vs. Flexibility in Michigan (2030)

A two-zone capacity-expansion linear program (Pyomo + HiGHS) that asks whether a 2 GW AI data
center saves more system cost by **moving** (rural siting near wind) or by **shifting** (flexible
training load) in a CO2-capped 2030 Michigan grid.

![Core results: savings vs. S1 and new capacity by technology](results/michigan/figures/fig1_core_2x2.png)

*Core 2x2 under a 15 Mt CO2/yr cap. S1: urban rigid; S2: urban, ±20% flexible; S3: rural rigid; S4: rural flexible.*

## Key findings

All figures are in 2022$ and come from `results/michigan/*.csv`. To re-derive them, run `python -m src.key_findings`.

- **Flexibility vs. siting vs. both.** Against a $4,760M/yr status quo, ±20% temporal
  flexibility saves **$67.7M/yr**, rural siting saves **$100.0M/yr**, and doing both saves
  **$159.5M/yr**.
- **The levers are near-additive, and the sign of the interaction depends on policy.** Joint
  savings fall **$8.2M/yr** short of the sum of the parts at the 15 Mt cap (mild substitutes).
  Under a 5 Mt cap with a 30% battery ITC they exceed it by **$5.9M/yr** (complements).
- **Per megawatt, flexibility is worth about 3x siting.** Shifting 400 MW is worth
  $149k–$169k per MW-yr, against $50k per MW-yr for relocating 2,000 MW. Siting wins in total
  only because it moves five times the megawatts. At 15 Mt, flexibility avoids 499 MW of new
  gas combined cycle. At 5 Mt, it displaces about 1,190 MW of 4-hour batteries.
- **Wire-cost breakeven: $32.7k/MW-yr.** Above that corridor-expansion cost, rigid rural siting
  (S3) beats flexible urban compute (S2). At $150k/MW-yr, S3 wins by $219M/yr.
- **Decarbonization creates the siting value.** Without a CO2 cap, rural siting saves only
  **$1.3M/yr**, because local gas serves Detroit. Under the 15 Mt cap it saves **$100.0M/yr**,
  and joint savings grow to $271.5M/yr at 11.5 Mt.

![Jul 28 binding reserve-margin day: S1 vs. S4 dispatch, corridor flow and AI load](results/michigan/figures/fig2_peak_day_dispatch.png)

*Jul 28, the binding reserve-margin day (h20), in S1 (urban rigid) vs. S4 (rural flexible):
dispatch, corridor flow vs. built limit (7.92 vs. 5.92 GW), and AI campus load. The LP has
alternative optima, so the S4 load-shift shape in this figure can differ from the one in
[docs/report.pdf](docs/report.pdf) at identical cost, with the same 400 MW cut at the binding
Jul 28 h20 hour (see the [Reproducibility note](#reproducibility-note)).*

## What I built

- **Two-zone LP capacity expansion model** (`src/model.py`). A rural wind and solar hub (Zone A:
  northern, central and Thumb counties, including Ludington) and an urban load center (Zone B:
  eight Southeast Michigan counties around Detroit and Ann Arbor). The model co-optimizes new wind, solar, gas CC/CT and 4-hour batteries with hourly
  dispatch, and minimizes annualized investment plus operating cost under an annual CO2 cap.
  Because it is a pure LP, its dual prices (LMPs, capacity price, CO2 price) are exact.
- **Continuous transmission expansion** of the A-B corridor, which starts at 2,500 MW and costs
  $50k/MW-yr to expand.
- **Reliability constraints**: a 15% planning reserve margin and a Zone B local clearing
  requirement, both enforced in **every modeled hour**. This lets the binding stress hour
  emerge from the build rather than be fixed in advance.
- **Existing and new storage**: the 2,186 MW / 8-hour Ludington pumped-storage plant plus
  candidate Li-ion batteries. State of charge is cyclic within each day, with a symmetric √RTE
  efficiency loss on charge and discharge.
- **Shiftable AI load**: a 2 GW campus whose training load can move ±α within each day while
  daily energy stays constant.
- **30 representative days**: 28 Ward-clustered medoids plus the two extreme days (peak demand,
  peak net load), weighted to 365 days and built from time-synchronous 2023 demand, solar and
  wind data.
- **Real-data pipeline** (`src/data_pipeline.py`). EPA NEEDS fleet (with 2029 coal retirements
  applied), EIA-930 demand scaled to MISO LRZ 7, pvlib single-axis-tracking solar from NSRDB,
  power-curve wind from the WIND Toolkit, and NREL ATB 2024 costs.

## Validation

- **Six automated checks on every solve** (`src/verify.py`): zero balance residual and zero
  unserved energy; corridor limits with one-direction flow; no simultaneous storage
  charge/discharge; daily AI energy neutrality; CO2 and curtailment accounting; flexibility
  never raises cost. All 66 Michigan runs and the toy cases pass.
- **Analytic toy system** (`run_toy.py`, `tests/test_toy.py`). On a 1/10-scale system with a
  known optimum, the Zone B − Zone A LMP spread × 8,760 h equals the wire cost, and rural
  siting cuts new wire one-for-one with campus size. In the Michigan core case the S1 spread is
  $5.71/MWh × 8,760 h = $50.0k/MW-yr, which matches the wire cost.
- **Reserve-margin hours**: enforcing the margin in the 48 extreme-day hours or in all 720
  modeled hours gives identical costs and savings.
- **Representative-day convergence**: S1 cost rises 2.9% from 10 to 20 days but only 0.3% from
  20 to 30, and joint savings span only $4.5M/yr ($155.0M, $157.5M, $159.5M).
- **Full-year check**: dispatching the S1 and S4 builds over all 8,760 hours meets the 15 Mt cap
  with zero unserved energy. Every hour keeps a 15% margin once the S4 campus curtails 400 MW
  in its tightest hours (in the pinned run: Jul 28 h20 and Aug 24 h20–21; these hours depend on
  dispatch).
- **Zone split**: a 47/53 split (population share) instead of 40/60 moves every saving by less
  than $0.5M/yr.
- **Solver cross-check**: GLPK and HiGHS agree on the objective to about 1e-15 (relative) and on
  the CO2, reserve and LCR prices to within 1e-9.

### Reproducibility note

The LP has **alternative optima**. Costs, capacity builds, new wire, dual prices and every
saving, breakeven and interaction derived from them are unique, and they reproduce exactly
across solvers. Hourly dispatch is not unique, and neither are quantities computed from it
(energy by resource, storage cycling, intraday load-shift patterns, corridor flows): these can
differ between GLPK, HiGHS or solver versions at the same total cost. This repository pins
HiGHS (`appsi_highs`), which is deterministic run to run, and the committed `results/` come from
that solver. `tests/test_results_consistency.py` checks unique quantities against the published
values and hourly outputs only against the pinned snapshot.

## Repository layout

```
run_toy.py              toy 2x2, six checks, HiGHS-vs-GLPK cross-check
run_michigan.py         uncapped baselines + core 15 Mt 2x2 + hourly dispatch
run_sensitivities.py    alpha, wire cost (+ exact breakeven), CO2 cap, campus size, battery ITC
run_validation.py       reserve-margin hours, 10/20/30 rep days, 8,760-h check, zone split
run_all.py              everything above, then figures and key findings
src/
  model.py              solve_michigan_cem(): data-agnostic Pyomo LP; extract_hourly_dispatch()
  verify.py             automated checks and summary rows
  data_pipeline.py      data/raw -> data/processed; load_michigan_data()
  toy_data.py           1/10-scale two-zone test system
  plots.py              report figures (results/michigan/figures/)
  slide_assets.py       presentation graphics (results/michigan/slide_assets/)
  key_findings.py       prints every headline number in this README from the CSVs
  fetch_atb.py          downloads the full NREL ATB CSV (not committed; 94 MB)
  fetch_weather.py      documents the NSRDB / WIND Toolkit downloads (API key via env vars)
  inspect_raw.py        raw-file schema inspection
data/raw/               source data (see DATA_LICENSES.md)
data/processed/         model inputs written by the pipeline
results/                CSV outputs and figures
tests/                  pytest suite (fast toy tests + slow Michigan smoke test)
docs/report.pdf         full project report
```

## Quick start

```bash
conda env create -f environment.yml      # or: pip install -r requirements.txt (Python 3.12)
conda activate ioe491

python run_toy.py              # toy model + checks                  (~5 s)
python run_michigan.py         # core Michigan cases                 (~1 min)
python run_sensitivities.py    # 60 sweep runs + breakeven bisection (~6-12 min)
python run_validation.py       # validation runs                     (~3-8 min)
python -m src.plots            # figures                             (~10 s)
python -m src.key_findings     # headline numbers from the CSVs
# or simply: python run_all.py
```

`python src/data_pipeline.py` rebuilds `data/processed/` from `data/raw/`; it is deterministic.
On Windows, **activate** the conda environment rather than calling its `python.exe` directly:
the MKL DLLs used by numpy and matplotlib, and `glpsol`, live in `Library/bin`, which only
activation puts on PATH. GLPK is optional and is used only for the cross-check.

## Tests

```bash
pytest              # fast: toy S1-S4 + analytic properties + result-consistency checks (~10 s)
pytest -m slow      # adds a full Michigan S1 solve that must reproduce $4,760.43M/yr
```

CI (`.github/workflows/tests.yml`) runs the fast tests on Ubuntu with Python 3.12 and HiGHS.

## Data sources and licenses

Code is MIT-licensed. Data keeps its original terms; see [DATA_LICENSES.md](DATA_LICENSES.md).

| Input | Source |
|---|---|
| Existing fleet | U.S. EPA NEEDS v6 |
| Hourly demand | Ruggles et al., *EIA Cleaned Hourly Electricity Demand Data* v1.4 (Zenodo, CC BY 4.0), `MISO-0027.csv` |
| Solar | NREL NSRDB PSM4 (2023) + pvlib |
| Wind | NREL WIND Toolkit BC-HRRR, 100 m (2023) |
| Costs | NREL ATB 2024 (2030, Moderate, Market) |

**Getting the demand file.** `data/raw/MISO-0027.csv` is the only file used from the
~0.9 GB Zenodo archive (doi:10.5281/zenodo.14768167). Download the v1.4 archive and copy
`data/release_2025_Jan_include_subregions/subregions_and_balancing_authorities/MISO-0027.csv`
into `data/raw/`. It covers 2020–2024 with columns `date_time, raw demand (MW), category,
cleaned demand (MW)`. Check the copy against
SHA-256 `001fd537e1a15e1504e5a9cf3a7afc7edce7c0ff18464931d0497c3f5495f8bb`.

**Getting the ATB file.** `python src/fetch_atb.py` downloads the full `ATBe.csv` (SHA-256
verified). The pipeline itself needs only the committed `data/raw/ATBe_subset.csv`.

## Limitations

- **No unit commitment**: no start-up costs, minimum loads or ramp limits, so operating costs
  and the value of flexibility for ramping are understated.
- **No retirement decisions and no fixed O&M on existing units**, so existing plants such as
  Monroe 1–2 count as free firm capacity.
- **Islanded LRZ 7**: no trade with neighboring zones, which inflates extreme-case prices
  (about $1,750/t CO2 at 5 Mt).
- **Stylized 10 GW cap on new Thumb wind**. It binds in all core 15 Mt runs and at every tighter
  cap, though not at 20 Mt. At 11.5 Mt and below it pushes the model toward batteries and a
  much higher CO2 price.
- **Perfect foresight, independent representative days**: no multi-day storage carry-over and
  perfectly known weather and workloads.
- **Two zones and continuous transmission**: no congestion within Metro Detroit or the Thumb,
  and no lumpiness in 345 kV builds.
- Data-center costs outside the power system (fiber, land, water, idle GPU capital for
  flexibility) are excluded, so the savings are upper bounds on what siting or flexibility
  would be worth to a developer.

## Full report

[docs/report.pdf](docs/report.pdf): 7 pages covering the formulation, data, results, sensitivity
analysis, validation and policy discussion.

## Context

Developed as a term project for IOE 491 (Computational Modeling for Decarbonizing Energy
Systems), University of Michigan, Fall 2026.

## Author

Regan Plank · rplank@umich.edu · GitHub: [rkplank](https://github.com/rkplank)
