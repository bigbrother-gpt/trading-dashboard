import unittest

from engine.market_coinmetrics import INSTRUMENT_ID, rows, time


class CoinMetricsTest(unittest.TestCase):
    def test_strict_identity_timestamp_and_provenance(self):
        start, end = map(time, ("2026-12-03T13:15:00Z", "2026-12-03T13:30:00Z"))
        raw = {"asset": "btc", "time": "2026-12-03T13:16:00.000000000Z", "ReferenceRateUSD": "52307"}
        row, = rows({"data": [raw]}, start, end)
        self.assertEqual((row["instrument"], row["instrument_id"], row["kind"]),
                         ("BTCUSD", INSTRUMENT_ID, "composite_reference_rate"))
        for bad in [dict(raw, asset="eth"), dict(raw, time="2026-12-03T13:16:30Z"),
                    dict(raw, time="2026-12-03T13:11:00Z"), dict(raw, ReferenceRateUSD="nan")]:
            with self.assertRaises(ValueError):
                rows({"data": [bad]}, start, end)
        with self.assertRaises(ValueError):
            rows({"data": [raw], "next_page_token": "more"}, start, end)
