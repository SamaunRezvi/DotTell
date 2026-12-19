#!/usr/bin/env python3
"""Validate a dashboard spec against the data and build the dashboard app.

Usage:
    python scripts/generate_app.py --config my_spec.json [--out dashboard_output]

The spec is a small JSON file (see templates/config_example.json). Paths in it
are relative to the folder you run the command from. The script checks every
column name against the real data, then copies templates/app_template.py to
<out>/app.py and writes <out>/dashboard_config.json. The data file is only
read, never written, and it is not copied.
"""
import argparse
import difflib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import pandas as pd
    from profile_data import parse_dates, read_table
except ImportError as err:
    sys.exit(f"ERROR: {err}. Run: python -m pip install -r requirements.txt")

TEMPLATE = os.path.join(HERE, "..", "templates", "app_template.py")
CHART_TYPES = {"line", "bar", "hbar", "pie", "scatter", "hist", "box", "heatmap", "table"}
AGGS = {"sum", "mean", "median", "min", "max", "count", "nunique", "share"}
NUMERIC_AGGS = {"sum", "mean", "median", "min", "max"}
FILTER_TYPES = {"dropdown", "date_range", "range"}
FREQS = {"D", "W", "M", "Q", "Y"}
# Fields each chart type must have.
REQUIRED = {"line": ["x"], "bar": ["x"], "hbar": ["x"], "pie": ["x"], "scatter": ["x", "y"], "hist": ["x"],
            "box": ["x", "y"], "heatmap": ["x", "y"], "table": ["x"]}
COLUMN_FIELDS = ("x", "y", "color", "size", "value")
ALLOWED = {
    "top": {"title", "subtitle", "data_file", "filters", "kpis", "charts"},
    "filter": {"column", "label", "type"},
    "kpi": {"label", "column", "agg", "format", "unit", "match"},
    "chart": {"type", "title", "x", "y", "agg", "match", "freq", "top_n", "sort", "color", "size", "value", "bins",
              "x_label", "y_label", "unit", "wide"},
}
SEE = "Copy the structure of templates/config_example.json."


def check_shape(cfg):
    """Catch an invented structure early, with messages a small model can act on."""
    problems = []
    if not isinstance(cfg, dict):
        return ["the spec must be a JSON object. " + SEE]
    for name in sorted(set(cfg) - ALLOWED["top"]):
        problems.append(f"unknown top-level key '{name}'. Allowed: {sorted(ALLOWED['top'])}")
    for key, kind in (("filters", "filter"), ("kpis", "kpi"), ("charts", "chart")):
        items = cfg.get(key, [])
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            problems.append(f"'{key}' must be a list of objects, like [{{...}}, {{...}}]. {SEE}")
            continue
        for n, item in enumerate(items, 1):
            for name in sorted(set(item) - ALLOWED[kind]):
                problems.append(f"{kind} {n}: unknown key '{name}'. Put fields directly in the {kind} "
                                f"object. Allowed: {sorted(ALLOWED[kind])}")
    return problems


def fail(problems):
    print("SPEC HAS PROBLEMS:")
    for p in problems:
        print("  - " + p)
    sys.exit(1)


def numeric_share(series):
    if pd.api.types.is_numeric_dtype(series):
        return 1.0
    text = series.dropna().astype(str).str.replace(",", "", regex=False).str.replace("%", "", regex=False)
    return pd.to_numeric(text, errors="coerce").notna().mean() if len(text) else 0.0


def date_share(series):
    if pd.api.types.is_datetime64_any_dtype(series):
        return 1.0
    text = series.dropna()
    return parse_dates(text).notna().mean() if len(text) else 0.0


