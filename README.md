# Medicare Reimbursement Gap Analyzer

[![CI](https://github.com/DiazSk/medicare-reimbursement-gap-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/DiazSk/medicare-reimbursement-gap-analyzer/actions/workflows/ci.yml)

**A PySpark and Delta Lake pipeline over five years of Medicare payment records, 48.5 million rows, with a dashboard that runs SQL in your browser.**

### **[Open the live dashboard](https://diazsk.github.io/medicare-reimbursement-gap-analyzer/)** · **[Query the data yourself](https://diazsk.github.io/medicare-reimbursement-gap-analyzer/explore.html)**

`PySpark` · `Delta Lake` · `Databricks` · `Unity Catalog` · `SQL` · `Python` · `DuckDB` · `GitHub Actions` · `Terraform`

## The problem

Every year Medicare publishes what each provider charged, and was paid, for each procedure: about 9.7 million rows in a 3 GB file. Old years are sometimes replaced, small rows are withheld, and the columns are easy to misread. This project loads those files reliably, keeps provider history across years, and tests five hypotheses about Medicare billing.

## Architecture

![CMS files are downloaded and verified, then pass through Bronze, Silver, a Gold star schema, 25 data checks and the marts, using one set of notebooks. The notebooks run on a laptop for all five years, on Databricks as a monthly job for the latest year, and originally ran on Azure, now retired. The marts feed a static dashboard and a Power BI model.](docs/diagrams/architecture.svg)

| | |
|---|---|
| **Scale** | 48,531,184 records, 2020 to 2024 |
| **Speed** | 3 to 6 minutes per year on a laptop, about 4 minutes of compute on Databricks |
| **Automation** | A monthly Databricks job loads CMS's newest year, and stops after one step when there is nothing new |
| **Quality** | 25 data checks, 13 dashboard-to-data checks and 358 automated tests |

## Three decisions

**1. A year is the unit of work.** CMS republishes old years, so a load replaces exactly one year. Running it twice changes nothing.

**2. Provider history is rebuilt, not merged.** Years can arrive in any order, and `MERGE` applied out of order corrupts a type 2 dimension. Comparing each provider's consecutive years gives the same answer in any order. Of 1,528,463 providers, 205,853 changed specialty, credential, state or ZIP.

**3. A check has to prove it can fail.** Two of my first 13 data checks could never fail, because of a NULL inside `isin()`. Now every check has a test that corrupts good data and requires that check to notice. Checks run before the marts, so a failed check leaves the marts as they were.

The other five, with what each one costs, are in [Design decisions](docs/DECISIONS.md).

## Results

I wrote five hypotheses before the transformations. Figures are for 2024.

| Hypothesis | Verdict |
|---|---|
| Location changes what Medicare pays for the same services | ✅ From **5.2% below** the standard amount in Arkansas to **18.4% above** it in Alaska |
| Drug payments go to a small group of providers | ✅ The top 1% hold **49.3%** (Gini 0.917). These records cover about 56% of national drug payments |
| Markup differs by credential | 🔄 **True, for the wrong reason.** Nurse practitioners and physician assistants charge about what physicians do ($255 and $272 vs $264), but Medicare allows them about 17% less |
| Non-participating providers cost patients more | ⚪ **This file can't say.** On matched services, Medicare leaves about the same share unpaid: 27.7% vs 27.2% |
| Care in a hospital or other facility costs Medicare more | ⚪ **This file can't say.** 820 of 989 codes pay the physician less there, but the facility's own fee is in another dataset |

Before loading the other years I wrote down [three predictions and what would disprove them](docs/HYPOTHESES.md). All three held. The clearest: nurse practitioners and physician assistants went from 15.6% of office visits in 2020 to **21.1%** in 2024.

An earlier version of this project published several wrong claims. They are listed, with causes, under [Corrections](https://diazsk.github.io/medicare-reimbursement-gap-analyzer/#corrections).

## Run it

Needs Python 3.11, Java 8, 11 or 17, 16 GB of RAM and about 6 GB of free disk. No cloud account.

```bash
git clone --depth 1 https://github.com/DiazSk/medicare-reimbursement-gap-analyzer.git && cd medicare-reimbursement-gap-analyzer
uv venv --python 3.11 .venv-local && uv pip install --python .venv-local/bin/python -r requirements-local.txt
.venv-local/bin/python -m pytest notebooks/tests -q         # the whole pipeline on a small made-up dataset
.venv-local/bin/python pipeline/ingest.py 2024              # download and verify one year, 3 GB, resumable
.venv-local/bin/python pipeline/run_local.py --year 2024    # Bronze to marts, about 5 minutes
.venv-local/bin/python pipeline/publish_dashboard.py        # rebuild the dashboard data
python3 -m http.server -d docs 8000                         # http://localhost:8000
```

Repeat the `ingest` and `run_local` lines for other years, in any order. To run it on Databricks, Azure, marimo or Power BI, see [Running it elsewhere](docs/RUNNING.md).

## Where things are

| Path | What it holds |
|---|---|
| [`notebooks/utils/transforms.py`](notebooks/utils/transforms.py) | Every transformation, as plain functions. The notebooks only call them |
| [`notebooks/utils/dq.py`](notebooks/utils/dq.py) | The 25 data checks |
| [`notebooks/tests/`](notebooks/tests) | Spark tests, including the full pipeline end to end |
| [`pipeline/`](pipeline) | Download and verification, the local runner, publishing, and the dashboard checks |
| [`databricks.yml`](databricks.yml) | The scheduled Databricks job |
| [`docs/`](docs) | The dashboard, served by GitHub Pages |
| [`infrastructure/`](infrastructure), [`powerbi/`](powerbi), [`dashboard/`](dashboard) | Terraform for the Azure version, the Power BI model, and a marimo app |

## About the data

[Medicare Physician & Other Practitioners, by Provider and Service](https://data.cms.gov/provider-summary-by-type-of-service/medicare-physician-other-practitioners/medicare-physician-other-practitioners-by-provider-and-service), published by CMS, public domain. Each row is one provider, procedure and place of service for a year. It is a summary, not an individual claim, and rows with fewer than 11 patients are withheld.

This is independent work, not affiliated with CMS. Nothing here is a finding of fraud, waste or abuse: billing varies for many legitimate reasons.

---

**Zaid Shaikh**, MS Computer Science, Northeastern University Seattle · [LinkedIn](https://www.linkedin.com/in/zaidshaikhengineer/) · [GitHub](https://github.com/DiazSk) · [MIT license](LICENSE.md)
