# Local run log

Appended by `pipeline/run_local.py` on every run. This is the reproducibility evidence
for the local rebuild: real row counts, per-notebook wall-clock, and the data-quality
checks, captured from stdout.

The original **Azure Databricks** execution is recorded in the notebooks' stored outputs, up
to commit `504a903` — `Bronze row count: 9,665,647`, `Fact rows: 9,665,252`,
drift `$0.0025`. Compare them against the full run below: the absolute counts differ by
5,000 because CMS republished the 2023 file, but the `Cntry = 'US'` filter delta is
**395 in both**, which is what shows the transformations are unchanged.

# Local run — 2026-09-16 23:46:46 (sample_mode=True)

```
LAKEHOUSE_LOCAL_ROOT=<repo>/data

========================================================================
>>> 01_bronze_to_silver.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
sample_mode = True
Bronze row count: 1,000
Silver written → <repo>/data/silver/physician_by_provider_service/
Local mode — skipping OPTIMIZE ZORDER BY (HCPCS_Cd, Rndrng_Prvdr_Type) on <repo>/data/silver/physician_by_provider_service/
<<< 01_bronze_to_silver.ipynb completed in 11.3s

TOTAL: 11.3s
```


# Local run — 2026-09-16 23:47:07 (sample_mode=True)

```
LAKEHOUSE_LOCAL_ROOT=<repo>/data

========================================================================
>>> 01_bronze_to_silver.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
sample_mode = True
Bronze row count: 1,000
Silver written → <repo>/data/silver/physician_by_provider_service/
Local mode — skipping OPTIMIZE ZORDER BY (HCPCS_Cd, Rndrng_Prvdr_Type) on <repo>/data/silver/physician_by_provider_service/
<<< 01_bronze_to_silver.ipynb completed in 10.2s

========================================================================
>>> 02_silver_to_gold_dims.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (npi) on <repo>/data/gold/dim_provider/
dim_provider written → <repo>/data/gold/dim_provider/
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/gold/dim_hcpcs/
dim_hcpcs written → <repo>/data/gold/dim_hcpcs/
dim_geography written → <repo>/data/gold/dim_geography/
<<< 02_silver_to_gold_dims.ipynb completed in 3.6s

========================================================================
>>> 03_silver_to_gold_fact.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
fact_provider_service written → <repo>/data/gold/fact_provider_service/
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd, specialty) on <repo>/data/gold/fact_provider_service/
<<< 03_silver_to_gold_fact.ipynb completed in 1.3s

========================================================================
>>> 04_gold_hero_marts.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (ruca_bucket) on <repo>/data/gold/gold_hero_geo_arbitrage/
gold_hero_geo_arbitrage written → <repo>/data/gold/gold_hero_geo_arbitrage/
gold_hero_non_par_premium written → <repo>/data/gold/gold_hero_non_par_premium/
gold_hero_jcode_concentration written → <repo>/data/gold/gold_hero_jcode_concentration/
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/gold/gold_hero_credentials_markup/
gold_hero_credentials_markup written → <repo>/data/gold/gold_hero_credentials_markup/
Local mode — skipping OPTIMIZE ZORDER BY (site_ratio) on <repo>/data/gold/gold_hero_site_neutral/
gold_hero_site_neutral written → <repo>/data/gold/gold_hero_site_neutral/
All 5 hero marts complete.
<<< 04_gold_hero_marts.ipynb completed in 6.6s

========================================================================
>>> 99_dq_checks.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
  PASS  npi_not_null
  PASS  hcpcs_not_null
  PASS  pos_in_domain
  PASS  ent_in_domain
  PASS  benes_min_11
  PASS  ratios_nonneg
  PASS  provider_tier_set
  PASS  fact_row_count_band
  PASS  dim_provider_unique
  PASS  dim_hcpcs_unique
  PASS  dim_geo_unique
  PASS  dim_geo_reasonable
  PASS  decimal_drift_relative

All DQ checks passed. Fact rows: 1,000. Decimal drift across full Silver: $0.0011 (1.19e-10 relative)
<<< 99_dq_checks.ipynb completed in 2.5s

TOTAL: 24.3s
```


