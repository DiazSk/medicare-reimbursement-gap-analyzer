# Medicare Reimbursement Gap Analyzer

[![CI](https://github.com/DiazSk/medicare-reimbursement-gap-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/DiazSk/medicare-reimbursement-gap-analyzer/actions/workflows/ci.yml)

**Five years of CMS provider-service records, 48.5 million rows, loaded one year at a time into a Bronze/Silver/Gold lakehouse → a dashboard that runs SQL in your browser.**

### ⟶ **[Open the live dashboard](https://diazsk.github.io/medicare-reimbursement-gap-analyzer/)** · **[Query the data yourself](https://diazsk.github.io/medicare-reimbursement-gap-analyzer/explore.html)**

**Pipeline** `PySpark` · `Delta Lake` · `Databricks` · `Unity Catalog` · `Asset Bundles` · `GitHub Actions` · `Python 3.11` · `SQL` · `Parquet`<br>
**Serving** `DuckDB` · `DuckDB-WASM` · `WebAssembly` · hand-drawn SVG · `marimo` · `Plotly` · Power BI-ready star schema

|  |  |
|---|---|
| **Scale** | 48,531,184 provider-service records, 2020–2024 · about 3 GB of source per year |
| **Incremental** | Each year loads on its own; rerunning or replacing one leaves the others untouched · provider history as SCD type 2 |
| **Runtime** | About **3 to 6 minutes** per year on a laptop, 4 on Databricks serverless, including the checks |
| **Serving** | Static site, **no backend** — DuckDB compiled to WebAssembly queries pre-aggregated Parquet client-side |
| **Rigor** | 25 data-quality checks, each proven able to fail · 13 parity assertions · 354 automated tests in CI |
| **Honesty** | Published claims get audited, and [the corrections are public](https://diazsk.github.io/medicare-reimbursement-gap-analyzer/#corrections) |

---

## What the data showed

I wrote five hypotheses before writing any transformations. Two held up, one was true for the wrong reason, and two turned out to be questions this file cannot answer.

| # | Hypothesis | Verdict |
|---|---|---|
| 1 | Geography moves what Medicare pays for the same services | ✅ From **5.2% below** the standardized amount in Arkansas to **18.4% above** it in Alaska, on a fixed 50-code basket |
| 2 | Non-participating providers cost patients more | ⚪ **Not answerable here.** CMS sets the flag per service, not per provider, and omits anything billed above the allowed amount. On matched services Medicare leaves about the same share unpaid: 27.7% vs 27.2% |
| 3 | Drug payments concentrate in few billing providers | ✅ **Gini 0.917**; the top 1% hold 49.3%. Covers the published records, about 56% of national Part B drug payments |
| 4 | Markup differs by provider credential | 🔄 **True, for the wrong reason.** NPs and PAs post higher ratios, but they charge about what physicians do ($255 and $272 vs $264). Medicare allows them about 17% less |
| 5 | Facility billing costs Medicare more | ⚪ **Not answerable here.** 820 of 989 codes pay the *physician* less in a facility, but the hospital's separate fee is in a different dataset |

Figures are for 2024. Before loading the other years I [wrote down three more predictions](docs/HYPOTHESES.md) and what would prove them wrong:

| | Prediction | Result |
|---|---|---|
| T1 | Nurse practitioners and PAs bill a larger share of office visits every year | ✅ 15.6% in 2020 to **21.1%** in 2024, rising every year |
| T2 | Drug payment stays about as concentrated | ✅ Gini 0.914 to 0.917 |
| T3 | These records cover a stable share of Medicare payment | ✅ Narrowly: 80.5% to 83.3%, a 2.8-point range against a limit of 3 |

> An earlier version of this table called #2 and #5 "refuted" and read #4 backwards. An audit against the CMS data dictionary caught all three. What was wrong, and why, is in the [Corrections](https://diazsk.github.io/medicare-reimbursement-gap-analyzer/#corrections) section of the dashboard.

---

## What's technically interesting

- **The same notebooks run in three places.** Every table name resolves through [one function](notebooks/utils/paths.py), so a laptop folder, Unity Catalog on Databricks and ADLS on Azure need no forks. That mattered when the Azure subscription was retired mid-project.
- **A schedule that usually does nothing.** The [Databricks job](databricks.yml) asks CMS each month for its newest release and stops after one task if it already has it. When there is one, the checks run *before* the marts, so a failed check leaves the marts as they were.
- **A year is the unit of work.** CMS republishes old years, so [`ingest.py`](pipeline/ingest.py) checks each file's size, header and row count against CMS and logs its hash. A load replaces exactly one year, and loading it twice changes nothing.
- **Provider history without `MERGE`.** Years can arrive in any order, and an out-of-order merge corrupts history. `dim_provider` is rebuilt from the yearly table by comparing each provider's consecutive years, so 2022 loaded after 2024 gives the same answer. A missing year is treated as CMS hiding a small practice, not as the provider leaving. Of 1,528,463 providers, 205,853 changed specialty, credential, state or ZIP at least once.
- **A database in the browser.** Gold compiles to tiered Parquet; DuckDB-WASM reads it by HTTP range request, so the 56 MB detail tier is *never downloaded*.
- **Suppression can be measured.** CMS hides small provider-service rows. Comparing against its national file shows these records hold about 81% of Part B payments overall and 56% for drugs, so concentration findings carry that caveat.
- **Aggregation destroys predicates.** A cube can't reproduce a row-level filter. One panel was **41% wrong and looked plausible** until a [parity gate](pipeline/verify_explorer_parity.py) caught it.
- **A passing test can be a lie.** Two of my 13 quality assertions used `isin("F","O",None)` — a NULL inside `isin` makes the predicate NULL for every row, so they could never fail. Now every check in [`dq.py`](notebooks/utils/dq.py) has a test that corrupts good data and requires that check to notice.
- **The notebooks hold no logic.** Every transformation is a plain function in [`transforms.py`](notebooks/utils/transforms.py), so Databricks, the laptop and CI run the same tested code.

---

<details>
<summary><b>Run it yourself</b> — no Azure account</summary>

```bash
uv venv --python 3.11 .venv-local && uv pip install --python .venv-local/bin/python -r requirements-local.txt
.venv-local/bin/python pipeline/ingest.py 2024              # download and verify one year, 3 GB, resumable
.venv-local/bin/python pipeline/run_local.py --year 2024    # Bronze → Silver → Gold, checks, marts: about 5 min
.venv-local/bin/python pipeline/publish_dashboard.py        # rebuild the page from the latest loaded year
.venv-local/bin/python -m pytest notebooks/tests -q         # the same transforms on a small fixture
python3 -m http.server -d docs 8000                         # http://localhost:8000
```

Repeat the first two for 2020 to 2023, in any order; `--drop-landing` deletes the CSV once it is in Bronze.
Needs Python 3.11, Java 8/11/17 and 16 GB RAM. One year takes about 6 GB of disk while loading and about 1.9 GB afterwards.
Output goes to `data/v2/`, and `run_local.py` writes a transcript to [`pipeline/RUN_LOG.md`](pipeline/RUN_LOG.md).

</details>

<details>
<summary><b>Architecture</b> — Medallion on Azure, reproducible locally</summary>

<!-- Source: docs/diagrams/architecture.html (editable) and architecture.svg (vector). -->
<!-- Regenerate the PNG from the HTML rather than editing it by hand. -->

![Medallion pipeline on two substrates: CMS 2023 provider-service data feeds either a local PySpark path or a retired Azure Data Factory and ADLS Gen2 path. Both converge on the same five medallion notebooks, which serve a published dashboard with in-browser SQL and a Power BI-ready star schema.](docs/diagrams/architecture.png)

The dotted path is the original Azure execution; the solid path is how it runs today. Both run the same notebooks; Azure last ran their single-year version.

- **Bronze** — the CMS file as text columns, one partition per year, logged in `ops/ingestion_log` with its URL and SHA-256.
- **Silver** — typed and cleansed, `DECIMAL(18,2)` money / `DECIMAL(12,6)` ratios, derived flags.
- **Gold** — dimensions, a fact table partitioned by year, five marts and a yearly trend.

| Notebook | Output |
|---|---|
| `cms_to_landing` | The current CMS release, downloaded and verified (Databricks only; `ingest.py` does it locally) |
| `00_landing_to_bronze` | One verified CMS file into its year of Bronze |
| `01_bronze_to_silver` | Typed Silver Delta table, 28 explicit casts |
| `02_silver_to_gold_dims` | `provider_year`, `dim_provider` (SCD type 2), `dim_hcpcs`, `dim_geography`, `ref_national_totals` |
| `03_silver_to_gold_fact` | `fact_provider_service` — grain `NPI × HCPCS × place-of-service` |
| `04_gold_hero_marts` | `ref_basket`, the 5 hero marts, `gold_trend_yearly` |
| `99_dq_checks` | 25 checks: domains, unique keys, orphaned keys, unbroken provider history, and row and dollar reconciliation across layers and against CMS's national totals. Results go to `ops/dq_results` |
| `100_register_tables` | Hive metastore registration (Azure only; Unity Catalog needs no such step) |

**Key helpers.** `utils/paths.py` is the path chokepoint every path flows through. `utils/__init__.py` runs before any SparkSession and supplies the `dbutils` shim plus `PYSPARK_SUBMIT_ARGS` — in `local[*]` the driver *is* the executor, so the 9 GB heap must be set before the JVM starts.

**One portability fix:** notebook 01 dropped `multiLine=true`, which made the 3 GB CSV non-splittable and pinned the pipeline to one core (~70 min → 4 min). That no field contains a newline was verified, not assumed — `wc -l` and Spark's `read.text` agree exactly with the parsed row count.

</details>

<details>
<summary><b>The interactive layer</b> — querying millions of records from a static page</summary>

The narrative renders from a 90 KB payload and always works. A toggle swaps every panel's source to **live SQL**, run by DuckDB-WASM in the visitor's browser over tables aggregated from all 9,781,251 records for 2024 (the largest are 818,017 and 1,423,649 rows). No backend: GitHub Pages serves Parquet, DuckDB reads it by HTTP range request.

| Tier | Files | Size | Loaded when |
|---|---|---|---|
| 1 | `cube_dims`, `cube_code`, `cube_code_h4`, `participation_cells`, `cohorts` | 3.1 MB | the toggle is switched on |
| 2 | `providers_drug` | 5.9 MB | a panel needs provider grain |
| 3 | `cube_full`, `providers` | 56 MB | registered as a **view** — range-scanned, never fully downloaded |

**Why pre-aggregated cubes need help.** Aggregation makes the data small enough to ship, but it destroys row-grain predicates — a mart filtering `Tot_Srvcs >= 25` per record can't be reproduced from a cube that already summed those rows, because a `HAVING` on the sum is a different filter. Three panels needed something materialized at build time:

- Hero 1 needs `in_top50_basket` as a cube dimension, not a query-time `IN` list.
- Hero 4 needs a pre-filtered cube — its row-grain threshold has no post-aggregation equivalent.
- Hero 2 compares only services that have both kinds of record, so it needs those matched cells, which no cube without the procedure code can recover.

Each was found by measurement, not review. [`verify_explorer_parity.py`](pipeline/verify_explorer_parity.py) holds 13 assertions that the live queries reproduce published figures to the cent — including specific *cells*, not just totals, because an aggregate check once passed while all 36 of its constituent cells were wrong.

**A second page for open questions.** [`explore.html`](docs/explore.html) adds a pivot builder over any row/column/measure/filter combination, plus a `SELECT`-only SQL box capped at 5,000 rows. Filter state round-trips through the URL hash so a slice can be shared — the SQL text deliberately does not, since a URL is untrusted input.

**Degradation is designed.** Over `file://`, with WebAssembly unavailable, or with the CDN blocked, the toggle explains itself and the page stays on the static payload with every chart intact. First paint makes **zero external requests**.

</details>

<details>
<summary><b>Reproduction fidelity</b> — proving the local rebuild matches Azure</summary>

Measured on the 2023 file when the pipeline first moved off Azure, with the 13 checks it had then.

| | Azure Databricks | Local rebuild |
|---|---|---|
| Bronze rows | 9,665,647 | 9,660,647 |
| `fact_provider_service` rows | 9,665,252 | 9,660,252 |
| **Rows dropped by `Cntry = 'US'`** | **395** | **395** |
| DQ assertions | 13 pass | 13 pass |

The filter delta reproduces **exactly** — that's the signal the transformations are identical. The 5,000-row gap is upstream: CMS republished the 2023 file (revision `R25_P05_V20`, April 2025) with 5,000 fewer rows. Confirmed by three independent sources — `wc -l`, Spark's `read.text`, and the CMS API's `/data/stats` endpoint. At 0.05% it changes no finding.

**Three data-quality checks were defective, and re-running exposed them.** `decimal_drift_zero` asserted an *absolute* sub-cent difference between a float sum and an exact decimal sum — but that quantity depends on the summation tree, and therefore partition count. It passed on Databricks at $0.0025 and measured **$0.8470** locally, where it would have failed. Now relative (`drift / total < 1e-9`). Two others, `pos_in_domain` and `ent_in_domain`, were vacuous: `isin("F","O",None)` makes the predicate NULL for every row, so they could never fail.

</details>

<details>
<summary><b>Other ways to run it</b> — Databricks, Azure, marimo, Power BI</summary>

**Databricks (free).** Works on a [Free Edition](https://www.databricks.com/learn/free-edition) workspace. The job downloads from CMS itself.

```bash
databricks auth login
databricks bundle deploy -t prod
databricks bundle run medicare_lakehouse -t prod                       # the newest year
databricks bundle run medicare_lakehouse -t prod --params year=2023    # any other, after 2024
```

The first production run, 25 December 2026, loaded 2024 unattended: 3 GB downloaded and verified in 59 seconds, 9,781,251 records through all 25 checks and the marts in 4 min 21 s of compute (10.9 minutes with serverless start-up). [`compare_databricks.py`](pipeline/compare_databricks.py) then compared it with the laptop build: **13 of 13 tables matched**, row counts and every numeric column. Only 2024 is loaded there; the dashboard's five-year trend comes from the laptop build. A run with a duplicated row stopped at the checks and built no marts, and a run with nothing new stopped after the first task.

Serverless compute refuses `cache()`, so [`io.py`](notebooks/utils/io.py) skips it there, and it treats a bad cast as an error, so the laptop and CI now do too.

**Azure (original path, retired).** Requires a subscription.

```bash
cd infrastructure && terraform init
terraform apply -var="service_principal_object_id=<your-sp-object-id>"
az ad sp credential reset --id <your-sp-app-id>
az keyvault secret set --vault-name kv-healthcare-plat-dev --name sp-databricks-client-secret --value '<rotated-secret>'
```

Terraform provisions the resource group, ADLS Gen2 (HNS, TLS 1.2, LRS), Key Vault, role assignment, Data Factory and a Premium Databricks workspace. Upload `notebooks/`, attach a Photon cluster with **10-minute auto-terminate** (a standing FinOps invariant), and run `00 → 01 → 02 → 03 → 99 → 04 → 100` with the `source_year` widget set. Set `AZURE_STORAGE_ACCOUNT` on the cluster and every table resolves to an `abfss://` path.

**Authentication.** Databricks reads the SP client secret from a Key-Vault-backed scope, which authenticates to ADLS via OAuth 2.0 client credentials. Locally there is no authentication at all: `configure_adls_oauth()` returns early and the `dbutils.secrets` shim *raises* rather than returning a placeholder. No secret has ever been committed — verified across full history.

**marimo reactive app.** Reads the latest loaded year. Needs `pip install marimo plotly` on top of the pinned set.

```bash
marimo edit dashboard/medicare_analytics_dashboard.py
```

**Power BI.** The star schema, full DAX measure set and a click-by-click build guide are in [`powerbi/`](powerbi/). Run `python pipeline/export_powerbi.py` to emit Gold as Parquet. **Power BI Desktop is Windows-only, so there is no `.pbix` here** — the model is fully specified and the build is mechanical, but it needs a Windows machine. The static dashboard is the primary serving layer.

</details>

<details>
<summary><b>Repository layout</b></summary>

```
docs/                      # THE DELIVERABLE — GitHub Pages
├── index.html             # Dashboard + inlined 90 KB payload
├── explore.html           # Pivot builder + SQL box
├── js/                    # format · charts · panels · guardrails · engine · live · permalink
└── data/*.parquet         # Tiered query surface, 65 MB

pipeline/                  # Local reproduction harness (no Azure)
├── ingest.py              # Find, download and verify one CMS year
├── run_local.py           # Run the notebook chain for one year in one JVM
├── publish_dashboard.py   # Gold → payload, chained into the builder + parity gate
├── build_explorer_data.py # Gold → tiered Parquet
├── releases.json          # CMS releases the dashboard was built from
├── page_facts.py          # Fill the numbers quoted in the page's prose
├── compare_databricks.py  # One year on Databricks against the local build
├── stamp_assets.py        # Content-hash the dashboard's script/style tags
├── verify_explorer_parity.py
└── RUN_LOG.md             # Transcript of real runs

notebooks/                 # PySpark medallion (Databricks OR local), thin callers
├── utils/                 # transforms.py is the logic; dq.py the checks; paths.py the chokepoint
└── tests/                 # Spark tests, including the whole chain end to end

databricks.yml             # The pipeline as a scheduled Databricks job
.github/workflows/         # CI, and a monthly check for new CMS releases
powerbi/                   # MODEL.md · MEASURES.md · BUILD_GUIDE.md
dashboard/                 # marimo reactive app
infrastructure/            # Terraform IaC
```

</details>

<details>
<summary><b>About the data</b> — source, grain, and three caveats that shape everything</summary>

[**Medicare Physician & Other Practitioners — by Provider and Service (2020–2024)**](https://data.cms.gov/provider-summary-by-type-of-service/medicare-physician-other-practitioners/medicare-physician-other-practitioners-by-provider-and-service) · CMS · about 9.7 million rows a year · **Public Domain**

Grain: `NPI × HCPCS × place-of-service`, 28 columns. The dataset reports **Submitted Charge**, **Medicare Allowed**, **Medicare Paid**, and **Medicare Standardized** (paid, with geographic adjustment removed) — the relationships between those four drive every insight here.

- **Suppression.** CMS withholds any provider-service row covering fewer than 11 beneficiaries. Against its national file, these records hold about 81% of 2024 payments and about 56% of drug payments.
- **Participation is a service attribute.** The flag is "Y" when at least one claim for that provider, procedure and setting was participating or accepted assignment. It cannot count non-participating providers.
- **`Tot_Benes` is not a patient count.** It is per-row, so summing across procedures double-counts patients. Every per-beneficiary figure here is labelled a *proxy*.

Published by the Centers for Medicare & Medicaid Services. This is independent analytical work, not affiliated with or endorsed by CMS, and nothing here is a finding of fraud, waste, or abuse — billing variation has many legitimate causes including case mix, geography, and practice setting.

</details>

---

**Zaid Shaikh** — MS Computer Science, Northeastern University Seattle. Licensed [MIT](LICENSE.md).

[![LinkedIn](https://img.shields.io/badge/LinkedIn-0077B5?style=for-the-badge&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/zaidshaikhengineer/)
[![GitHub](https://img.shields.io/badge/GitHub-100000?style=for-the-badge&logo=github&logoColor=white)](https://github.com/DiazSk)
