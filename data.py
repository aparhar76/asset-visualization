"""Data layer: download, stitch ETFs onto long-history proxies, cache to Parquet."""
import re
import warnings
from datetime import date
from pathlib import Path

import pandas as pd

import config

CACHE = Path(__file__).parent / config.CACHE_DIR / "prices_long.parquet"
CUSTOM_CACHE_DIR = Path(__file__).parent / config.CACHE_DIR / "custom"


# --- Fetchers ---------------------------------------------------------------
def _fetch_yahoo(symbol: str, start: str) -> pd.Series:
    import yfinance as yf
    h = yf.Ticker(symbol).history(start=start, auto_adjust=True)  # total-return adjusted
    if h.empty:
        raise ValueError(f"Yahoo returned no data for {symbol}")
    s = h["Close"].astype(float)
    s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    return s[~s.index.duplicated()].sort_index()


def _fetch_fred(series_id: str, start: str) -> pd.Series:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    df = pd.read_csv(url, index_col=0, parse_dates=True, na_values=["."])
    s = pd.to_numeric(df.iloc[:, 0], errors="coerce").dropna()
    s.index = pd.to_datetime(s.index).normalize()
    return s[s.index >= pd.Timestamp(start)].sort_index()


_FETCHERS = {"yahoo": _fetch_yahoo, "fred": _fetch_fred}


# --- Stitching --------------------------------------------------------------
def stitch(parts: list[tuple[str, pd.Series]]) -> tuple[pd.Series, pd.Series]:
    """Chain (label, series) pairs, oldest first.

    Each newer series takes over on its own first date; the older one is
    rescaled-free and the NEWER one is scaled so the level is continuous at
    the splice. Returns (level, source_label_per_date).
    """
    label0, s0 = parts[0]
    out = s0.dropna().copy()
    src = pd.Series(label0, index=out.index)
    for label, s in parts[1:]:
        s = s.dropna()
        d0 = s.index[0]
        prior = out[out.index <= d0]
        if prior.empty:
            raise ValueError(f"{label} starts before the proxy it should extend")
        scale = prior.iloc[-1] / s.iloc[0]
        out = pd.concat([out[out.index < d0], s * scale])
        src = pd.concat([src[src.index < d0], pd.Series(label, index=s.index)])
    return out, src


# --- Build / cache ----------------------------------------------------------
def build_long(start: str = config.START) -> pd.DataFrame:
    frames = []
    for ser in config.SERIES:
        try:
            parts = []
            for seg in ser.segments:
                parts.append((seg.symbol, _FETCHERS[seg.source](seg.symbol, start)))
            level, src = stitch(parts)
        except Exception as e:  # keep going; one bad ticker shouldn't kill the build
            warnings.warn(f"Skipping '{ser.name}': {e}")
            continue
        frames.append(pd.DataFrame({
            "date": level.index, "series": ser.name,
            "price": level.values, "source": src.values,
        }))
    if not frames:
        raise RuntimeError("No series could be downloaded")
    return pd.concat(frames, ignore_index=True)


def load_prices(refresh: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (levels, sources), both wide: index=date, columns=series name."""
    if CACHE.exists() and not refresh:
        long = pd.read_parquet(CACHE)
    else:
        long = build_long()
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        long.to_parquet(CACHE, index=False)
    levels = long.pivot(index="date", columns="series", values="price").sort_index()
    sources = long.pivot(index="date", columns="series", values="source").sort_index()
    order = [s.name for s in config.SERIES if s.name in levels.columns]
    # Different holiday calendars (e.g. FRED vs NYSE): bridge short gaps only
    return levels[order].ffill(limit=5), sources[order].ffill(limit=5)


def _custom_cache_path(symbol: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", symbol).strip(".") or "symbol"
    return CUSTOM_CACHE_DIR / f"{safe}.parquet"


def load_custom_price(symbol: str, refresh: bool = False) -> pd.Series:
    """Fetch and cache full-history daily prices for a custom Yahoo Finance symbol."""
    symbol = symbol.strip().upper()
    if not symbol:
        raise ValueError("Ticker symbol cannot be empty")
    path = _custom_cache_path(symbol)
    if path.exists() and not refresh:
        mtime_date = date.fromtimestamp(path.stat().st_mtime)
        if mtime_date == date.today():
            df = pd.read_parquet(path)
            s = pd.Series(df["price"].values, index=pd.DatetimeIndex(df["date"], name="date"), name=symbol)
            return s.sort_index()
    s = _fetch_yahoo(symbol, start=config.START).rename(symbol)
    s.index.name = "date"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"date": s.index, "price": s.values}).to_parquet(path, index=False)
    return s


def clear_custom_cache() -> None:
    """Remove all cached custom ticker Parquet files."""
    if CUSTOM_CACHE_DIR.exists():
        for p in CUSTOM_CACHE_DIR.glob("*.parquet"):
            p.unlink(missing_ok=True)


def splice_audit(sources: pd.DataFrame) -> pd.DataFrame:
    """First/last date and day count per (series, source) so splices can be checked."""
    rows = []
    for col in sources:
        s = sources[col].dropna()
        for lab, grp in s.groupby(s, sort=False):
            rows.append({"series": col, "source": lab,
                         "first_date": grp.index.min().date(),
                         "last_date": grp.index.max().date(),
                         "days": len(grp)})
    return pd.DataFrame(rows)
