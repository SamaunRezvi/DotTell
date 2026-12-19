#!/usr/bin/env python3
"""Write a small SYNTHETIC loans.csv for trying the skill (not real data).

Usage: python examples/make_sample_loans.py [output.csv]
"""
import csv
import random
import sys
from datetime import date, timedelta

random.seed(628)
out = sys.argv[1] if len(sys.argv) > 1 else "examples/loans_sample.csv"
branches = ["Dhaka", "Chattogram", "Khulna", "Rajshahi", "Sylhet", "Barishal", "Rangpur", "Cumilla"]
risk = dict(zip(branches, [0.04, 0.07, 0.09, 0.06, 0.11, 0.13, 0.08, 0.05]))
products = {"Micro Loan": (20000, 120000), "SME Loan": (300000, 2500000), "Agri Loan": (50000, 400000),
            "Housing Loan": (800000, 6000000)}
names = [f"Borrower {i:03d}" for i in range(1, 121)]

with open(out, "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["loan_id", "borrower", "branch", "product_type", "disbursement_date", "amount_bdt",
                "interest_rate_pct", "status"])
    start = date(2024, 1, 1)
    for i in range(1, 1501):
        branch = random.choice(branches)
        product = random.choice(list(products))
        lo, hi = products[product]
        amount = round(random.uniform(lo, hi), -3)
        d = start + timedelta(days=random.randint(0, 730))
        status = "NPL" if random.random() < risk[branch] else random.choice(["Regular", "Regular", "Closed"])
        row = [f"L{i:05d}", random.choice(names), branch, product, d.isoformat(), int(amount),
               round(random.uniform(8, 16), 1), status]
        if random.random() < 0.02:
            row[2] = ""          # missing branch
        if random.random() < 0.015:
            row[5] = ""          # missing amount
        if random.random() < 0.01:
            row[4] = "not recorded"  # unparseable date
        w.writerow(row)
print("wrote", out)
