# DAX measure set

Create these in a dedicated `_Measures` table (**Home → Enter data**, one blank
table named `_Measures`, delete its placeholder column) so they group together in
the Fields pane instead of hiding inside the fact table.

Values in the comments are the expected result against the 2024 data with no
filters applied — use them to confirm the model is wired correctly. They match the
published dashboard in `docs/`.

## Core aggregates (require `fact_provider_service`)

```dax
Medicare Paid =
SUM ( fact_provider_service[Tot_Mdcr_Pymt_Amt] )
-- unfiltered: $97.29B

Submitted Charges =
SUM ( fact_provider_service[Tot_Sbmtd_Chrg] )

Medicare Allowed =
SUM ( fact_provider_service[Tot_Mdcr_Alowd_Amt] )

Standardized Paid =
SUM ( fact_provider_service[Tot_Mdcr_Stdzd_Amt] )

Total Services =
SUM ( fact_provider_service[Tot_Srvcs] )

Beneficiary Proxy =
SUM ( fact_provider_service[Tot_Benes] )
-- Named "proxy" on purpose: this sums a per-row beneficiary count, so a patient
-- seen for three procedures is counted three times. It is NOT a patient count.

Providers =
DISTINCTCOUNT ( fact_provider_service[npi] )
-- unfiltered: 1,207,401

Procedure Codes =
DISTINCTCOUNT ( fact_provider_service[hcpcs_cd] )
-- unfiltered: 6,471
```

## Ratios

Always divide measures, never columns, and always with `DIVIDE` so a zero
denominator yields blank rather than an error.

```dax
Markup Ratio =
DIVIDE ( [Submitted Charges], [Medicare Allowed] )
-- Service-weighted by construction: both sides are already dollar totals, so this
-- is the correct weighted ratio. AVERAGE(Markup_Ratio) would weight every
-- provider-service row equally and is wrong.

Medicare Payment Rate =
DIVIDE ( [Medicare Paid], [Medicare Allowed] )

Geographic Premium =
[Medicare Paid] - [Standardized Paid]

Geographic Premium % =
DIVIDE ( [Geographic Premium], [Standardized Paid] )
```

## Participation (Hero 02)

CMS sets the participation flag per provider, procedure and setting. A provider can have both
kinds of record, so there is no measure of "non-participating providers" here. The mart compares
the share of the allowed amount Medicare left unpaid, on services that have both kinds of record.

```dax
Unpaid Share, Non-Participating =
DIVIDE (
    SUM ( gold_hero_non_par_premium[unpaid_nonpar] ),
    SUM ( gold_hero_non_par_premium[matched_allowed] )
)
-- unfiltered: 27.7%

Unpaid Share, Participating =
DIVIDE (
    SUM ( gold_hero_non_par_premium[unpaid_expected] ),
    SUM ( gold_hero_non_par_premium[matched_allowed] )
)
-- unfiltered: 27.2%

Unpaid Share Gap (reliable only) =
-- With a handful of providers one unusual biller moves the share by several points.
IF (
    SUM ( gold_hero_non_par_premium[n_providers_nonpar] ) >= 30,
    [Unpaid Share, Non-Participating] - [Unpaid Share, Participating]
)
```

## Drug concentration (Hero 03)

```dax
Drug Paid =
CALCULATE ( [Medicare Paid], dim_hcpcs[is_drug] = TRUE )

Drug Share of Payments =
DIVIDE ( [Drug Paid], [Medicare Paid] )

Drug-Billing Providers =
CALCULATE ( [Providers], dim_hcpcs[is_drug] = TRUE )
-- unfiltered: 215,904

Drug-Dependent Providers =
-- Providers whose drug payments exceed 60% of their total. The mart already
-- carries the flag, so this counts rather than recomputes.
CALCULATE (
    DISTINCTCOUNT ( gold_hero_jcode_concentration[npi] ),
    gold_hero_jcode_concentration[is_drug_dependent] = TRUE
)
-- unfiltered: 50,564

Top 1% Share of Drug Spend =
-- Reads the Lorenz curve the Gold mart already computed: find the cumulative drug
-- share at the 99th percentile of providers and take the complement.
VAR AtP99 =
    CALCULATE (
        MAX ( gold_hero_jcode_concentration[cum_share_drug] ),
        gold_hero_jcode_concentration[cum_share_providers] <= 0.99
    )
RETURN 1 - AtP99
-- unfiltered: 49.3%
```

## Credentials markup (Hero 04)

The mart is pivoted one column per tier, so these are plain aggregates. Averaging
across codes is safe here because each row is already service-weighted within its code.

```dax
Markup — Physician =
AVERAGE ( gold_hero_credentials_markup[Physician_MD_DO_markup] )

Markup — Nurse Practitioner =
AVERAGE ( gold_hero_credentials_markup[Nurse_Practitioner_markup] )

Markup — Physician Assistant =
AVERAGE ( gold_hero_credentials_markup[Physician_Assistant_markup] )

Markup — Specialist =
AVERAGE ( gold_hero_credentials_markup[Specialist_markup] )

Markup Spread (PA − Physician) =
[Markup — Physician Assistant] - [Markup — Physician]
-- Positive across all six shared E&M codes. The direction is the finding:
-- non-physician practitioners submit the HIGHER multiple of the allowed amount.
```

Filter these visuals to `gold_hero_credentials_markup[is_shared_e_and_m] = TRUE`
for the six codes all tiers bill. Across those codes the averages run
2.34x for physicians, 2.79x for nurse practitioners, 2.85x for PAs, 1.88x for specialists.

## Site of service (Hero 05)

```dax
Facility Premium =
SUM ( gold_hero_site_neutral[site_neutral_savings] )
-- unfiltered: −$4.42B. NEGATIVE, and that is correct -- see the caveat below.

Facility Premium (positive tail) =
CALCULATE (
    SUM ( gold_hero_site_neutral[site_neutral_savings] ),
    gold_hero_site_neutral[site_neutral_savings] > 0
)
-- $1.02B

Facility Premium (negative tail) =
CALCULATE (
    SUM ( gold_hero_site_neutral[site_neutral_savings] ),
    gold_hero_site_neutral[site_neutral_savings] < 0
)
-- −$5.45B

Codes Paying More in Facility =
CALCULATE (
    COUNTROWS ( gold_hero_site_neutral ),
    gold_hero_site_neutral[site_ratio] > 1
)
-- 159 of 989

Median Facility-to-Office Ratio =
MEDIAN ( gold_hero_site_neutral[site_ratio] )
-- 0.59x
```

**Do not label `Facility Premium` as "savings."** This dataset contains only the
physician's professional fee. When a procedure is performed in a facility, Medicare's
fee schedule moves the practice-expense component out of the physician's payment and
pays the hospital separately under OPPS — a different dataset entirely. 820 of 989
codes therefore pay the physician *less* in a facility. The measure shows where
payment **moved**, not money saved. Two cataract codes are excluded because optometrists
bill the aftercare by the day, so a "service" is not the same thing in both settings. A real site-neutral estimate requires joining
OPPS data.

## Formatting

Set these once per measure in **Measure tools**:

| Measures | Format |
|---|---|
| All dollar measures | Currency, 0 decimals, thousands separator |
| `*Share*`, `*%*`, `Medicare Payment Rate` | Percentage, 1 decimal |
| `Markup*`, `Median Facility-to-Office Ratio` | Decimal, 2 decimals |
| `Providers`, `*Codes*`, `Total Services`, `Beneficiary Proxy` | Whole number, thousands separator |