# Local run — 2026-09-16 23:48:46 (sample_mode=False)

```
LAKEHOUSE_LOCAL_ROOT=<repo>/data

========================================================================
>>> 01_bronze_to_silver.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
sample_mode = False
Bronze row count: 9,660,647
Silver written → <repo>/data/silver/physician_by_provider_service/
Local mode — skipping OPTIMIZE ZORDER BY (HCPCS_Cd, Rndrng_Prvdr_Type) on <repo>/data/silver/physician_by_provider_service/
<<< 01_bronze_to_silver.ipynb completed in 64.6s

========================================================================
>>> 02_silver_to_gold_dims.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (npi) on <repo>/data/gold/dim_provider/
dim_provider written → <repo>/data/gold/dim_provider/
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/gold/dim_hcpcs/
dim_hcpcs written → <repo>/data/gold/dim_hcpcs/
dim_geography written → <repo>/data/gold/dim_geography/
<<< 02_silver_to_gold_dims.ipynb completed in 79.0s

========================================================================
>>> 03_silver_to_gold_fact.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
fact_provider_service written → <repo>/data/gold/fact_provider_service/
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd, specialty) on <repo>/data/gold/fact_provider_service/
<<< 03_silver_to_gold_fact.ipynb completed in 37.5s

========================================================================
>>> 04_gold_hero_marts.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (ruca_bucket) on <repo>/data/gold/gold_hero_geo_arbitrage/
gold_hero_geo_arbitrage written → <repo>/data/gold/gold_hero_geo_arbitrage/
gold_hero_non_par_premium written → <repo>/data/gold/gold_hero_non_par_premium/
gold_hero_jcode_concentration written → <repo>/data/gold/gold_hero_jcode_concentration/
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/gold/gold_hero_credentials_markup/
gold_hero_credentials_markup written → <repo>/data/gold/gold_hero_credentials_markup/
Local mode — skipping OPTIMIZE ZORDER BY (site_ratio) on <repo>/data/gold/gold_hero_site_neutral/
gold_hero_site_neutral written → <repo>/data/gold/gold_hero_site_neutral/
All 5 hero marts complete.
<<< 04_gold_hero_marts.ipynb completed in 42.5s

========================================================================
>>> 99_dq_checks.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
  PASS  npi_not_null
  PASS  hcpcs_not_null
  PASS  pos_in_domain
  PASS  ent_in_domain
  PASS  benes_min_11
  PASS  ratios_nonneg
  PASS  provider_tier_set
  PASS  fact_row_count_band
  PASS  dim_provider_unique
  PASS  dim_hcpcs_unique
  PASS  dim_geo_unique
  PASS  dim_geo_reasonable
  PASS  decimal_drift_relative

All DQ checks passed. Fact rows: 9,660,252. Decimal drift across full Silver: $0.8470 (9.04e-12 relative)
<<< 99_dq_checks.ipynb completed in 7.3s

TOTAL: 230.9s
```


# Local run — 2026-12-25 15:26:16 (sample_mode=False)

