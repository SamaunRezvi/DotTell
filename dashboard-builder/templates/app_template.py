"""Interactive dashboard built from dashboard_config.json (Plotly Dash).

Run:       python app.py [--port 8050]
Self-test: python app.py --selftest

The data file is only ever read. Nothing here calls the network: Dash serves
its own JavaScript, and no external fonts, images or CDNs are used. Column
names come from the config and are checked against the data before use. Cell
values are only ever shown as plain text.
"""
import argparse
import json
import os
import sys
import warnings

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Dash, Input, Output, dash_table, dcc, html

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "dashboard_config.json"), encoding="utf-8") as fh:
    CFG = json.load(fh)

# Okabe-Ito palette: readable for most kinds of colour blindness.
PALETTE = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442", "#999999"]
INK, MUTED, LINE, PAGE = "#1f2933", "#616e7c", "#d9dee4", "#f4f6f8"
NUMERIC_AGGS = {"sum", "mean", "median", "min", "max"}
FILTERS = CFG.get("filters", [])
KPIS = CFG.get("kpis", [])
CHARTS = CFG["charts"]
ERRORS = []


# ---------------------------------------------------------------- data
def column_roles():
    """Work out which columns must be read as dates or as numbers."""
    dates, nums = set(), set()
    for f in FILTERS:
        if f["type"] == "date_range":
            dates.add(f["column"])
        elif f["type"] == "range":
            nums.add(f["column"])
    for k in KPIS:
        if k.get("agg") in NUMERIC_AGGS:
            nums.add(k["column"])
    for c in CHARTS:
        t, agg = c["type"], c.get("agg", "count")
        if c.get("freq"):
            dates.add(c["x"])
        if agg in NUMERIC_AGGS and c.get("y") and t not in ("scatter", "heatmap"):
            nums.add(c["y"])
        if t == "scatter":
            nums.update([c["x"], c["y"]])
            if c.get("size"):
                nums.add(c["size"])
        if t == "hist":
            nums.add(c["x"])
        if t == "box":
            nums.add(c["y"])
        if t == "heatmap" and agg in NUMERIC_AGGS and c.get("value"):
            nums.add(c["value"])
    return dates, nums


def parse_dates(series):
    """Parse dates; fall back to day-first (31/12/2024) when that reads more of them."""
    text = series.astype(str).str.strip().where(series.notna())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        month_first = pd.to_datetime(text, errors="coerce")
        day_first = pd.to_datetime(text, errors="coerce", dayfirst=True)
    return day_first if day_first.notna().sum() > month_first.notna().sum() else month_first


def guard(col, what, before, after):
    """Stop early if reading a column as dates or numbers loses most of its values."""
    if before and after < 0.5 * before:
        raise SystemExit(f"ERROR: column '{col}' cannot be read as {what} ({before - after} of {before} values failed). "
                         "Check the spec: this column is probably used in the wrong role.")


def load_data():
    path = CFG["data_file"]
    if not os.path.isabs(path):
        path = os.path.normpath(os.path.join(HERE, path))
    if not os.path.isfile(path):
        raise SystemExit(f"ERROR: data file not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xls"):
        df = pd.read_excel(path)
    elif ext == ".json":
        df = pd.read_json(path)
    else:
        sep = "\t" if ext == ".tsv" else None
        df = None
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                df = pd.read_csv(path, sep=sep, engine="python", encoding=enc)
                break
            except UnicodeDecodeError:
                continue
        if df is None:
            raise SystemExit(f"ERROR: could not decode {os.path.basename(path)} as text.")
    df.columns = [str(c).strip() for c in df.columns]
    dates, nums = column_roles()
    for c in dates & set(df.columns):
        before = int(df[c].notna().sum())
        df[c] = parse_dates(df[c])
        guard(c, "dates", before, int(df[c].notna().sum()))
    for c in nums & set(df.columns):
        if not pd.api.types.is_numeric_dtype(df[c]):
            text = df[c].astype(str).str.replace(",", "", regex=False).str.replace("%", "", regex=False).str.strip()
            before = int(df[c].notna().sum())
            df[c] = pd.to_numeric(text.where(df[c].notna()), errors="coerce")
            guard(c, "numbers", before, int(df[c].notna().sum()))
    return df, os.path.basename(path)


