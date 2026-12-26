# Running it elsewhere

The [README](../README.md#run-it) covers a laptop. The same notebooks also run on Databricks and, originally, Azure.

## Databricks Free Edition

The job downloads from CMS itself, so nothing needs uploading.

```bash
databricks auth login
databricks bundle deploy -t prod
databricks bundle run medicare_lakehouse -t prod                       # the newest year
databricks bundle run medicare_lakehouse -t prod --params year=2023    # any other, after 2024
```

[`databricks.yml`](../databricks.yml) defines the job: download, stop if nothing is new, then Bronze, Silver, dimensions, fact, checks, marts. The `prod` target runs monthly; `dev` uses its own schema and has no active schedule.

The first production run, on 25 December 2026, loaded 2024 unattended:

| | |
|---|---|
| Download and verify 3 GB | 59 seconds |
| Records through all 25 checks | 9,781,251 |
| Compute time | 4 min 21 s |
| Start to finish, with serverless start-up | 10.9 minutes |
| Tables matching the laptop build | 13 of 13 |

A run with a duplicated row stopped at the checks and built no marts. A run with nothing new stopped after the first task. Only 2024 is loaded there; the five-year trend comes from the laptop build.

## Azure (the original, retired)

Requires a subscription. Azure last ran the single-year version of these notebooks.

```bash
cd infrastructure && terraform init
terraform apply -var="service_principal_object_id=<your-sp-object-id>"
az ad sp credential reset --id <your-sp-app-id>
az keyvault secret set --vault-name kv-healthcare-plat-dev --name sp-databricks-client-secret --value '<rotated-secret>'
```

Terraform provisions the resource group, ADLS Gen2, Key Vault, role assignment, Data Factory and a Premium Databricks workspace. Upload `notebooks/`, attach a cluster with a 10-minute auto-terminate, and run `00 → 01 → 02 → 03 → 99 → 04 → 100` with the `source_year` widget set. Set `AZURE_STORAGE_ACCOUNT` on the cluster and every table resolves to an `abfss://` path.

Databricks reads the service principal's secret from a Key Vault-backed scope. Locally there is no authentication: `configure_adls_oauth()` returns early, and asking for a secret raises an error.

## marimo

A reactive notebook app over the latest loaded year. It needs `marimo` and `plotly` on top of the pinned requirements.

```bash
marimo edit dashboard/medicare_analytics_dashboard.py
```

## Power BI

The star schema, DAX measures and a step-by-step build guide are in [`powerbi/`](../powerbi/). `python pipeline/export_powerbi.py` writes Gold as Parquet. There is no `.pbix` file here, because Power BI Desktop only runs on Windows.