```
LAKEHOUSE_LOCAL_ROOT=<repo>/data/v2

========================================================================
>>> 01_bronze_to_silver.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (HCPCS_Cd, Rndrng_Prvdr_Type) on <repo>/data/v2/silver/physician_by_provider_service/
Silver written: 9,660,252 rows
<<< 01_bronze_to_silver.ipynb completed in 64.5s

========================================================================
>>> 02_silver_to_gold_dims.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (npi) on <repo>/data/v2/gold/dim_provider/
dim_provider written
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/v2/gold/dim_hcpcs/
dim_hcpcs written
dim_geography written
<<< 02_silver_to_gold_dims.ipynb completed in 91.4s

========================================================================
>>> 03_silver_to_gold_fact.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd, specialty) on <repo>/data/v2/gold/fact_provider_service/
fact_provider_service written
<<< 03_silver_to_gold_fact.ipynb completed in 27.1s

========================================================================
>>> 04_gold_hero_marts.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
gold_hero_geo_arbitrage written
gold_hero_non_par_premium written
gold_hero_jcode_concentration written
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/v2/gold/gold_hero_credentials_markup/
gold_hero_credentials_markup written
gold_hero_site_neutral written
All 5 hero marts complete.
<<< 04_gold_hero_marts.ipynb completed in 41.9s

========================================================================
>>> 99_dq_checks.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
  PASS  npi_not_null
  PASS  hcpcs_not_null
  PASS  measures_not_null
  PASS  place_in_domain
  PASS  entity_in_domain
  PASS  participation_in_domain
  PASS  beneficiaries_at_least_11
  PASS  amounts_not_negative
  PASS  tier_in_domain
  PASS  tier_specialties_present
  PASS  provider_attributes_single_valued
  PASS  fact_grain_unique
  PASS  dim_provider_unique
  PASS  dim_hcpcs_unique
  PASS  dim_geography_unique
  PASS  fact_provider_exists
  PASS  fact_hcpcs_exists
  PASS  fact_geography_exists
  PASS  rows_bronze_to_silver
  PASS  rows_silver_to_fact
  PASS  dollars_silver_to_fact
  PASS  dollars_fact_to_dim_provider
  PASS  decimal_drift

All 23 checks passed.
<<< 99_dq_checks.ipynb completed in 57.3s

TOTAL: 282.3s
```


# Local run — 2026-12-25 16:41:22 (source_year=2024)

```
LAKEHOUSE_LOCAL_ROOT=<repo>/data/v2

========================================================================
>>> 00_landing_to_bronze.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
provider_service 2024: loaded 9,781,673 rows into Bronze
geography_service 2024: loaded 268,350 rows into Bronze
<<< 00_landing_to_bronze.ipynb completed in 38.9s
deleted PHY_R26_P05_V10_D24_Prov_Svc.csv (Bronze holds it; ingest.py can fetch it again)
deleted MUP_PHY_R26_P05_V10_D24_Geo.csv (Bronze holds it; ingest.py can fetch it again)

========================================================================
>>> 01_bronze_to_silver.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (HCPCS_Cd, Rndrng_Prvdr_Type) on <repo>/data/v2/silver/physician_by_provider_service/
Silver 2024: 9,781,251 rows
<<< 01_bronze_to_silver.ipynb completed in 51.6s

========================================================================
>>> 02_silver_to_gold_dims.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (npi) on <repo>/data/v2/gold/dim_provider/
provider_year and dim_provider written
dim_hcpcs, dim_geography and ref_national_totals written
<<< 02_silver_to_gold_dims.ipynb completed in 64.6s

========================================================================
>>> 03_silver_to_gold_fact.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd, specialty) on <repo>/data/v2/gold/fact_provider_service/
fact_provider_service written
<<< 03_silver_to_gold_fact.ipynb completed in 20.5s

========================================================================
>>> 04_gold_hero_marts.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
gold_hero_geo_arbitrage written
gold_hero_non_par_premium written
gold_hero_jcode_concentration written
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/v2/gold/gold_hero_credentials_markup/
gold_hero_credentials_markup written
gold_hero_site_neutral written
gold_trend_yearly written
<<< 04_gold_hero_marts.ipynb completed in 70.0s

========================================================================
>>> 99_dq_checks.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
  PASS  npi_not_null
  PASS  hcpcs_not_null
  PASS  measures_not_null
  PASS  place_in_domain
  PASS  entity_in_domain
  PASS  participation_in_domain
  PASS  beneficiaries_at_least_11
  PASS  amounts_not_negative
  PASS  tier_in_domain
  PASS  tier_specialties_present
  PASS  provider_attributes_single_valued
  PASS  fact_grain_unique
  PASS  dim_provider_unique
  PASS  provider_versions_contiguous
  PASS  dim_hcpcs_unique
  PASS  dim_geography_unique
  PASS  fact_provider_exists
  PASS  fact_hcpcs_exists
  PASS  fact_geography_exists
  PASS  rows_bronze_to_silver
  PASS  rows_silver_to_fact
  PASS  dollars_silver_to_fact
  PASS  dollars_fact_to_provider_year
  PASS  dollars_within_national
  PASS  decimal_drift

All 25 checks passed for 2024.
<<< 99_dq_checks.ipynb completed in 42.2s

TOTAL: 288.0s
```


