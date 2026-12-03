import unittest

from engine.rolling_archive import archive


class RollingArchiveTest(unittest.TestCase):
    def test_merge_and_expire_with_no_future_or_undated_items(self):
        anchor = "2026-12-03T10:00:00Z"
        cur = {"generated_at": anchor, "schema_version": 1, "source_health": {"ok": 2},
               "items": [{"id": "same", "published": anchor, "title": "updated"},
                         {"id": "missing", "published": None},
                         {"id": "future", "published": "2026-12-05T00:00:00Z"}]}
        prior = {"generated_at": "2026-12-02T10:00:00Z", "items": [
            {"id": "same", "published": "2026-12-01T10:00:00Z"},
            {"id": "safe", "published": "2026-11-03T10:00:00Z"},
            {"id": "expired", "published": "2026-11-03T09:59:59Z"}]}
        rows = archive(cur, prior)["items"]
        self.assertEqual([r["id"] for r in rows], ["same", "safe"])
        self.assertEqual(rows[0]["title"], "updated")

    def test_failed_or_out_of_order_snapshots_rejected(self):
        with self.assertRaises(ValueError):
            archive({"schema_version": 1, "source_health": {"ok": 0}})
        with self.assertRaises(ValueError):
            archive({"schema_version": 1, "source_health": {"ok": 1}, "generated_at": "2026-10-01T00:00:00Z"},
                    {"generated_at": "2026-11-01T00:00:00Z"})
