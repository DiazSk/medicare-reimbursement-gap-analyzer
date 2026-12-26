# Design decisions

Each entry says what was decided, why, and what it costs.

1. [A year is the unit of work](#1-a-year-is-the-unit-of-work)
2. [Provider history is rebuilt, not merged](#2-provider-history-is-rebuilt-not-merged)
3. [The fact table has no hash key](#3-the-fact-table-has-no-hash-key)
4. [Missing records are measured](#4-missing-records-are-measured)
5. [The browser gets summary tables](#5-the-browser-gets-summary-tables)
6. [One set of notebooks, three places to run](#6-one-set-of-notebooks-three-places-to-run)
7. [Checks run before the marts, and each one can fail](#7-checks-run-before-the-marts-and-each-one-can-fail)
8. [Participation stays with the service](#8-participation-stays-with-the-service)

---

## 1. A year is the unit of work

**Decision.** Bronze, Silver and the fact table are partitioned by year. A load overwrites exactly one year with Delta's `replaceWhere`.

**Why.** CMS publishes one file a year and sometimes replaces an old one: the 2023 file was republished with 5,000 fewer rows. Replacing a whole year handles a first load, a rerun and a republished file with the same code, and loading a year twice changes nothing. [`ingest.py`](../pipeline/ingest.py) checks each file's size, header and row count against CMS, then logs its URL and SHA-256, so the pipeline can tell a new release from one it already holds.

The first version partitioned by state, which made 61 small files. The 2023 fact table went from 1,364 MB in 61 files to 527 MB in 8, through this change, decision 3 and zstd compression together.

**Cost.** A one-row correction from CMS reloads about 9.7 million rows. At 3 to 6 minutes a year, that is cheaper than row-level merge logic.

## 2. Provider history is rebuilt, not merged

**Decision.** `dim_provider` is a type 2 slowly changing dimension over specialty, credential tier, credential, state and ZIP. It is rebuilt from the small `provider_year` table on every load, by comparing each provider's consecutive years.

**Why.** `MERGE` assumes changes arrive in order. Here they do not: 2022 can be loaded after 2024, and CMS can republish an old year. A merge applied out of order leaves versions that overlap. A rebuild gives the same answer in any order, and a check confirms every provider's versions are unbroken.

A year with no rows does not close a version. CMS hides small rows, so a missing provider may be hidden rather than gone. `n_years_observed` records how much was seen.

**Cost.** Every load rewrites the whole dimension. That is 1,528,463 providers, 205,853 of whom changed at least once.

## 3. The fact table has no hash key

**Decision.** The SHA-256 `service_sk` column was dropped. The grain is the natural key: year, NPI, HCPCS code, place of service.

**Why.** Nothing joined on it, and hashes do not compress. It took 637 MB, about half of each table that carried it. Its real job was to imply the rows were unique, and a check on the natural key now proves that.

**Cost.** A future table that needs to point at one fact row has to carry four columns.

## 4. Missing records are measured

**Decision.** The pipeline also loads CMS's national totals, which are not cut by provider, and publishes the share of national payment these records cover, by year.

**Why.** CMS withholds any provider-service row with fewer than 11 patients. The records here hold about 81% of 2024 Part B payment, but only 56% of drug payment, so a concentration figure describes the published records and not all of Medicare. If coverage moved from year to year, a trend could be an artifact of what was hidden. It moved 2.8 points in five years, against a limit of 3 [set before the data was loaded](HYPOTHESES.md).

**Cost.** One more file per year, and a caveat on several charts.

## 5. The browser gets summary tables

**Decision.** The dashboard has no server. DuckDB, compiled to WebAssembly, queries Parquet files on GitHub Pages. Those files are aggregates of the latest year.

| Loaded | Files | Size |
|---|---|---|
| When live mode is switched on | `cube_dims`, `cube_code`, `cube_code_h4`, `participation_cells`, `cohorts` | 3.1 MB |
| When a panel needs provider detail | `providers_drug` | 5.9 MB |
| In parts, by HTTP range request | `cube_full`, `providers` | 56 MB |

**Why.** A static page costs nothing and cannot expire, which matters after losing a cloud subscription. The page first renders from a 90 KB payload with no external requests, so it still works where WebAssembly is blocked.

**Cost.** Aggregation destroys row-level filters. A mart that keeps rows with 25 or more services cannot be reproduced from a table that already summed them, and filtering the sum gives a different answer that looks reasonable. One panel was 41% wrong this way. The fix was to apply such filters when the tables are built, and to add [13 assertions](../pipeline/verify_explorer_parity.py) that the in-browser queries reproduce the published figures. They compare individual cells as well as totals, because a total once matched while all 36 cells beneath it were wrong.

## 6. One set of notebooks, three places to run

**Decision.** Every table name resolves through [`paths.py`](../notebooks/utils/paths.py), to a local folder, a Unity Catalog table or an Azure storage path. The transformations are plain functions in [`transforms.py`](../notebooks/utils/transforms.py), and the notebooks only call them.

**Why.** The project began on Azure Databricks and the subscription closed mid-project. A separate laptop version would have drifted from the original. It also means CI tests the code that Databricks runs.

**How it was checked.** The first laptop rebuild dropped exactly as many non-US rows as Azure had: 395. The totals differed by 5,000 rows because CMS had republished the file, which its API confirmed. For the current Databricks job, [`compare_databricks.py`](../pipeline/compare_databricks.py) compares row counts and the sum of every numeric column: 13 of 13 tables matched for 2024. `dim_provider` is left out, because Databricks holds one year and the laptop five.

**Cost.** The code keeps to what all three support. Serverless compute refuses `cache()`, so it is skipped there. Serverless also treats a bad cast as an error, so the laptop and CI were made to do the same.

## 7. Checks run before the marts, and each one can fail

**Decision.** 25 checks run after the fact table and before the marts. A failure stops the run, so the marts keep their last good contents. Every check in [`dq.py`](../notebooks/utils/dq.py) has a test that corrupts good data and requires that check to notice.

**Why.** Two of the original 13 checks could never fail. They used `isin("F", "O", None)`, and a NULL in that list makes the condition NULL for every row. A third compared a float sum with a decimal sum to within one cent, but float error depends on how many partitions there are: it passed on Azure at $0.0025 and measured $0.8470 on a laptop. It is now a relative limit.

**Cost.** Silver and the fact table for that year are already replaced when a check fails. They need a rerun, not a rollback.

## 8. Participation stays with the service

**Decision.** There is no "non-participating provider" flag. `participation_status` says whether a provider's records are always, sometimes or never marked participating, and the comparison is made between identical services.

**Why.** CMS sets the flag per provider, procedure and setting. An earlier version kept one arbitrary value per provider and published a count of 1,130 non-participating providers. In the 2023 data 939 were never marked participating and 522 were mixed. The [Corrections](https://diazsk.github.io/medicare-reimbursement-gap-analyzer/#corrections) section lists this and the other published claims that were wrong.

**Cost.** A headline. On matched services, Medicare leaves about the same share unpaid either way.
