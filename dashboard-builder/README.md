# dashboard-builder

An agent skill that turns a data file and a plain-language request into an interactive
Plotly Dash dashboard. It follows the open SKILL.md format: a folder with a SKILL.md
(front matter plus instructions), helper scripts and a template. It uses only Python and
shell commands, so any agent harness that can load a skill folder and run commands can
use it without changes.

## What is inside

```
dashboard-builder/
  SKILL.md                  instructions the agent follows
  README.md                 this file
  requirements.txt          dash, pandas, plotly, openpyxl
  scripts/
    profile_data.py         columns, types, missing values, sample rows
    generate_app.py         checks a JSON spec against the data, builds the app
    check_app.py            syntax check, self-test, and a real server start
    build_dashboard.py      generate and check in one command (what SKILL.md tells the agent to run)
  templates/
    app_template.py        the dashboard app (reads dashboard_config.json)
    config_example.json    example spec for a loans file
  examples/
    make_sample_loans.py   writes a small synthetic loans.csv for trying the skill
```

## Install

1. Copy the whole `dashboard-builder` folder into the skills folder of your harness
   (the place where it looks for `SKILL.md` files), or point the harness at it.
2. Install the packages once: `python -m pip install -r dashboard-builder/requirements.txt`
   (Python 3.10 or newer, Windows or Linux).

## Try it without an agent

```
python dashboard-builder/examples/make_sample_loans.py loans.csv
python dashboard-builder/scripts/profile_data.py loans.csv
```
Copy `templates/config_example.json` to `dashboard_spec.json`, set `"data_file": "loans.csv"`, then:
```
python dashboard-builder/scripts/build_dashboard.py --config dashboard_spec.json --out dashboard_output
python dashboard_output/app.py
```
Open http://127.0.0.1:8050.

## Ask an agent

> Here is loans.csv. Build a dashboard showing monthly disbursement trend, NPL % by branch,
> and the top 10 borrowers, with a filter for product type.

The agent should pick the skill from its description, profile the data, write a spec,
generate the app, run the check, and report back.

## Design choices

- The agent writes a small JSON spec, not code. Small local models follow this reliably,
  and the template is tested, so results are consistent.
- `generate_app.py` rejects unknown columns, wrong types and missing fields with a clear
  message, so the agent can correct itself.
- `check_app.py` runs every chart with and without each filter, then starts the real server
  and loads the page and callbacks. A passing check means the app works.

## Safety

- The data file is opened read-only and never copied or changed.
- Values from the data are shown as plain text only and are never executed.
  Column names in the spec are matched against the real columns before use.
- The dashboard binds to 127.0.0.1 and makes no network calls. Charts, scripts and styles
  are served locally and no CDN, web font or API is used.

## Limits

- Reads CSV, TSV, Excel and JSON files that fit in memory (the generator refuses files over 200 MB).
- One table per dashboard; no joins. Prepare a merged file first if you need one.
- The `scatter` chart shows a random sample of 5,000 points when there are more.
