import csv
import unittest
from decimal import Decimal
from pathlib import Path

from benchmarks.check_readback import summarize


class ReadbackTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "results/historical/readback.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            self.rows = list(csv.DictReader(stream))

    def test_means(self):
        self.assertEqual(summarize(self.rows), {
            "direct": Decimal("215.2218"), "staged": Decimal("0.3828")})

    def test_reject_missing_duplicate_and_bad_duration(self):
        for rows in (self.rows[:-1], self.rows + self.rows[:1],
                     [dict(self.rows[0], total_ms="0")] + self.rows[1:]):
            with self.assertRaises(ValueError):
                summarize(rows)
