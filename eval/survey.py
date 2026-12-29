"""Table 4 and Section 5.2 statistics from de-identified integer responses."""
import csv
from pathlib import Path
from statistics import mean, stdev, variance
from scipy.stats import spearmanr

with (Path(__file__).parent / "data/survey.csv").open() as f:
    answers = [{k: int(v) for k, v in row.items()} for row in csv.DictReader(f)]

groups = {"D1": "U1 U2 U3", "D2": "C1 C2 C3 C4 C5 C6", "D3": "R1", "D4": "I1 I2"}
items = " ".join(groups.values()).split()


def column(name):
    return [row[name] for row in answers]


def report(name, keys):
    # SD uses participant means. Agreement pools the original item ratings.
    totals = [sum(row[k] for k in keys) for row in answers]
    n = len(keys)
    averages = [s / n for s in totals]
    agree = sum(row[k] >= 4 for row in answers for k in keys) / (len(answers) * n)
    alpha = ""
    if n > 1:
        a = n / (n - 1) * (1 - sum(variance(column(k)) for k in keys) / variance(totals))
        alpha = f"{a:.2f}"
    print(f"{name},{mean(averages):.2f},{stdev(averages):.2f},{agree*100:.1f},{alpha}")
    return totals


print("item,mean,sample_sd,agreement_percent,alpha")
for name, group in groups.items():
    report(name, group.split())
    if len(group.split()) > 1:
        for key in group.split():
            report(key, [key])
total = report("all", items)
report("overall", ["overall"])
for key in ("prior", "ai_use"):
    rho, p = spearmanr(column(key), total)
    print(f"{key} Spearman rho={rho:.3f}, two-sided p={p:.3f}")
for key in ("axe", "visualization", "angles", "lewis", "geometry", "language", "ai_explanations"):
    print(f"{key} {sum(column(key))}/{len(answers)}")