# Local run — 2026-12-25 16:46:28 (source_year=2023)

```
LAKEHOUSE_LOCAL_ROOT=<repo>/data/v2

========================================================================
>>> 00_landing_to_bronze.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
provider_service 2023: loaded 9,660,647 rows into Bronze
geography_service 2023: loaded 268,634 rows into Bronze
<<< 00_landing_to_bronze.ipynb completed in 57.2s
deleted MUP_PHY_R25_P05_V20_D23_Prov_Svc.csv (Bronze holds it; ingest.py can fetch it again)
deleted MUP_PHY_R25_P05_V20_D23_Geo.csv (Bronze holds it; ingest.py can fetch it again)

========================================================================
>>> 01_bronze_to_silver.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (HCPCS_Cd, Rndrng_Prvdr_Type) on <repo>/data/v2/silver/physician_by_provider_service/
Silver 2023: 9,660,252 rows
<<< 01_bronze_to_silver.ipynb completed in 58.0s

========================================================================
>>> 02_silver_to_gold_dims.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (npi) on <repo>/data/v2/gold/dim_provider/
provider_year and dim_provider written
dim_hcpcs, dim_geography and ref_national_totals written
<<< 02_silver_to_gold_dims.ipynb completed in 64.9s

========================================================================
>>> 03_silver_to_gold_fact.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd, specialty) on <repo>/data/v2/gold/fact_provider_service/
fact_provider_service written
<<< 03_silver_to_gold_fact.ipynb completed in 15.5s

========================================================================
>>> 04_gold_hero_marts.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
gold_hero_geo_arbitrage written
gold_hero_non_par_premium written
gold_hero_jcode_concentration written
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/v2/gold/gold_hero_credentials_markup/
gold_hero_credentials_markup written
gold_hero_site_neutral written
gold_trend_yearly written
<<< 04_gold_hero_marts.ipynb completed in 45.5s

========================================================================
>>> 99_dq_checks.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
  PASS  npi_not_null
  PASS  hcpcs_not_null
  PASS  measures_not_null
  PASS  place_in_domain
  PASS  entity_in_domain
  PASS  participation_in_domain
  PASS  beneficiaries_at_least_11
  PASS  amounts_not_negative
  PASS  tier_in_domain
  PASS  tier_specialties_present
  PASS  provider_attributes_single_valued
  PASS  fact_grain_unique
  PASS  dim_provider_unique
  PASS  provider_versions_contiguous
  PASS  dim_hcpcs_unique
  PASS  dim_geography_unique
  PASS  fact_provider_exists
  PASS  fact_hcpcs_exists
  PASS  fact_geography_exists
  PASS  rows_bronze_to_silver
  PASS  rows_silver_to_fact
  PASS  dollars_silver_to_fact
  PASS  dollars_fact_to_provider_year
  PASS  dollars_within_national
  PASS  decimal_drift

All 25 checks passed for 2023.
<<< 99_dq_checks.ipynb completed in 31.1s

TOTAL: 273.1s
```


# Local run — 2026-12-25 16:52:52 (source_year=2022)

