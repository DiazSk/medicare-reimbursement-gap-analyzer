# Trend hypotheses, 2020–2024

Written and committed before the multi-year query was run, with the threshold that would
count as being wrong. The metrics are defined in `notebooks/utils/transforms.py::trend_yearly`.

| # | Hypothesis | It is wrong if |
|---|---|---|
| T1 | Nurse practitioners and physician assistants deliver a larger share of office visits every year. | The combined share falls in any year. |
| T2 | Drug payment is about as concentrated in 2024 as in 2020: a few practices already held most of it. | The Gini coefficient moves by more than 0.02 between 2020 and 2024. |
| T3 | The share of national Medicare payment this file covers is stable, so trends in it are not an artifact of CMS hiding small cells. | Coverage moves by more than 3 percentage points between any two years. |

**2020 is not a normal year.** COVID-19 closed offices and moved visits to telehealth. A
change from 2020 to 2021 is read as recovery first and as a trend only if later years agree.

**What this file cannot show.** CMS hides any provider × procedure × setting row with fewer
than 11 patients, so a provider missing from a year may have been hidden and not gone. Visits
billed "incident to" a physician appear under the physician, which understates the T1 share.
