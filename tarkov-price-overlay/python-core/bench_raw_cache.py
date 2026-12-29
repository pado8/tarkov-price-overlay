"""Offline benchmark. Run python bench_raw_cache.py before and after the patch.

Measure live Python allocations for a synthetic raw document in isolation.
This excludes the processed catalog, native allocations and WebView processes.
"""
import json
import tracemalloc
from unittest.mock import patch

import tarkov_api as api
import tarkov_json_fallback as fallback


class TickComplete(Exception):
    pass


def main():
    item = {
        "name": "item Name", "shortName": "item ShortName",
        "avg24hPrice": 15000, "lastLowPrice": 14500,
        "sellToTrader": [{"trader": "trader", "priceRUB": 10000}],
        "buyFromTrader": [{"trader": "trader", "priceRUB": 18000, "minTraderLevel": 2}],
        "types": ["weapon"], "properties": {"caliber": "Caliber556x45NATO"},
    }
    payload = json.dumps({"data": {"items": {f"{i:024x}": item for i in range(50000)}}})
    print(f"Synthetic JSON: {len(payload) / 2**20:.2f} MiB")
    with patch.object(fallback, "_get", side_effect=lambda path: json.loads(payload)), \
            patch.object(api, "load_snapshots"), patch.object(api, "_active_combos", return_value=[]), \
            patch.object(api.time, "sleep", side_effect=TickComplete), \
            patch.object(fallback.time, "time", return_value=0) as now:
        tracemalloc.start()
        fallback._get_cached("regular/items")
        loaded = tracemalloc.get_traced_memory()[0]
        now.return_value = fallback._RAW_TTL_SEC + 1
        try:
            api._refresher_loop()
        except TickComplete:
            pass
        retained = tracemalloc.get_traced_memory()[0]
        tracemalloc.stop()
        print(f"Loaded: {loaded / 2**20:.2f} MiB, after idle tick: {retained / 2**20:.2f} MiB")


if __name__ == "__main__":
    main()