```
LAKEHOUSE_LOCAL_ROOT=<repo>/data/v2

========================================================================
>>> 00_landing_to_bronze.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
provider_service 2022: loaded 9,755,427 rows into Bronze
geography_service 2022: loaded 270,673 rows into Bronze
<<< 00_landing_to_bronze.ipynb completed in 35.7s
deleted MUP_PHY_R25_P05_V20_D22_Prov_Svc.csv (Bronze holds it; ingest.py can fetch it again)
deleted MUP_PHY_R24_P05_V10_D22_Geo.csv (Bronze holds it; ingest.py can fetch it again)

========================================================================
>>> 01_bronze_to_silver.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (HCPCS_Cd, Rndrng_Prvdr_Type) on <repo>/data/v2/silver/physician_by_provider_service/
Silver 2022: 9,755,020 rows
<<< 01_bronze_to_silver.ipynb completed in 44.4s

========================================================================
>>> 02_silver_to_gold_dims.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (npi) on <repo>/data/v2/gold/dim_provider/
provider_year and dim_provider written
dim_hcpcs, dim_geography and ref_national_totals written
<<< 02_silver_to_gold_dims.ipynb completed in 51.0s

========================================================================
>>> 03_silver_to_gold_fact.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd, specialty) on <repo>/data/v2/gold/fact_provider_service/
fact_provider_service written
<<< 03_silver_to_gold_fact.ipynb completed in 14.6s

========================================================================
>>> 04_gold_hero_marts.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
gold_hero_geo_arbitrage written
gold_hero_non_par_premium written
gold_hero_jcode_concentration written
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/v2/gold/gold_hero_credentials_markup/
gold_hero_credentials_markup written
gold_hero_site_neutral written
gold_trend_yearly written
<<< 04_gold_hero_marts.ipynb completed in 33.8s

========================================================================
>>> 99_dq_checks.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
  PASS  npi_not_null
  PASS  hcpcs_not_null
  PASS  measures_not_null
  PASS  place_in_domain
  PASS  entity_in_domain
  PASS  participation_in_domain
  PASS  beneficiaries_at_least_11
  PASS  amounts_not_negative
  PASS  tier_in_domain
  PASS  tier_specialties_present
  PASS  provider_attributes_single_valued
  PASS  fact_grain_unique
  PASS  dim_provider_unique
  PASS  provider_versions_contiguous
  PASS  dim_hcpcs_unique
  PASS  dim_geography_unique
  PASS  fact_provider_exists
  PASS  fact_hcpcs_exists
  PASS  fact_geography_exists
  PASS  rows_bronze_to_silver
  PASS  rows_silver_to_fact
  PASS  dollars_silver_to_fact
  PASS  dollars_fact_to_provider_year
  PASS  dollars_within_national
  PASS  decimal_drift

All 25 checks passed for 2022.
<<< 99_dq_checks.ipynb completed in 25.9s

TOTAL: 205.5s
```


# Local run — 2026-12-25 16:59:04 (source_year=2021)

```
LAKEHOUSE_LOCAL_ROOT=<repo>/data/v2

========================================================================
>>> 00_landing_to_bronze.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
provider_service 2021: loaded 9,886,177 rows into Bronze
geography_service 2021: loaded 271,635 rows into Bronze
<<< 00_landing_to_bronze.ipynb completed in 47.9s
deleted MUP_PHY_R25_P05_V20_D21_Prov_Svc.csv (Bronze holds it; ingest.py can fetch it again)
deleted MUP_PHY_R23_P05_V10_D21_Geo.csv (Bronze holds it; ingest.py can fetch it again)

========================================================================
>>> 01_bronze_to_silver.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (HCPCS_Cd, Rndrng_Prvdr_Type) on <repo>/data/v2/silver/physician_by_provider_service/
Silver 2021: 9,885,764 rows
<<< 01_bronze_to_silver.ipynb completed in 67.6s

========================================================================
>>> 02_silver_to_gold_dims.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (npi) on <repo>/data/v2/gold/dim_provider/
provider_year and dim_provider written
dim_hcpcs, dim_geography and ref_national_totals written
<<< 02_silver_to_gold_dims.ipynb completed in 84.3s

========================================================================
>>> 03_silver_to_gold_fact.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd, specialty) on <repo>/data/v2/gold/fact_provider_service/
fact_provider_service written
<<< 03_silver_to_gold_fact.ipynb completed in 22.2s

========================================================================
>>> 04_gold_hero_marts.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
gold_hero_geo_arbitrage written
gold_hero_non_par_premium written
gold_hero_jcode_concentration written
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/v2/gold/gold_hero_credentials_markup/
gold_hero_credentials_markup written
gold_hero_site_neutral written
gold_trend_yearly written
<<< 04_gold_hero_marts.ipynb completed in 44.6s

========================================================================
>>> 99_dq_checks.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
  PASS  npi_not_null
  PASS  hcpcs_not_null
  PASS  measures_not_null
  PASS  place_in_domain
  PASS  entity_in_domain
  PASS  participation_in_domain
  PASS  beneficiaries_at_least_11
  PASS  amounts_not_negative
  PASS  tier_in_domain
  PASS  tier_specialties_present
  PASS  provider_attributes_single_valued
  PASS  fact_grain_unique
  PASS  dim_provider_unique
  PASS  provider_versions_contiguous
  PASS  dim_hcpcs_unique
  PASS  dim_geography_unique
  PASS  fact_provider_exists
  PASS  fact_hcpcs_exists
  PASS  fact_geography_exists
  PASS  rows_bronze_to_silver
  PASS  rows_silver_to_fact
  PASS  dollars_silver_to_fact
  PASS  dollars_fact_to_provider_year
  PASS  dollars_within_national
  PASS  decimal_drift

All 25 checks passed for 2021.
<<< 99_dq_checks.ipynb completed in 37.0s

TOTAL: 303.9s
```


