import csv
import unittest
from decimal import Decimal
from pathlib import Path


class HistoricalEvidenceTests(unittest.TestCase):
    def test_reported_timeline_partitions_frame(self):
        path = Path(__file__).resolve().parents[1] / "benchmarks" / "historical_reported.csv"
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertTrue(all(row["evidence_status"] == "historical_reported" for row in rows))
        values = {row["metric"]: Decimal(row["value"]) for row in rows
                  if row["sample"] == "l40s_single_frame"}
        self.assertEqual(values["total_frame_time"], values["gpu_busy"] +
                         values["title_handoff_during_gpu_idle"] +
                         values["submission_during_gpu_idle"])


if __name__ == "__main__":
    unittest.main()