DF, SOURCE_NAME = load_data()


# ---------------------------------------------------------------- helpers
def norm(v):
    s = str(v).strip().lower()
    return s[:-2] if s.endswith(".0") else s


def compact(v):
    """1234567 -> 1.23M, so numbers stay short on cards."""
    for limit, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= limit:
            return f"{v / limit:.2f}{suffix}"
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}"


def fmt_value(v, style):
    if v is None or pd.isna(v):
        return "n/a"
    if style == "percent":
        return f"{v:.1f}%"
    if style == "int":
        return f"{v:,.0f}"
    if style == "float":
        return f"{v:,.2f}"
    return compact(v)


def summarize(df, by, col, agg, match=None):
    """Aggregate df. Returns a table with a 'value' column, or a scalar when by is empty."""
    if agg == "share":
        df = df[df[col].notna()].copy()
        wanted = {norm(m) for m in (match or [])}
        df["_flag"] = df[col].map(norm).isin(wanted) * 100.0
        col, agg = "_flag", "mean"
    if not by:
        if df.empty:
            return float("nan")
        if agg == "count":
            return int(df[col].notna().sum()) if col else len(df)
        if agg == "nunique":
            return int(df[col].nunique())
        return float(getattr(df[col], agg)())
    grouped = df.groupby(by, dropna=False, observed=True)
    if agg == "count":
        out = grouped[col].count() if col else grouped.size()
    elif agg == "nunique":
        out = grouped[col].nunique()
    else:
        out = getattr(grouped[col], agg)()
    return out.rename("value").reset_index()


AGG_WORDS = {"sum": "Total", "mean": "Average", "median": "Median", "min": "Minimum", "max": "Maximum",
             "nunique": "Distinct", "count": "Count of", "share": "Share of"}


def measure_label(c):
    agg, y, unit = c.get("agg", "count"), c.get("y"), c.get("unit", "")
    if agg == "share":
        return f"{y} in {', '.join(map(str, c.get('match', [])))} (%)"
    if agg == "count" and not y:
        return "Number of rows"
    text = f"{AGG_WORDS[agg]} {y}"
    return f"{text} ({unit})" if unit else text


def group_frame(df, c, group_cols):
    """Copy only the needed columns; label missing categories as 'Unknown'."""
    need = [k for k in dict.fromkeys(group_cols + [c.get("y"), c.get("value"), c.get("size")]) if k]
    d = df[need].copy()
    for g in group_cols:
        col = d[g]
        if pd.api.types.is_datetime64_any_dtype(col):
            continue
        if pd.api.types.is_numeric_dtype(col):
            if col.nunique() > 30:
                continue  # a real measure, keep it numeric
            col = col.map(lambda v: v if pd.isna(v) else (int(v) if float(v).is_integer() else v))
        d[g] = col.astype(object).where(col.notna(), "Unknown").astype(str)
    return d


MIN_GROUP = 5


def hide_small_groups(d, res, x, y, note):
    """A rate from a handful of rows misleads, so leave those groups out and say so."""
    sizes = d[d[y].notna()].groupby(x).size()
    small = sizes[sizes < MIN_GROUP]
    if small.empty:
        return res, note
    names = ", ".join(f"{k} ({v})" for k, v in small.items())
    extra = f"Not shown, fewer than {MIN_GROUP} rows: {names}."
    return res[~res[x].isin(small.index)], f"{note} {extra}".strip()


def missing_note(df, cols):
    cols = [c for c in cols if c and c in df.columns]
    if not cols or df.empty:
        return ""
    n = int(df[cols].isna().any(axis=1).sum())
    return f"{n:,} of {len(df):,} rows have a missing value in {', '.join(cols)} and were left out." if n else ""


