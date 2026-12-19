# DotTell

A portable agent skill that turns a data file and a plain-language request into an
interactive Plotly Dash dashboard. The skill itself lives in
[dashboard-builder/](dashboard-builder/) and follows the open SKILL.md format, so any agent
harness that can load a skill folder and run Python commands can use it unchanged.

## Repository layout

| Path | What it holds |
|---|---|
| `dashboard-builder/` | The skill: SKILL.md, scripts, app template, requirements, README |
| `datasets/` | Public datasets used for testing, with their sources |
| `tests/` | Pytest suite and the dashboard specs used for the sample dashboards |
| `report/` | Test report and screenshots of the generated dashboards |
| `.github/workflows/` | CI: tests on Linux and Windows, Python 3.10 and 3.12 |

## Quick start

```
python -m pip install -r dashboard-builder/requirements.txt
python dashboard-builder/scripts/profile_data.py datasets/titanic.csv
python dashboard-builder/scripts/generate_app.py --config tests/spec_titanic.json --out dashboard_output
python dashboard-builder/scripts/check_app.py dashboard_output
python dashboard_output/app.py
```

Then open http://127.0.0.1:8050.

## Tests

```
python -m pip install pytest
python -m pytest -q
```

The suite checks the SKILL.md front matter, a portability lint (no absolute paths, no
harness tool names, no external URLs in the dashboard), data profiling, spec validation
errors, the full generate-and-check pipeline on three datasets, and that the input data
file is never modified.

## Tested harnesses

The unchanged skill folder was run in two harnesses with two datasets, including a local
8B model. Both finished with a passing check. The full log, including the eight attempts
the local model needed and what each one changed in the skill, is in
[report/harness_test_log.md](report/harness_test_log.md). Continuous integration runs the
test suite on Linux and Windows.

## Licence

MIT. See [LICENSE](LICENSE).
