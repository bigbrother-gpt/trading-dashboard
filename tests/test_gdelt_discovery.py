import unittest
from datetime import datetime, timezone

from engine.gdelt_discovery import build


class GdeltDiscoveryTest(unittest.TestCase):
    def test_only_safe_fresh_unique_links_never_corroboration(self):
        now = datetime(2026, 12, 3, 10, tzinfo=timezone.utc)
        record = {"url": "https://example.com/story#extra", "seendate": "20261203T093000Z",
                  "title": "not retained", "language": "French", "sourcecountry": "Belgium"}
        result, = build({"articles": [record, dict(record, url="https://example.com/story"),
                                     dict(record, url="javascript:alert(1)"),
                                     dict(record, seendate="20261120T093000Z")]}, now)["articles"]
        self.assertEqual((result["url"], result["verification"]), ("https://example.com/story", "unverified"))
        self.assertNotIn("title", result)
        self.assertNotIn("published", result)
