"""Unit and AppTest integration tests for custom Yahoo Finance symbol support (Issue #1)."""
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

import config
import data
import events
import plots


class TestCustomPriceCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_dir = data.CUSTOM_CACHE_DIR
        data.CUSTOM_CACHE_DIR = Path(self.tmp.name) / "custom"

    def tearDown(self):
        data.CUSTOM_CACHE_DIR = self.orig_dir
        self.tmp.cleanup()

    def test_sanitize_and_empty(self):
        self.assertEqual(data._custom_cache_path("^GSPC").name, "_GSPC.parquet")
        self.assertEqual(data._custom_cache_path("GC=F").name, "GC_F.parquet")
        with self.assertRaises(ValueError):
            data.load_custom_price("   ")

    def test_cache_hit_refresh_and_stale(self):
        idx = pd.date_range("2020-01-01", periods=5, freq="B")
        sample = pd.Series([100.0, 101.0, 102.0, 103.0, 104.0], index=idx)

        with patch("data._fetch_yahoo", return_value=sample) as mock_fetch:
            s1 = data.load_custom_price(" nvda ")
            self.assertEqual(s1.name, "NVDA")
            self.assertEqual(mock_fetch.call_count, 1)
            self.assertTrue((data.CUSTOM_CACHE_DIR / "NVDA.parquet").exists())

            # Second call on same day uses disk cache
            s2 = data.load_custom_price("NVDA")
            self.assertEqual(mock_fetch.call_count, 1)
            pd.testing.assert_series_equal(s1, s2, check_freq=False)

            # refresh=True re-fetches full history
            s3 = data.load_custom_price("NVDA", refresh=True)
            self.assertEqual(mock_fetch.call_count, 2)
            pd.testing.assert_series_equal(s1, s3, check_freq=False)

            # Stale cache (yesterday's mtime) triggers full re-fetch
            p = data.CUSTOM_CACHE_DIR / "NVDA.parquet"
            yesterday = (datetime.now() - timedelta(days=1)).timestamp()
            os.utime(p, (yesterday, yesterday))
            data.load_custom_price("NVDA")
            self.assertEqual(mock_fetch.call_count, 3)

            data.clear_custom_cache()
            self.assertFalse(p.exists())


class TestPartialHistoryPlots(unittest.TestCase):
    def test_pre_ipo_crash_windows_render_cleanly(self):
        idx = pd.date_range("2018-01-02", "2023-12-29", freq="B")
        custom = pd.DataFrame({"NEWIPO": range(100, 100 + len(idx))}, index=idx)
        crashes = pd.DataFrame([
            {"name": "Dot-com bust", "peak": pd.Timestamp("2000-03-24"),
             "trough": pd.Timestamp("2002-10-09"), "depth": -0.45, "recovered": True},
            {"name": "COVID crash", "peak": pd.Timestamp("2020-02-19"),
             "trough": pd.Timestamp("2020-03-23"), "depth": -0.34, "recovered": True},
        ])

        fig_panels = plots.event_panels(custom, crashes, ["NEWIPO"])
        self.assertEqual(len(fig_panels.data), 1)
        self.assertTrue(fig_panels.data[0].showlegend)
        ann_texts = [a.text for a in fig_panels.layout.annotations]
        self.assertIn("No data for this period", ann_texts)

        fig_single_empty = plots.single_event(custom, crashes.iloc[0].to_dict(), ["NEWIPO"])
        self.assertEqual(len(fig_single_empty.data), 0)
        self.assertIn("No data for this period", [a.text for a in fig_single_empty.layout.annotations])

        fig_single_ok = plots.single_event(custom, crashes.iloc[1].to_dict(), ["NEWIPO"])
        self.assertEqual(len(fig_single_ok.data), 1)


class TestAppCustomSymbol(unittest.TestCase):
    def test_custom_symbol_flow_and_revert(self):
        idx = pd.date_range("2018-01-02", "2024-12-31", freq="B")
        mock_series = pd.Series(range(100, 100 + len(idx)), index=idx, name="NEWIPO", dtype=float)

        def fake_load(symbol, refresh=False):
            sym = symbol.strip().upper()
            if sym == "BADTICKER":
                raise ValueError("Yahoo returned no data for BADTICKER")
            return mock_series.rename(sym)

        with patch("data.load_custom_price", side_effect=fake_load):
            at = AppTest.from_file("app.py").run(timeout=20)
            self.assertFalse(at.exception)

            # Default Timeline slider spans full dataset
            default_range = at.slider[0].value
            self.assertEqual(default_range[0], date(1995, 1, 2))

            # Enable custom mode with valid partial-history ticker
            at.sidebar.toggle[0].set_value(True).run(timeout=20)
            self.assertFalse(at.exception)
            at.sidebar.text_input[0].set_value(" newipo ").run(timeout=20)
            self.assertFalse(at.exception)

            # Timeline slider clamps to custom ticker range
            clamped_range = at.slider[0].value
            self.assertEqual(clamped_range, (date(2018, 1, 2), date(2024, 12, 31)))

            # Clearing sidebar Series while custom mode is on does not crash or block
            at.sidebar.multiselect[1].set_value([]).run(timeout=20)
            self.assertFalse(at.exception)
            self.assertTrue(any("summary table" in info.value.lower() for info in at.info))

            # Invalid ticker shows error without crashing
            at.sidebar.text_input[0].set_value("BADTICKER").run(timeout=20)
            self.assertFalse(at.exception)
            self.assertTrue(any("BADTICKER" in err.value for err in at.sidebar.error))

            # Turning off custom mode reverts cleanly
            at.sidebar.multiselect[1].set_value(config.DEFAULT_SHOW)
            at.sidebar.toggle[0].set_value(False).run(timeout=20)
            self.assertFalse(at.exception)
            self.assertEqual(at.slider[0].value[0], date(1995, 1, 2))


if __name__ == "__main__":
    unittest.main()