def empty_figure(message):
    fig = go.Figure()
    fig.add_annotation(text=message, showarrow=False, font=dict(size=14, color=MUTED))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    fig.update_layout(template="plotly_white", height=360)
    return fig


def finish(fig, c, x_title, y_title, tickfmt=None):
    fig.update_layout(
        template="plotly_white", height=380, title=dict(text=c["title"], x=0.01, font=dict(size=16, color=INK)),
        margin=dict(l=60, r=20, t=60, b=60), font=dict(color=INK), legend_title_text=c.get("color", ""),
        colorway=PALETTE,
    )
    fig.update_xaxes(title_text=x_title)
    fig.update_yaxes(title_text=y_title)
    if tickfmt:
        fig.update_yaxes(tickformat=tickfmt)
    return fig


# ---------------------------------------------------------------- charts
def top_categories(res, x, top_n, sort):
    if "color" in res.columns:
        return res
    res = res.sort_values("value", ascending=(sort == "asc"))
    return res.head(top_n) if top_n else res


def build_chart(df, c):
    """Return (figure_or_rows, note) for one chart spec."""
    t, x, y = c["type"], c.get("x"), c.get("y")
    agg, match, color = c.get("agg", "count"), c.get("match"), c.get("color")
    sort, top_n = c.get("sort", "desc"), c.get("top_n")
    groups = [g for g in (x, color) if g and t in ("line", "bar", "hbar", "pie", "box", "table")]
    value_title = c.get("y_label") or measure_label(c)
    tickfmt = ".1f" if agg == "share" else None

    if t == "line":
        d = group_frame(df, c, groups)
        note = missing_note(d, [x, y if agg in NUMERIC_AGGS or agg == "share" else None])
        d = d.dropna(subset=[x])
        d["_period"] = d[x].dt.to_period(c.get("freq", "M")).dt.to_timestamp()
        res = summarize(d, ["_period"] + ([color] if color else []), y, agg, match).sort_values("_period")
        fig = px.line(res, x="_period", y="value", color=color, markers=True, color_discrete_sequence=PALETTE)
        return finish(fig, c, c.get("x_label") or x, value_title, tickfmt), note

    if t in ("bar", "hbar", "pie"):
        d = group_frame(df, c, groups)
        note = missing_note(df, [y if agg in NUMERIC_AGGS or agg == "share" else None])
        res = summarize(d, groups, y, agg, match)
        if agg == "share" and not color:
            res, note = hide_small_groups(d, res, x, y, note)
        if color:
            keep = res.groupby(x)["value"].sum().sort_values(ascending=(sort == "asc"))
            keep = keep.head(top_n) if top_n else keep
            res = res[res[x].isin(keep.index)]
        else:
            res = top_categories(res, x, top_n or (8 if t == "pie" else None), sort)
        x_title = c.get("x_label") or x
        if t == "pie":
            fig = px.pie(res, names=x, values="value", hole=0.45, color_discrete_sequence=PALETTE)
            fig.update_traces(textinfo="percent+label", textposition="outside")
            fig.update_layout(showlegend=False)
            return finish(fig, c, None, None), note
        if t == "hbar":
            fig = px.bar(res, x="value", y=x, color=color, orientation="h", color_discrete_sequence=PALETTE)
            fig.update_yaxes(autorange="reversed", automargin=True)
            fig = finish(fig, c, value_title, x_title)
            if tickfmt:
                fig.update_xaxes(tickformat=tickfmt)
            fig.update_yaxes(title_text=x_title, automargin=True)
            return fig, note
        fig = px.bar(res, x=x, y="value", color=color, color_discrete_sequence=PALETTE)
        return finish(fig, c, x_title, value_title, tickfmt), note

    if t == "scatter":
        d = df[[k for k in dict.fromkeys([x, y, color, c.get("size")]) if k]].copy()
        note = missing_note(d, [x, y, c.get("size")])
        d = d.dropna(subset=[x, y] + ([c["size"]] if c.get("size") else []))
        if len(d) > 5000:
            d = d.sample(5000, random_state=0)
            note = (note + " Showing a random sample of 5,000 points.").strip()
        fig = px.scatter(d, x=x, y=y, color=color, size=c.get("size"), opacity=0.6, color_discrete_sequence=PALETTE)
        return finish(fig, c, c.get("x_label") or x, c.get("y_label") or y), note

    if t == "hist":
        d = df[[x]]
        note = missing_note(d, [x])
        fig = px.histogram(d.dropna(), x=x, nbins=c.get("bins", 30), color_discrete_sequence=[PALETTE[0]])
        return finish(fig, c, c.get("x_label") or x, c.get("y_label") or "Number of rows"), note

    if t == "box":
        d = group_frame(df, c, [x])
        note = missing_note(df, [y])
        d = d.dropna(subset=[y])
        keep = d[x].value_counts().head(top_n or 12).index
        order = sorted(keep, key=lambda v: (0, float(v)) if v.replace(".", "", 1).isdigit() else (1, v))
        fig = px.box(d[d[x].isin(keep)], x=x, y=y, category_orders={x: order}, color_discrete_sequence=[PALETTE[0]])
        return finish(fig, c, c.get("x_label") or x, c.get("y_label") or y), note

    if t == "heatmap":
        d = group_frame(df, c, [x, y])
        col = c.get("value")
        res = summarize(d, [x, y], col, agg, match)
        for axis in (x, y):
            keep = res.groupby(axis)["value"].sum().sort_values(ascending=False).head(15).index
            res = res[res[axis].isin(keep)]
        grid = res.pivot(index=y, columns=x, values="value")
        fig = px.imshow(grid, aspect="auto", color_continuous_scale="Blues", text_auto=".2s")
        fig.update_layout(coloraxis_colorbar_title=measure_label({**c, "y": col}))
        return finish(fig, c, c.get("x_label") or x, c.get("y_label") or y), missing_note(df, [col])

    if t == "table":
        d = group_frame(df, c, [x])
        note = missing_note(df, [y if agg in NUMERIC_AGGS or agg == "share" else None])
        res = summarize(d, [x], y, agg, match)
        res["rows"] = d.groupby(x, dropna=False).size().reindex(res[x]).to_numpy()
        res = res.sort_values("value", ascending=(sort == "asc")).head(top_n or 10)
        res["value"] = res["value"].round(2)
        return res.rename(columns={x: "key"}).to_dict("records"), note

    raise ValueError(f"unknown chart type '{t}'")


