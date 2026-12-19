# Datasets

Public data used to test the dashboard-builder skill.

| File | Rows | Source | Used for |
|---|---|---|---|
| seattle_weather.csv | 1,461 | vega-datasets, https://github.com/vega/vega-datasets (daily Seattle weather 2012-2015) | time series, categories, numeric spread |
| titanic.csv | 891 | https://github.com/datasciencedojo/datasets (Titanic passenger list) | rates, missing values, numeric-as-category |

The test specs are in `tests/`. Run, from the repository root:

    python dashboard-builder/scripts/generate_app.py --config tests/spec_weather.json --out dashboard_output
    python dashboard-builder/scripts/check_app.py dashboard_output
