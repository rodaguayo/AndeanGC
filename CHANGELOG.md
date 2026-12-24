# Changelog

---

## v1.4 — 2026-12-24

- **Breaking** — basins selected by RGI v7.0 glacier cover (> 0.1%) instead of RGI v6.0: 17 gauges removed, 17 added.
- **Breaking** — `glacier_cover_RGI60` removed from `AndeanGC_metadata.csv`; `glacier_cover_RGI70` is the only glacier cover.
- **Changed** — `glacier_dhdt` from the Hugonnet et al. (2021) gridded dh/dt over RGI v7.0 ice (850 kg/m³), `glacier_dhdt_err` from their RGI v6.0 per-glacier errors; ice without data takes its glacier's mean.
- **Breaking** — `glacier_volume_M22` and `glacier_volume_F19` replaced by `glacier_volume` and `glacier_volume_err` (IceBoost v2 per-glacier volumes on RGI v7.0 outlines).
- **Changed** — `dams_count` counts reservoirs > 100 hm³ (GDAT `Volume_Rep`, else `Volume_Con`) as documented.
- **Changed** — `AndeanGC_climate.csv`: zero-filled or partial cell-years (< 10% of the cell's median) count as missing.
- **Changed** — PMET-obs gauges, 2020-03-31 to 2020-06-06: DGA flow replaces the release's shifted Chilean columns.
- **Changed** — `high_q_dur` and `low_q_dur` are NaN, not 0, for gauges with no high- or low-flow events.
- **Changed** — only gaps of ≤ 2 days inside a record are interpolated, and `days_w_data` counts observations only.
- **Changed** — rasters clipped to the basins' bounding box padded by one cell.
- **Changed** — `*_cover`: forest is CGLOPS classes 111–126 only, and open sea is left out of the basin area.
- **Changed** — SENAMHI gaps filled from CAMELS-PE v2.0 (`flow_obs_m3s`); filled values agree within rounding.
- **Changed** — SENAMHI stations with several workbooks are combined (SENAMHI first, then longest record) instead of keeping the first file; Cahua uses the Statkraft record only, about 40% lower.
- **Changed** — La Capilla (`P00000031`): SENAMHI record recovered for 1950–1980, CAMELS-PE v2.0 only from 1981.
- **Changed** — broken "Nº" in the names of `A00001816`, `A00002217` and `A00002822` corrected.

---

## v1.3 — 2026-12-18

- **Added** — `AndeanGC_climate.csv`: mean annual precipitation, actual and potential evaporation (1996–2025) per catchment from 20 pRecipe v10 and 10 evapoRe v12 products, beside the primary `prcp_mean_ERA5CHELSA` and `et_mean_GLEAM` (new stage `09_climate_products.ipynb`).
- **Breaking** — reference period moved from 1990–2019 to 1996–2025: every climate attribute in `AndeanGC_metadata.csv` and every signature in `AndeanGC_signatures.csv` changes value.
- **Changed** — `glacier_dhdt` built from the Hugonnet et al. (2021) per-glacier rates weighted by RGI v6.0 area in the basin, not the gridded dh/dt. Unit corrected to mm w.e./year.
- **Added** — `glacier_dhdt_err`: 1σ error of `glacier_dhdt` from the Hugonnet et al. (2021) per-glacier errors, aggregated the same way.
- **Breaking** — `climate/historical/AndeanGC_ep_ERA5.parquet` renamed `AndeanGC_pet_ERA5.parquet`; it, `pet_mean_ERA5` and `aridity_ERA5CHELSA` now use ERA5's own potential evaporation instead of Hargreaves–Samani from ERA5 temperature.

---

## v1.2.1 — 2026-11-16

- **Breaking** — ERA5 precipitation corrected with CHELSA V2.1 monthly factors 
- **Changed** — `runoff_ratio` and `stream_elas` use the corrected precipitation.

---

## v1.2 — 2026-10-26

- **Changed** — streamflow period extended to 2025 (`period_q`).
- **Changed** — SENAMHI gaps filled from CAMELS-PE observed flow at the co-located gauges (published values kept).
- **Added** — `data_dictionary.csv`: file, description, unit and source of every published variable.
- **Breaking** — `AndeanGC_data.csv` (raw streamflow) is no longer published; use `AndeanGC_data_qc.csv`.
- **Breaking** — `low_prec_freq_ERA5` and `high_prec_freq_ERA5` are now days per year (CAMELS definition); they held total days over event days.
- **Changed** — SNHI records re-downloaded in full (`tools/download_snhi.py`): extended to 2025, gaps filled, full precision, some provider revisions.
- **Added** — Zongo glacier gauge (Bolivia, GLACIOCLIM), id `B00000001`.
- **Changed** — signatures north of 20°S and south of 45°S use a September–August water year (new column `sig_wy_start_month`); their `hfd_mean` moves ~3–4 months later.

---

## v1.1 — 2026-09-08

- **Changed** — historical ERA5 climate now runs 1960–2025.
- **Added** — `AndeanGC_signatures.csv`: the CAMELS hydrological signature set over the 1990–2019 reference period
- **Added** — `glacier_cover_RGI70` in `AndeanGC_metadata.csv`, beside `glacier_cover_RGI60`; RGI v6.0 still selects the basins.
- **Added** — `pet_mean_GLEAM` mean annual potential and `et_mean_GLEAM` actual evaporation (mm) over the 1990–2019 reference period, from GLEAM v4.3a.
- **Added** — `lai_max` and `lai_diff` in `AndeanGC_metadata.csv`: the annual
  maximum and the seasonal amplitude of the basin-mean leaf area index, from the GIMMS LAI4g v1.2
  monthly climatology (1982–2020).
- **Added** — Added testing for many functions
- **Breaking** — `glacier_area_RGI60` renamed `glacier_cover_RGI60`: it always held a percentage of basin area, not km².
- **Breaking** — published filenames no longer carry the period:
  `AndeanGC_data_1950_2024.csv` → `AndeanGC_data.csv`, etc...
- **Breaking** — `ev_mean_ERA5` renamed `pet_mean_ERA5`: it was always potential evaporation, and `et_mean_GLEAM` now sits beside it.
- **Breaking** — `aspect_mean` is replaced by `aspect_north` and `aspect_east` in
  `AndeanGC_metadata.csv`
- **Breaking** — new gauge_id format per source
- **Breaking** — the `dataset_version.yml`was removed. Future changes will be included in this file
- **Fixed** — Peruvian records were attached to the wrong gauge in v1.0 (nb01 assigned ids positionally); all 26 are now keyed by station name.
- **Unchanged** — streamflow period (1950–2024), 257 stations.
---

## v1.0 — 2026-05-28

Initial public release. DOI: [10.5281/zenodo.18035801](https://doi.org/10.5281/zenodo.18035801)

Daily streamflow 1950–2024 for 257 glacierized Andean catchments, from CAMELS-CL,
PMET-obs, SNIH and SENAMHI/ANDREA, with basin polygons, 38 attributes and ERA5 climate
series (1960–2024). See [data/v10/README_zenodo.md](data/v10/README_zenodo.md).