# ---------------------------------------------------------------- filters
def apply_filters(df, values):
    i = 0
    mask = pd.Series(True, index=df.index)
    for f in FILTERS:
        col = f["column"]
        if f["type"] == "date_range":
            start, end = values[i], values[i + 1]
            i += 2
            lo, hi = FILTER_BOUNDS[col]
            if start and end and (pd.Timestamp(start) > lo or pd.Timestamp(end) < hi):
                mask &= (df[col] >= pd.Timestamp(start)) & (df[col] < pd.Timestamp(end) + pd.Timedelta(days=1))
        elif f["type"] == "range":
            val = values[i]
            i += 1
            lo, hi = FILTER_BOUNDS[col]
            if val and (val[0] > lo or val[1] < hi):
                mask &= df[col].between(val[0], val[1])
        else:
            val = values[i]
            i += 1
            if val:
                labels = df[col].astype(object).where(df[col].notna(), "Unknown").astype(str)
                mask &= labels.isin(val)
    return df[mask]


FILTER_BOUNDS = {}
for _f in FILTERS:
    _s = DF[_f["column"]].dropna()
    if _f["type"] in ("date_range", "range") and len(_s):
        FILTER_BOUNDS[_f["column"]] = (_s.min(), _s.max())


# ---------------------------------------------------------------- layout
CARD = {"background": "white", "border": f"1px solid {LINE}", "borderRadius": "8px", "padding": "12px 16px"}


