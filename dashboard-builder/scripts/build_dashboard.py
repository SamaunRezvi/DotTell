#!/usr/bin/env python3
"""Generate the dashboard from a spec and check it, in one command.

Usage:
    python scripts/build_dashboard.py --config dashboard_spec.json [--out dashboard_output]

Runs generate_app.py, then check_app.py. Exit code 0 only when both pass.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(script, *args):
    proc = subprocess.run([sys.executable, os.path.join(HERE, script), *args], text=True, capture_output=True)
    print((proc.stdout + proc.stderr).rstrip())
    return proc.returncode


def main():
    ap = argparse.ArgumentParser(description="Generate and check a dashboard.")
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default="dashboard_output")
    args = ap.parse_args()

    print("== Step 1: generate ==")
    if run("generate_app.py", "--config", args.config, "--out", args.out):
        print("\nBUILD FAILED at step 1. Fix the spec as listed above and run this command again.")
        sys.exit(1)
    print("\n== Step 2: check ==")
    if run("check_app.py", args.out):
        print("\nBUILD FAILED at step 2. Fix the problem shown above and run this command again.")
        sys.exit(1)
    print(f"\nBUILD OK. Start it with: python {os.path.join(args.out, 'app.py')} --port 8050")


if __name__ == "__main__":
    main()
