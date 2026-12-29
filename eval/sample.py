"""RQ5 sample in request order. Uses the same reference labels as RQ1."""
import collections
import csv
from pathlib import Path
import random
import sys

DATA = Path(__file__).resolve().parent / "data"
with (DATA / "benchmark.csv").open() as f:
    SUPPORTED = [(r["formula"], r["expected_ax"], r["expected_geo"]) for r in csv.DictReader(f)]
N_SPECIES, SEED = 50, 7


def stratified_sample(rows, n, seed):
    """Largest-remainder allocation per AXnEm class, then a seeded draw within each class."""
    by_class = collections.defaultdict(list)
    for row in rows:
        by_class[row[1]].append(row)
    quota = {c: n * len(v) / len(rows) for c, v in by_class.items()}
    alloc = {c: max(1, int(q)) for c, q in quota.items()}
    for c in sorted(quota, key=lambda c: quota[c] - int(quota[c]), reverse=True):
        if sum(alloc.values()) >= n:
            break
        alloc[c] += 1
    rng = random.Random(seed)
    picked = []
    for c in sorted(by_class):
        picked += rng.sample(by_class[c], min(alloc[c], len(by_class[c])))
    return picked


if __name__ == "__main__":
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(["formula", "expected_ax", "expected_geo"])
    w.writerows(stratified_sample(SUPPORTED, N_SPECIES, SEED))
