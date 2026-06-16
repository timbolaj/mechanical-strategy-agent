from __future__ import annotations

import unittest

import pandas as pd

from fetch_projectx_data import choose_contract, normalize_bars, validate_output


class ProjectXDataTests(unittest.TestCase):
    def test_choose_contract_prefers_active_symbol_match(self) -> None:
        contracts = [
            {"id": "CON.F.US.ENQ.U25", "name": "NQU5", "activeContract": True, "symbolId": "F.US.ENQ"},
            {"id": "CON.F.US.MNQ.U25", "name": "MNQU5", "activeContract": True, "symbolId": "F.US.MNQ"},
        ]

        chosen = choose_contract(contracts, "MNQ")

        self.assertEqual(chosen["id"], "CON.F.US.MNQ.U25")

    def test_normalize_bars_converts_timezone_sorts_and_dedupes(self) -> None:
        bars = [
            {"t": "2025-01-02T14:35:00+00:00", "o": 2, "h": 3, "l": 1, "c": 2.5, "v": 20},
            {"t": "2025-01-02T14:30:00+00:00", "o": 1, "h": 2, "l": 0.5, "c": 1.5, "v": 10},
            {"t": "2025-01-02T14:30:00+00:00", "o": 1, "h": 2, "l": 0.5, "c": 1.7, "v": 11},
        ]

        df = normalize_bars(bars)

        self.assertEqual(list(df.columns), ["timestamp", "open", "high", "low", "close", "volume"])
        self.assertEqual(len(df), 2)
        self.assertEqual(df.iloc[0]["timestamp"], "2025-01-02 09:30:00")
        self.assertEqual(float(df.iloc[0]["close"]), 1.7)

    def test_validate_output_accepts_backtester_format(self) -> None:
        df = pd.DataFrame(
            [
                {
                    "timestamp": "2025-01-02 09:30:00",
                    "open": 1,
                    "high": 2,
                    "low": 0.5,
                    "close": 1.5,
                    "volume": 10,
                },
                {
                    "timestamp": "2025-01-02 09:35:00",
                    "open": 1.5,
                    "high": 2.5,
                    "low": 1,
                    "close": 2,
                    "volume": 11,
                },
            ]
        )

        validate_output(df, "5m")


if __name__ == "__main__":
    unittest.main()
