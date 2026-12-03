import unittest
from datetime import date

from engine.live_economic_data import build, time
from engine.uk_observations import EMPLOYMENT, parse_bank_rate, parse_ons
from engine.verified_releases import extract_bls_cpi

URL = "https://www.bls.gov/news.release/archives/cpi_02122025.htm"
ARCHIVE = b"""<p>Transmission of material in this release is embargoed until
8:30 a.m. (ET) Wednesday, February 12, 2025 USDL-25-0174</p>
<p>CONSUMER PRICE INDEX - JANUARY 2025</p>
<p>The Consumer Price Index for All Urban Consumers (CPI-U) increased
0.5 percent on a seasonally adjusted basis in January, after rising 0.4 percent in December.</p>"""


class OfficialEconomicEvidenceTest(unittest.TestCase):
    def test_extracts_original_archive_value_and_prior(self):
        release = extract_bls_cpi(URL, ARCHIVE)
        self.assertEqual((release["actual"], release["previous"], release["period"]), (0.5, 0.4, "2025-01"))
        self.assertEqual(release["release_timestamp"], "2025-02-12T08:30:00-05:00")
        self.assertEqual(release["vintage"], "original_archive")
        self.assertEqual(len(release["source_sha256"]), 64)

    def test_refuses_archive_date_mismatch_and_unrecognized_content(self):
        with self.assertRaisesRegex(ValueError, "disagree"):
            extract_bls_cpi(URL.replace("0212", "0213"), ARCHIVE)
        with self.assertRaisesRegex(ValueError, "identity"):
            extract_bls_cpi(URL, b"<html>not a release</html>")

    def test_missing_market_evidence_does_not_make_a_forecast(self):
        event = build([extract_bls_cpi(URL, ARCHIVE)], {}, {})[0]
        self.assertEqual(event["status"], "missing_pre_release_forecast")
        self.assertEqual(event["theory"]["brief"]["previous"], "0.4")
        self.assertEqual(event["theory"]["sessions"]["New York"]["local_time"], "2025-02-12T08:30:00-05:00")
        self.assertIsNone(event["impact"])

    def test_divergence_only_with_bracketing_evidence(self):
        forecast_time = time("2025-02-12T12:00:00Z")
        source = "https://example.com/fixture"
        forecasts = {("US", "CPI-U-MOM-SA", "PERCENT", "2025-01"): {
            forecast_time: {"value": 0.3, "as_of": forecast_time.isoformat(), "source": source,
                            "kind": "market_consensus"}}}
        prices = {"EURUSD": {time("2025-02-12T13:29:00Z"): (1.01, (source, "synthetic-fx")),
                             time("2025-02-12T13:31:00Z"): (1.02, (source, "synthetic-fx"))}}
        event = build([extract_bls_cpi(URL, ARCHIVE)], forecasts, prices)[0]
        self.assertEqual(event["expectations"]["EURUSD"], "down")
        self.assertEqual(event["status"], "analyzed")
        self.assertEqual([r["status"] for r in event["divergence_review"]], ["unexplained"])
        self.assertEqual(event["divergence_review"][0]["price_evidence"]["source"], source)

    def test_ons_quarter_and_units_checked(self):
        payload = {"description": {"cdid": "MGSX", "unit": "%"},
                   "quarters": [{"date": "2026 Q1", "value": "4.5"}]}
        result = parse_ons(payload, EMPLOYMENT)[0]
        self.assertEqual((result["period"], result["unit"], result["actual"]), ("2026-Q1", "percent", 4.5))
        self.assertIsNone(result["release_timestamp"])
        payload["description"]["unit"] = "count"
        with self.assertRaisesRegex(ValueError, "unit"):
            parse_ons(payload, EMPLOYMENT)

    def test_bank_rate_effective_date_is_not_announcement(self):
        page = b'''<table id="stats-table"><tr><th>Date Changed</th><th>Rate</th></tr>
          <tr><td>18 Dec 25</td><td>3.75</td></tr></table>'''
        result = parse_bank_rate(page, date(2026, 12, 3))[0]
        self.assertEqual(result["effective_date"], "2025-12-18")
        self.assertIsNone(result["release_timestamp"])

    def test_overlap_enrichment_stays_unexplained(self):
        release = extract_bls_cpi(URL, ARCHIVE)
        nearby = dict(release, event_id="fixture-nearby", release_timestamp="2025-02-12T13:50:00Z")
        source = "https://example.com/fixture"
        stamp = time("2025-02-12T12:00:00Z")
        forecast = {("US", "CPI-U-MOM-SA", "PERCENT", "2025-01"): {
            stamp: {"value": 0.3, "as_of": stamp.isoformat(), "source": source, "kind": "market_consensus"}}}
        prices = {"EURUSD": {time("2025-02-12T13:29:00Z"): (1.01, (source, "synthetic-fx")),
                             time("2025-02-12T13:31:00Z"): (1.02, (source, "synthetic-fx"))}}
        event = build([release, nearby], forecast, prices)[0]
        review, = event["divergence_review"]
        candidate, = review["nearby_official_releases"]
        self.assertEqual(candidate["offset_seconds"], 1200)
        self.assertEqual(candidate["status"], "temporal_overlap_not_causation")
        self.assertEqual(review["status"], "unexplained")
