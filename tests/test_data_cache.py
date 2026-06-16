from __future__ import annotations

import unittest
import tempfile
from pathlib import Path

import pandas as pd

from fetch_projectx_data import fetch_and_write
import src.data_cache as data_cache
from src.data_cache import build_cache_key, get_cache_path, save_cached_data, load_cached_data


class DataCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_cache_dir = data_cache.CACHE_DIR
        data_cache.CACHE_DIR = Path(self._tmp.name) / "cache"

    def tearDown(self) -> None:
        data_cache.CACHE_DIR = self._old_cache_dir
        self._tmp.cleanup()

    def test_build_cache_key_and_path(self) -> None:
        key = build_cache_key("MNQ", "5m", "2025-01-01", "2025-03-31")
        path = get_cache_path("MNQ", "5m", "2025-01-01", "2025-03-31")

        self.assertEqual(key, "projectx_MNQ_5m_2025-01-01_2025-03-31")
        self.assertTrue(str(path).endswith("cache/projectx_MNQ_5m_2025-01-01_2025-03-31.csv"))

    def test_save_and_load_cached_data_validates_sorts_and_dedupes(self) -> None:
        df = pd.DataFrame(
            [
                {
                    "timestamp": "2025-01-02 09:35:00",
                    "open": 2,
                    "high": 3,
                    "low": 1,
                    "close": 2.5,
                    "volume": 20,
                },
                {
                    "timestamp": "2025-01-02 09:30:00",
                    "open": 1,
                    "high": 2,
                    "low": 0.5,
                    "close": 1.5,
                    "volume": 10,
                },
                {
                    "timestamp": "2025-01-02 09:30:00",
                    "open": 1,
                    "high": 2,
                    "low": 0.5,
                    "close": 1.7,
                    "volume": 11,
                },
            ]
        )

        save_cached_data(df, "TESTCACHE", "5m", "2025-01-01", "2025-01-02")
        loaded = load_cached_data("TESTCACHE", "5m", "2025-01-01", "2025-01-02")

        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded.iloc[0]["timestamp"], "2025-01-02 09:30:00")
        self.assertEqual(float(loaded.iloc[0]["close"]), 1.7)

    def test_fetch_uses_cache_without_out_path(self) -> None:
        path = get_cache_path("CACHEONLY", "5m", "2025-01-01", "2025-01-02")
        df = pd.DataFrame(
            [
                {
                    "timestamp": "2025-01-02 09:30:00",
                    "open": 1,
                    "high": 2,
                    "low": 0.5,
                    "close": 1.5,
                    "volume": 10,
                }
            ]
        )
        save_cached_data(df, "CACHEONLY", "5m", "2025-01-01", "2025-01-02")

        result = fetch_and_write(
            search="CACHEONLY",
            contract_id=None,
            timeframe="5m",
            start="2025-01-01",
            end="2025-01-02",
            live=False,
            out_path=None,
            use_cache=True,
        )

        self.assertEqual(result, path)


if __name__ == "__main__":
    unittest.main()
