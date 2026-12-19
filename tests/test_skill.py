"""Tests for the dashboard-builder skill. Run from the repository root: python -m pytest -q"""
import hashlib
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "dashboard-builder")
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, SCRIPTS)

import pandas as pd  # noqa: E402
from profile_data import parse_dates  # noqa: E402

SPECS = {"loans": "tests/spec_loans.json", "weather": "tests/spec_weather.json", "titanic": "tests/spec_titanic.json"}
DATA = {"loans": "dashboard-builder/examples/loans_sample.csv", "weather": "datasets/seattle_weather.csv",
        "titanic": "datasets/titanic.csv"}


def run(*args, cwd=ROOT):
    return subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True, timeout=300)


def sha(path):
    with open(os.path.join(ROOT, path), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


# ---------------------------------------------------------------- SKILL.md
def test_skill_front_matter():
    text = open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8").read()
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert match, "SKILL.md must start with YAML front matter"
    fields = dict(line.split(":", 1) for line in match.group(1).splitlines() if ":" in line)
    assert fields["name"].strip() == "dashboard-builder"
    assert 50 < len(fields["description"].strip()) <= 1024


def test_required_files_exist():
    for rel in ("SKILL.md", "README.md", "requirements.txt", "scripts/profile_data.py", "scripts/generate_app.py",
                "scripts/check_app.py", "scripts/build_dashboard.py", "templates/app_template.py", "templates/config_example.json"):
        assert os.path.isfile(os.path.join(SKILL, rel)), rel


def test_portability_lint():
    """No absolute paths, harness tool names or network URLs in the shipped skill."""
    banned = [r"[A-Za-z]:\\\\", r"/home/", r"/Users/", r"\bBash tool\b", r"\bRead tool\b", r"\bWrite tool\b",
              r"mcp__", "cla" + "ude", "co" + "dex", "open" + "code"]
    for base, _, files in os.walk(SKILL):
        for name in files:
            if name.endswith((".md", ".py", ".json", ".txt")):
                body = open(os.path.join(base, name), encoding="utf-8").read()
                for pat in banned:
                    assert not re.search(pat, body, re.I), f"{name} matches {pat}"


def test_dashboard_makes_no_external_calls():
    body = open(os.path.join(SKILL, "templates", "app_template.py"), encoding="utf-8").read()
    urls = [u for u in re.findall(r"https?://[^\s\"')]+", body) if "127.0.0.1" not in u]
    assert urls == []
    assert "requests" not in body and "urllib" not in body


# ---------------------------------------------------------------- profiling
@pytest.mark.parametrize("name,rows", [("weather", 1461), ("titanic", 891), ("loans", 1500)])
def test_profile_reports_rows_and_types(name, rows):
    out = run(os.path.join(SCRIPTS, "profile_data.py"), DATA[name], "--json")
    assert out.returncode == 0, out.stderr
    prof = json.loads(out.stdout)
    assert prof["rows"] == rows
    assert prof["suggestions"]["measure_columns"]
    assert len(prof["sample_rows"]) == 5


def test_profile_missing_file_and_bad_type(tmp_path):
    assert run(os.path.join(SCRIPTS, "profile_data.py"), "nope.csv").returncode != 0
    bad = tmp_path / "x.bin"
    bad.write_bytes(b"\x00\x01")
    assert "unsupported" in run(os.path.join(SCRIPTS, "profile_data.py"), str(bad)).stderr


def test_profile_flags_missing_values():
    prof = json.loads(run(os.path.join(SCRIPTS, "profile_data.py"), DATA["titanic"], "--json").stdout)
    age = next(c for c in prof["columns"] if c["name"] == "Age")
    assert age["missing"] == 177


def test_parse_dates_handles_day_first():
    parsed = parse_dates(pd.Series(["27/11/2023", "01/02/2023", None, "15/06/2023"]))
    assert parsed.notna().sum() == 3
    assert parsed.iloc[0].month == 11


# ---------------------------------------------------------------- generator
@pytest.mark.parametrize("edit,message", [
    (lambda s: s["charts"][0].update(y="Revenu"), "not found"),
    (lambda s: s["charts"][0].update(type="radar"), "type must be one of"),
    (lambda s: s["charts"][0].pop("title"), "title is required"),
    (lambda s: s["filters"][0].update(column="nope"), "not found"),
])
def test_generator_rejects_bad_specs(tmp_path, edit, message):
    spec = json.load(open(os.path.join(ROOT, SPECS["weather"]), encoding="utf-8"))
    spec["charts"][0].update(y="precipitation", x="date", type="line")
    edit(spec)
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    out = run(os.path.join(SCRIPTS, "generate_app.py"), "--config", str(path), "--out", str(tmp_path / "o"))
    assert out.returncode == 1
    assert message in out.stdout


def test_generator_missing_data_file(tmp_path):
    path = tmp_path / "spec.json"
    path.write_text(json.dumps({"title": "t", "data_file": "missing.csv", "charts": [{}]}), encoding="utf-8")
    out = run(os.path.join(SCRIPTS, "generate_app.py"), "--config", str(path), "--out", str(tmp_path / "o"))
    assert out.returncode != 0 and "not found" in out.stderr


# ---------------------------------------------------------------- end to end
@pytest.mark.parametrize("name", ["loans", "weather", "titanic"])
def test_pipeline_end_to_end_and_input_untouched(tmp_path, name):
    before = sha(DATA[name])
    out_dir = str(tmp_path / "out")
    gen = run(os.path.join(SCRIPTS, "generate_app.py"), "--config", SPECS[name], "--out", out_dir)
    assert gen.returncode == 0, gen.stdout + gen.stderr
    assert "WARNING" not in gen.stdout
    chk = run(os.path.join(SCRIPTS, "check_app.py"), out_dir)
    assert chk.returncode == 0, chk.stdout + chk.stderr
    assert "All checks passed" in chk.stdout
    assert sha(DATA[name]) == before


def test_day_first_dates_and_text_numbers_end_to_end(tmp_path):
    rows = ["when,region,sales"] + [f"{d:02d}/{m:02d}/2023,{'N' if d % 2 else 'S'},\"{d * 1000:,}\"" for m in (1, 2, 3) for d in range(13, 28)]
    data = tmp_path / "d.csv"
    data.write_text("\n".join(rows), encoding="utf-8")
    spec = {"title": "T", "data_file": str(data).replace("\\", "/"),
            "filters": [{"column": "region"}],
            "kpis": [{"label": "Sales", "column": "sales", "agg": "sum"}],
            "charts": [{"type": "line", "title": "Sales by month", "x": "when", "y": "sales", "agg": "sum"},
                       {"type": "bar", "title": "By region", "x": "region", "y": "sales", "agg": "sum"},
                       {"type": "hist", "title": "Sales", "x": "sales"}]}
    path = tmp_path / "s.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    out_dir = str(tmp_path / "o")
    assert run(os.path.join(SCRIPTS, "generate_app.py"), "--config", str(path), "--out", out_dir).returncode == 0
    chk = run(os.path.join(SCRIPTS, "check_app.py"), out_dir)
    assert chk.returncode == 0, chk.stdout + chk.stderr


def test_check_app_fails_on_broken_app(tmp_path):
    out_dir = tmp_path / "bad"
    out_dir.mkdir()
    (out_dir / "dashboard_config.json").write_text("{}", encoding="utf-8")
    (out_dir / "app.py").write_text("def broken(:\n", encoding="utf-8")
    out = run(os.path.join(SCRIPTS, "check_app.py"), str(out_dir))
    assert out.returncode == 1 and "FAIL" in out.stdout


def test_invented_schema_gets_actionable_errors():
    """A spec shape a small model once made up must be rejected with a clear fix."""
    out = run(os.path.join(SCRIPTS, "generate_app.py"), "--config", "tests/fixtures/invented_schema_spec.json",
              "--out", os.path.join(ROOT, "unused_out"))
    assert out.returncode == 1
    assert "'filters' must be a list of objects" in out.stdout
    assert "unknown key 'columns'" in out.stdout
    assert not os.path.exists(os.path.join(ROOT, "unused_out"))


def test_build_dashboard_one_command(tmp_path):
    out_dir = str(tmp_path / "out")
    out = run(os.path.join(SCRIPTS, "build_dashboard.py"), "--config", SPECS["weather"], "--out", out_dir)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "BUILD OK" in out.stdout and "All checks passed" in out.stdout


def test_build_dashboard_reports_failure(tmp_path):
    out = run(os.path.join(SCRIPTS, "build_dashboard.py"), "--config", "tests/fixtures/invented_schema_spec.json",
              "--out", str(tmp_path / "o"))
    assert out.returncode == 1 and "BUILD FAILED at step 1" in out.stdout


def test_skill_md_commands_exist():
    """Every script SKILL.md tells the agent to run must exist."""
    text = open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8").read()
    for name in re.findall(r"<skill-folder>/scripts/(\w+\.py)", text):
        assert os.path.isfile(os.path.join(SCRIPTS, name)), name


def test_invalid_json_shows_context(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text('{\n  "title": "x"\n  "data_file": "y"\n}', encoding="utf-8")
    out = run(os.path.join(SCRIPTS, "generate_app.py"), "--config", str(path), "--out", str(tmp_path / "o"))
    assert out.returncode == 1
    assert "Near the error" in out.stderr and "write the whole spec file again" in out.stderr


@pytest.mark.parametrize("drop,message", [("charts", "at least 3 different types"), ("filters", "at least one filter")])
def test_generator_enforces_minimums(tmp_path, drop, message):
    spec = json.load(open(os.path.join(ROOT, SPECS["weather"]), encoding="utf-8"))
    spec[drop] = spec[drop][:2] if drop == "charts" else []
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    out = run(os.path.join(SCRIPTS, "generate_app.py"), "--config", str(path), "--out", str(tmp_path / "o"))
    assert out.returncode == 1 and message in out.stdout