def validate(cfg, df):
    problems, warns = check_shape(cfg), []
    if problems:
        return problems, warns
    cols = list(df.columns)

    def check_col(name, where):
        if name not in cols:
            hint = difflib.get_close_matches(str(name), cols, n=2)
            problems.append(f"{where}: column '{name}' not found" + (f" (did you mean {hint}?)" if hint else ""))
            return False
        return True

    def need_numeric(name, where):
        if check_col(name, where) and numeric_share(df[name]) < 0.8:
            problems.append(f"{where}: column '{name}' is not numeric, so it cannot be summed or averaged")

    for key in ("title", "data_file", "charts"):
        if not cfg.get(key):
            problems.append(f"missing required field '{key}'")
    if problems:
        return problems, warns

    for i, f in enumerate(cfg.get("filters", [])):
        where = f"filter {i + 1}"
        if f.get("type", "dropdown") not in FILTER_TYPES:
            problems.append(f"{where}: type must be one of {sorted(FILTER_TYPES)}")
        f.setdefault("type", "dropdown")
        if not check_col(f.get("column"), where):
            continue
        if f["type"] == "date_range" and date_share(df[f["column"]]) < 0.8:
            problems.append(f"{where}: column '{f['column']}' does not look like a date")
        if f["type"] == "range":
            need_numeric(f["column"], where)

    for i, k in enumerate(cfg.get("kpis", [])):
        where = f"kpi {i + 1}"
        agg = k.get("agg", "count")
        if agg not in AGGS:
            problems.append(f"{where}: agg must be one of {sorted(AGGS)}")
        if not k.get("label"):
            problems.append(f"{where}: label is required")
        if agg != "count" and not k.get("column"):
            problems.append(f"{where}: column is required for agg '{agg}'")
        if agg == "share" and not k.get("match"):
            problems.append(f"{where}: 'match' (list of values counted as a hit) is required for agg 'share'")
        if k.get("column"):
            (need_numeric if agg in NUMERIC_AGGS else check_col)(k["column"], where)

    kinds = set()
    for i, c in enumerate(cfg.get("charts", [])):
        where = f"chart {i + 1} ({c.get('title', 'no title')})"
        t = c.get("type")
        if t not in CHART_TYPES:
            problems.append(f"{where}: type must be one of {sorted(CHART_TYPES)}")
            continue
        kinds.add(t)
        if not c.get("title"):
            problems.append(f"{where}: title is required")
        missing = [f for f in REQUIRED[t] if not c.get(f)]
        if missing:
            problems.append(f"{where}: missing field(s) {missing}")
            continue
        agg = c.setdefault("agg", "count")
        if agg not in AGGS:
            problems.append(f"{where}: agg must be one of {sorted(AGGS)}")
        if agg == "share" and not c.get("match"):
            problems.append(f"{where}: 'match' is required for agg 'share'")
        if agg != "count" and t in ("line", "bar", "hbar", "pie", "table") and not c.get("y"):
            problems.append(f"{where}: 'y' (the column to aggregate) is required for agg '{agg}'")
        if t == "heatmap" and agg != "count" and not c.get("value"):
            problems.append(f"{where}: 'value' is required for a heatmap with agg '{agg}'")
        for field in COLUMN_FIELDS:
            if c.get(field):
                check_col(c[field], f"{where} field '{field}'")
        if t == "line":
            c.setdefault("freq", "M")
            if c["freq"] not in FREQS:
                problems.append(f"{where}: freq must be one of {sorted(FREQS)}")
            if c["x"] in cols and date_share(df[c["x"]]) < 0.8:
                problems.append(f"{where}: x column '{c['x']}' is not a date column")
        if agg in NUMERIC_AGGS and t != "scatter":
            target = c.get("value") if t == "heatmap" else c.get("y")
            if target:
                need_numeric(target, where)
        if t == "scatter":
            for field in ("x", "y"):
                need_numeric(c[field], where)
        if t == "hist":
            need_numeric(c["x"], where)
        if t == "box":
            need_numeric(c["y"], where)
        if t in ("bar", "hbar", "pie", "box", "heatmap") and c["x"] in cols and df[c["x"]].nunique() > 200 and not c.get("top_n"):
            warns.append(f"{where}: '{c['x']}' has {df[c['x']].nunique()} distinct values; set top_n")

    if len(kinds) < 3:
        problems.append(f"only {len(kinds)} chart type(s) used ({sorted(kinds)}); use at least 3 different types, "
                        "for example add a line, hist, box or pie chart that fits the data")
    if not cfg.get("filters"):
        problems.append("no filters defined; add at least one filter (a dropdown on a category column)")
    return problems, warns


def main():
    ap = argparse.ArgumentParser(description="Validate a dashboard spec and generate the app.")
    ap.add_argument("--config", required=True, help="path to the JSON spec")
    ap.add_argument("--out", default="dashboard_output", help="output folder (default: dashboard_output)")
    args = ap.parse_args()

    try:
        with open(args.config, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except FileNotFoundError:
        sys.exit(f"ERROR: spec file not found: {args.config}")
    except json.JSONDecodeError as err:
        lines = open(args.config, encoding="utf-8").read().splitlines()
        start = max(err.lineno - 3, 0)
        shown = "\n".join(f"{n + 1:4}: {lines[n]}" for n in range(start, min(err.lineno + 1, len(lines))))
        sys.exit(f"ERROR: spec is not valid JSON: {err}\nNear the error:\n{shown}\n"
                 "Fix: write the whole spec file again with valid JSON (double quotes, commas between items).")

    data_path = cfg.get("data_file", "")
    if not os.path.isfile(data_path):
        sys.exit(f"ERROR: data file not found: {data_path!r}. Paths are relative to the current folder ({os.getcwd()}). Fix data_file in the spec, and do not cd into the skill folder.")
    if os.path.getsize(data_path) > 200 * 1024 * 1024:
        sys.exit("ERROR: the data file is over 200 MB. Sample or aggregate it first.")
    try:
        df, _ = read_table(data_path)
    except Exception as err:
        sys.exit(f"ERROR: could not read the data file: {err}")
    df.columns = [str(c).strip() for c in df.columns]

    problems, warns = validate(cfg, df)
    if problems:
        fail(problems)

    out_dir = os.path.abspath(args.out)
    if os.path.abspath(data_path) in (os.path.join(out_dir, "app.py"), os.path.join(out_dir, "dashboard_config.json")):
        sys.exit("ERROR: the output folder would overwrite the data file. Choose another --out.")
    os.makedirs(out_dir, exist_ok=True)
    try:
        rel = os.path.relpath(os.path.abspath(data_path), out_dir)
    except ValueError:  # different drive on Windows
        rel = os.path.abspath(data_path)
    cfg["data_file"] = rel.replace("\\", "/")

    shutil.copyfile(TEMPLATE, os.path.join(out_dir, "app.py"))
    with open(os.path.join(out_dir, "dashboard_config.json"), "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)

    for w in warns:
        print("WARNING: " + w)
    print(f"OK: wrote {os.path.join(args.out, 'app.py')} and dashboard_config.json "
          f"({len(cfg['charts'])} charts, {len(cfg.get('kpis', []))} KPIs, {len(cfg.get('filters', []))} filters)")
    print(f"Next: python scripts/check_app.py {args.out}")


if __name__ == "__main__":
    main()
