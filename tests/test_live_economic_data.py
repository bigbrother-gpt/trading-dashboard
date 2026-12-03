import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engine import live_economic_data as data

FIXTURES = Path(__file__).parent / "fixtures" / "live_economic"


class LiveIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.releases = json.loads((FIXTURES / "releases.json").read_text())
        self.forecasts = data.forecast_rows(FIXTURES / "forecasts.csv")
        self.prices = data.price_rows(FIXTURES / "prices.csv")

    def test_exact_forecast_match_uses_only_pre_release_values(self):
        row = data.build(self.releases, self.forecasts, self.prices)[0]
        self.assertEqual(row["forecast"], 2.8)
        self.assertEqual(row["impact"]["surprise"], 0.2)
        self.assertEqual(row["impact"]["instruments"]["GBPUSD"]["status"], "aligned")
        self.assertEqual(row["impact"]["instruments"]["EURGBP"]["status"], "missing_market_prices")

    def test_mismatched_unit_does_not_match(self):
        self.releases[0]["unit"] = "index"
        row = data.build(self.releases, self.forecasts, self.prices)[0]
        self.assertEqual(row["status"], "missing_pre_release_forecast")
        self.assertIsNone(row["impact"])

    def test_prices_outside_window_are_not_used(self):
        row = data.build(self.releases, self.forecasts, self.prices, 4)[0]
        self.assertEqual(row["status"], "missing_market_prices")
        self.assertEqual(row["prices"], {})

    def test_observations_do_not_claim_release_timing(self):
        bls = {"observations": [{"source": "https://api.bls.gov/", "indicator": "Index",
                                 "series_id": "CUUR0000SA0", "year": "2025",
                                 "period": "M01", "actual": "318.5"},
                                {"series_id": "CUUR0000SA0", "year": "2025",
                                 "period": "M02", "actual": "-"}]}
        rows = data.observations(bls, ons_csv=FIXTURES / "ons.csv",
                                 ons_source="https://www.ons.gov.uk/")
        self.assertEqual([(r["country"], r["period"], r["unit"]) for r in rows],
                         [("GB", "2025-01", "percent"), ("US", "2025-01", "index")])
        self.assertTrue(all(r["release_timestamp"] is None for r in rows))

    def test_refuses_unverified_release_or_lookalike_domain(self):
        self.releases[0]["verification"] = "observation"
        with self.assertRaisesRegex(ValueError, "Verified release"):
            data.build(self.releases, self.forecasts, self.prices)
        self.releases[0].update(verification="official_release_verified",
                                source="https://www.ons.gov.uk.example.com/")
        with self.assertRaisesRegex(ValueError, "official domain"):
            data.build(self.releases, self.forecasts, self.prices)

    def test_cli_writes_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "snapshot.json"
            subprocess.run([sys.executable, "-m", "engine.live_economic_data",
                            "--releases", str(FIXTURES / "releases.json"),
                            "--forecasts", str(FIXTURES / "forecasts.csv"),
                            "--prices", str(FIXTURES / "prices.csv"),
                            "--output", str(output)], check=True)
            row = json.loads(output.read_text())["events"][0]
            self.assertTrue(row["synthetic_fixture"])
            self.assertEqual(row["price_evidence"]["GBPUSD"]["instrument_id"], "SYNTHETIC_GBPUSD")