def filter_control(i, f):
    col, label = f["column"], f.get("label") or f["column"]
    if f["type"] == "date_range":
        lo, hi = FILTER_BOUNDS[col]
        ctl = dcc.DatePickerRange(id=f"flt-{i}", min_date_allowed=lo.date(), max_date_allowed=hi.date(),
                                  start_date=lo.date(), end_date=hi.date(), display_format="YYYY-MM-DD")
    elif f["type"] == "range":
        lo, hi = FILTER_BOUNDS[col]
        ctl = dcc.RangeSlider(id=f"flt-{i}", min=lo, max=hi, value=[lo, hi], marks=None,
                              tooltip={"placement": "bottom"})
    else:
        s = DF[col].astype(object).where(DF[col].notna(), "Unknown").astype(str)
        options = sorted(s.unique())[:300]
        ctl = dcc.Dropdown(id=f"flt-{i}", options=options, multi=True, placeholder="All")
    return html.Div([html.Label(label, style={"fontSize": "12px", "color": MUTED, "fontWeight": 600}), ctl],
                    style={"minWidth": "240px", "flex": "1"})


def kpi_card(card_id, label):
    return html.Div([html.Div(label, style={"fontSize": "12px", "color": MUTED}),
                     html.Div(id=card_id, style={"fontSize": "26px", "fontWeight": 700, "color": INK})],
                    style={**CARD, "flex": "1", "minWidth": "170px"})


def chart_card(i, c):
    body = (dash_table.DataTable(id=f"chart-{i}", columns=table_columns(c), page_size=c.get("top_n", 10),
                                 style_header={"fontWeight": 700}, style_cell={"textAlign": "left", "padding": "6px"})
            if c["type"] == "table" else dcc.Graph(id=f"chart-{i}", config={"displaylogo": False}))
    wide = c.get("wide") or c["type"] in ("line", "table")
    title = [html.Div(c["title"], style={"fontWeight": 700, "marginBottom": "6px"})] if c["type"] == "table" else []
    return html.Div(title + [body, html.Div(id=f"note-{i}", style={"fontSize": "12px", "color": MUTED})],
                    style={**CARD, "gridColumn": "1 / -1" if wide else "auto"})


def table_columns(c):
    return [{"name": c.get("x_label") or c["x"], "id": "key"},
            {"name": c.get("y_label") or measure_label(c), "id": "value"},
            {"name": "Rows", "id": "rows"}]


app = Dash(__name__, title=CFG["title"])  # serves its scripts locally, no CDN
app.layout = html.Div([
    html.H1(CFG["title"], style={"margin": "0", "fontSize": "26px"}),
    html.Div(CFG.get("subtitle", ""), style={"color": MUTED, "marginBottom": "14px"}),
    html.Div([filter_control(i, f) for i, f in enumerate(FILTERS)],
             style={**CARD, "display": "flex", "gap": "16px", "flexWrap": "wrap", "marginBottom": "14px"}) if FILTERS else None,
    html.Div([kpi_card("kpi-rows", "Rows in view")] + [kpi_card(f"kpi-{i}", k["label"]) for i, k in enumerate(KPIS)],
             style={"display": "flex", "gap": "12px", "flexWrap": "wrap", "marginBottom": "14px"}),
    html.Div([chart_card(i, c) for i, c in enumerate(CHARTS)],
             style={"display": "grid", "gridTemplateColumns": "repeat(auto-fit, minmax(460px, 1fr))", "gap": "14px"}),
    html.Div(f"Source: {SOURCE_NAME} ({len(DF):,} rows, {DF.shape[1]} columns), read-only. Missing values are left out "
             "of calculations and counted under each chart.",
             style={"color": MUTED, "fontSize": "12px", "marginTop": "14px"}),
], style={"fontFamily": "system-ui, Segoe UI, Arial, sans-serif", "background": PAGE, "padding": "20px",
          "color": INK, "minHeight": "100vh"})


