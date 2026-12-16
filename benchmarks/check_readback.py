"""Validate historical timing arithmetic offline. No GPU work."""
import csv
from decimal import Decimal
from pathlib import Path


def summarize(rows):
    samples = {}
    for row in rows:
        key = int(row["round"]), row["mode"]
        if key in samples or int(row["bytes"]) != 4194304:
            raise ValueError("duplicate sample or wrong buffer size")
        wait, merge, total = (Decimal(row[k]) for k in
                              ("copy_wait_ms", "merge_ms", "total_ms"))
        if not all(x.is_finite() and x >= 0 for x in (wait, merge, total)):
            raise ValueError("invalid duration")
        if abs(wait + merge - total) > Decimal("0.001"):
            raise ValueError("inconsistent rounded timing")
        samples[key] = total
    modes = ("direct", "staged")
    if set(samples) != {(i, mode) for i in range(5) for mode in modes}:
        raise ValueError("expected five complete paired rounds")
    return {m: sum(samples[i, m] for i in range(5)) / 5 for m in modes}


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "results/historical/readback.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        for mode, value in summarize(csv.DictReader(stream)).items():
            print(f"{mode} mean {value:.4f} ms")
