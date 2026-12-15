"""Everything you'd want to tweak lives here: series, splice sources, crash rules."""
from dataclasses import dataclass

START = "1995-01-01"          # earliest date to download
CACHE_DIR = "cache"           # relative to this file

# --- Crash definition -------------------------------------------------------
STOCK_SERIES = "S&P 500"      # the series used to detect crashes
DETECT_THRESHOLD = 0.20       # peak-to-trough decline that counts as a crash
DETECT_FROM = "1999-01-01"    # ignore peaks before this date
CUSTOM_PEAKS: list[str] = []  # e.g. ["2018-09-20"] to add Q4 2018 manually
EVENT_LABELS = {              # keyed by peak year; unlabeled ones get "Mon YYYY bear market"
    2000: "Dot-com bust",
    2007: "Global financial crisis",
    2020: "COVID crash",
    2022: "2022 rates bear market",
}


# --- Series definitions -----------------------------------------------------
@dataclass(frozen=True)
class Segment:
    source: str   # "yahoo" or "fred"
    symbol: str


@dataclass(frozen=True)
class Series:
    name: str
    asset_class: str
    segments: tuple   # chronological, oldest (proxy) first -> newest (ETF) last
    note: str = ""


def Y(sym):
    return Segment("yahoo", sym)


SERIES = [
    Series("S&P 500", "Stocks", (Y("VFINX"),),
           "Vanguard 500 Index Fund, dividend-adjusted"),
    Series("Treasuries (intermediate)", "Treasuries", (Y("VFITX"), Y("IEF")),
           "VFITX until IEF launches (2002)"),
    Series("Treasuries (long)", "Treasuries", (Y("VUSTX"), Y("TLT")),
           "VUSTX until TLT launches (2002)"),
    Series("IG credit", "Credit", (Y("VFICX"), Y("LQD")),
           "VFICX until LQD launches (2002)"),
    Series("High yield", "Credit", (Y("VWEHX"), Y("HYG")),
           "VWEHX until HYG launches (2007)"),
    Series("Gold", "Commodities", (Y("GC=F"), Y("GLD")),
           "Gold futures (from Aug 2000) until GLD launches (2004)"),
    Series("Oil / broad commodities", "Commodities",
           (Segment("fred", "DCOILWTICO"), Y("DBC")),
           "WTI spot (price only) until DBC launches (2006); pre-2006 is oil only"),
    Series("US Dollar Index", "Currencies", (Y("DX-Y.NYB"),),
           "ICE DXY, price index (no carry); history predates 1995"),
]

DEFAULT_SHOW = ["S&P 500", "Treasuries (intermediate)", "IG credit", "Gold"]
