#!/usr/bin/env python3
"""Check that a generated dashboard starts and renders without errors.

Usage:
    python scripts/check_app.py dashboard_output [--timeout 40]

Steps: (1) syntax check, (2) run the app's self-test, which executes every
chart and KPI with and without filters, (3) start the real server on a free
local port, fetch the page, layout and callback list, then stop the server.
Exit code 0 means all steps passed. Anything else prints the reason.
"""
import argparse
import json
import os
import py_compile
import socket
import subprocess
import sys
import time
import urllib.request


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # local address only
        return resp.status, resp.read()


def step(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""))
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="folder holding app.py and dashboard_config.json")
    ap.add_argument("--timeout", type=int, default=40, help="seconds to wait for the server")
    args = ap.parse_args()

    app = os.path.join(args.folder, "app.py")
    if not os.path.isfile(app) or not os.path.isfile(os.path.join(args.folder, "dashboard_config.json")):
        sys.exit(f"ERROR: {args.folder} must contain app.py and dashboard_config.json. Run generate_app.py first.")

    try:
        py_compile.compile(app, doraise=True)
    except py_compile.PyCompileError as err:
        step("syntax", False, str(err))
        sys.exit(1)
    step("syntax", True)

    test = subprocess.run([sys.executable, "app.py", "--selftest"], cwd=args.folder, capture_output=True,
                          text=True, timeout=300)
    tail = (test.stdout + test.stderr).strip().splitlines()
    if not step("self-test (all charts, KPIs and filters)", test.returncode == 0, tail[-1] if tail else ""):
        print("\n".join(tail[-15:]))
        sys.exit(1)

    port = free_port()
    proc = subprocess.Popen([sys.executable, "app.py", "--port", str(port)], cwd=args.folder,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    ok, detail = False, "server did not answer in time"
    try:
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            if proc.poll() is not None:
                detail = "server exited early: " + (proc.stdout.read() or "")[-800:]
                break
            try:
                status, _ = get(base + "/")
                _, layout = get(base + "/_dash-layout")
                _, deps = get(base + "/_dash-dependencies")
                json.loads(layout)
                n = len(json.loads(deps))
                ok, detail = status == 200 and n >= 1, f"http 200 on port {port}, {n} callback(s) registered"
                break
            except Exception:
                time.sleep(0.5)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    if not step("server start and page load", ok, detail):
        sys.exit(1)
    print("\nAll checks passed. Start it for the user with: "
          f"python {os.path.join(args.folder, 'app.py')}")


if __name__ == "__main__":
    main()