# ---------------------------------------------------------------- callback
def filter_inputs():
    items = []
    for i, f in enumerate(FILTERS):
        if f["type"] == "date_range":
            items += [Input(f"flt-{i}", "start_date"), Input(f"flt-{i}", "end_date")]
        else:
            items.append(Input(f"flt-{i}", "value"))
    return items


OUTPUTS = ([Output("kpi-rows", "children")] + [Output(f"kpi-{i}", "children") for i in range(len(KPIS))]
           + [Output(f"chart-{i}", "data" if c["type"] == "table" else "figure") for i, c in enumerate(CHARTS)]
           + [Output(f"note-{i}", "children") for i in range(len(CHARTS))])


@app.callback(OUTPUTS, filter_inputs())
def render(*values):
    df = apply_filters(DF, values)
    out = [f"{len(df):,} of {len(DF):,}"]
    for i, k in enumerate(KPIS):
        try:
            v = summarize(df, [], k.get("column"), k.get("agg", "count"), k.get("match"))
            text = fmt_value(v, k.get("format", "compact"))
            out.append(f"{text} {k['unit']}" if k.get("unit") and text != "n/a" and k.get("format") != "percent" else text)
        except Exception as err:
            ERRORS.append(f"kpi {k['label']}: {err}")
            out.append("n/a")
    results = []
    for i, c in enumerate(CHARTS):
        try:
            if df.empty:
                raise LookupError("No rows match the current filters.")
            results.append(build_chart(df, c))
        except LookupError as err:
            results.append(([] if c["type"] == "table" else empty_figure(str(err)), ""))
        except Exception as err:
            ERRORS.append(f"chart '{c['title']}': {err}")
            results.append(([] if c["type"] == "table" else empty_figure(f"This chart could not be drawn: {err}"), ""))
    return out + [r[0] for r in results] + [r[1] for r in results]


def default_values():
    vals = []
    for f in FILTERS:
        if f["type"] == "date_range":
            lo, hi = FILTER_BOUNDS[f["column"]]
            vals += [str(lo.date()), str(hi.date())]
        elif f["type"] == "range":
            vals.append(list(FILTER_BOUNDS[f["column"]]))
        else:
            vals.append(None)
    return vals


def selftest():
    """Run the callback with no filters, then with each filter narrowed."""
    cases = [("no filters", default_values())]
    base = default_values()
    pos = 0
    for f in FILTERS:
        probe = list(base)
        if f["type"] == "date_range":
            lo, hi = FILTER_BOUNDS[f["column"]]
            mid = lo + (hi - lo) / 2
            probe[pos + 1] = str(mid.date())
            pos += 2
        elif f["type"] == "range":
            lo, hi = FILTER_BOUNDS[f["column"]]
            probe[pos] = [lo, lo + (hi - lo) / 2]
            pos += 1
        else:
            s = DF[f["column"]].astype(object).where(DF[f["column"]].notna(), "Unknown").astype(str)
            probe[pos] = [s.value_counts().index[0]]
            pos += 1
        cases.append((f"filter '{f['column']}'", probe))
    for name, vals in cases:
        ERRORS.clear()
        render(*vals)
        if ERRORS:
            print(f"SELFTEST FAILED ({name}):")
            for e in ERRORS:
                print("  - " + e)
            return 1
        print(f"ok: {name}")
    print(f"SELFTEST OK: {len(CHARTS)} charts, {len(KPIS) + 1} KPI cards, {len(FILTERS)} filters")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("DASH_PORT", 8050)))
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(selftest())
    print(f"Dashboard running at http://127.0.0.1:{args.port}  (Ctrl+C to stop)")
    app.run(host="127.0.0.1", port=args.port, debug=False)
