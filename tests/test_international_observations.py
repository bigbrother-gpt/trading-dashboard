import json
import unittest

from engine.international_observations import ECB_KEY, ecb, eurostat, japan


class InternationalObservationsTest(unittest.TestCase):
    def test_eurostat_matches_dimensions_and_keeps_flags(self):
        codes = {"freq": "M", "unit": "RCH_A", "coicop18": "TOTAL", "geo": "EA21"}
        dims = {k: {"category": {"index": {v: 0}}} for k, v in codes.items()}
        dims["time"] = {"category": {"index": {"2026-10": 0, "2026-11": 1}}}
        payload = {"id": list(dims), "size": [1, 1, 1, 1, 2], "source": "ESTAT",
                   "dimension": dims, "value": {"1": 2.5}, "status": {"1": "e"}}
        row, = eurostat(json.dumps(payload))
        self.assertEqual((row["period"], row["actual"], row["provider_status"]), ("2026-11", 2.5, "e"))
        self.assertIsNone(row["release_timestamp"])
        dims["geo"]["category"]["index"] = {"EA20": 0}
        with self.assertRaises(ValueError):
            eurostat(json.dumps(payload))

    def test_ecb_effective_date_not_a_release(self):
        payload = f"KEY,UNIT,UNIT_MULT,TIME_PERIOD,OBS_VALUE,OBS_STATUS\n{ECB_KEY},PCPA,0,2026-01-08,2.0,A\n"
        row, = ecb(payload.encode())
        self.assertEqual(row["effective_date"], "2026-01-08")
        self.assertIsNone(row["release_timestamp"])
        with self.assertRaises(ValueError):
            ecb(payload.replace("PCPA", "EUR").encode())

    def test_japan_index_cannot_be_mistaken_for_inflation_rate(self):
        payload = "類・品目,総合\nGroup/Item,All items\nGroup/Item code,0001\n202601,101.15\n"
        row, = japan(payload.encode("cp932"))
        self.assertEqual((row["period"], row["unit"], row["actual"]), ("2026-01", "index_2025_100", 101.15))
        self.assertIsNone(row["release_timestamp"])
        with self.assertRaises(ValueError):
            japan(payload.replace("0001", "0002").encode("cp932"))