# Local run — 2026-12-25 17:10:07 (source_year=2020)

```
LAKEHOUSE_LOCAL_ROOT=<repo>/data/v2

========================================================================
>>> 00_landing_to_bronze.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
provider_service 2020: loaded 9,449,361 rows into Bronze
geography_service 2020: loaded 268,149 rows into Bronze
<<< 00_landing_to_bronze.ipynb completed in 49.2s
deleted MUP_PHY_R25_P05_V20_D20_Prov_Svc.csv (Bronze holds it; ingest.py can fetch it again)
deleted MUP_PHY_R22_P05_V10_D20_Geo.csv (Bronze holds it; ingest.py can fetch it again)

========================================================================
>>> 01_bronze_to_silver.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (HCPCS_Cd, Rndrng_Prvdr_Type) on <repo>/data/v2/silver/physician_by_provider_service/
Silver 2020: 9,448,897 rows
<<< 01_bronze_to_silver.ipynb completed in 76.9s

========================================================================
>>> 02_silver_to_gold_dims.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (npi) on <repo>/data/v2/gold/dim_provider/
provider_year and dim_provider written
dim_hcpcs, dim_geography and ref_national_totals written
<<< 02_silver_to_gold_dims.ipynb completed in 102.7s

========================================================================
>>> 03_silver_to_gold_fact.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd, specialty) on <repo>/data/v2/gold/fact_provider_service/
fact_provider_service written
<<< 03_silver_to_gold_fact.ipynb completed in 23.4s

========================================================================
>>> 04_gold_hero_marts.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
gold_hero_geo_arbitrage written
gold_hero_non_par_premium written
gold_hero_jcode_concentration written
Local mode — skipping OPTIMIZE ZORDER BY (hcpcs_cd) on <repo>/data/v2/gold/gold_hero_credentials_markup/
gold_hero_credentials_markup written
gold_hero_site_neutral written
gold_trend_yearly written
<<< 04_gold_hero_marts.ipynb completed in 56.6s

========================================================================
>>> 99_dq_checks.ipynb
========================================================================
Local mode — skipping ADLS OAuth (reading from LAKEHOUSE_LOCAL_ROOT).
  PASS  npi_not_null
  PASS  hcpcs_not_null
  PASS  measures_not_null
  PASS  place_in_domain
  PASS  entity_in_domain
  PASS  participation_in_domain
  PASS  beneficiaries_at_least_11
  PASS  amounts_not_negative
  PASS  tier_in_domain
  PASS  tier_specialties_present
  PASS  provider_attributes_single_valued
  PASS  fact_grain_unique
  PASS  dim_provider_unique
  PASS  provider_versions_contiguous
  PASS  dim_hcpcs_unique
  PASS  dim_geography_unique
  PASS  fact_provider_exists
  PASS  fact_hcpcs_exists
  PASS  fact_geography_exists
  PASS  rows_bronze_to_silver
  PASS  rows_silver_to_fact
  PASS  dollars_silver_to_fact
  PASS  dollars_fact_to_provider_year
  PASS  dollars_within_national
  PASS  decimal_drift

All 25 checks passed for 2020.
<<< 99_dq_checks.ipynb completed in 42.4s

TOTAL: 351.3s
```
