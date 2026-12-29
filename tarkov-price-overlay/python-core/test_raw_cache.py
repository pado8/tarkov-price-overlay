"""Offline tests for raw JSON expiry. Run python test_raw_cache.py."""
import unittest
from unittest.mock import patch

import tarkov_api as api
import tarkov_json_fallback as fallback


class RawCacheTests(unittest.TestCase):
    def setUp(self):
        cache = patch.object(fallback, "_raw_cache", {})
        self.addCleanup(cache.stop)
        cache.start()

    def test_expiry_preserves_live_readers_and_fresh_hits(self):
        with patch.object(fallback.time, "time", return_value=0) as now, \
                patch.object(fallback, "_get", side_effect=[{"v": 1}, {}, {"v": 2}]) as fetch:
            reader = fallback._get_cached("regular/items")
            now.return_value = 1
            fresh = fallback._get_cached("pve/items")
            now.return_value = fallback._RAW_TTL_SEC
            fallback.evict_expired_raw_docs()
            self.assertNotIn("regular/items", fallback._raw_cache)
            self.assertEqual(reader, {"v": 1})
            self.assertIs(fallback._get_cached("pve/items"), fresh)
            self.assertEqual(fallback._get_cached("regular/items"), {"v": 2})
            self.assertEqual(fetch.call_count, 3)

    def test_idle_tick_releases_expired_docs_without_network(self):
        fallback._raw_cache.update({"regular/items": (0, {}), "regular/tasks": (0, {})})
        with patch.object(api, "load_snapshots"), patch.object(api, "_active_combos", return_value=[]), \
                patch.object(api.time, "sleep", side_effect=StopIteration), patch.object(fallback, "_get") as fetch:
            with self.assertRaises(StopIteration):
                api._refresher_loop()
            fetch.assert_not_called()
            self.assertEqual(fallback._raw_cache, {})


if __name__ == "__main__":
    unittest.main()
