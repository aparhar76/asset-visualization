"""Analytics layer: pure functions, DataFrame in -> DataFrame out, no plotting."""
import numpy as np
import pandas as pd


def _at(s: pd.Series, date: pd.Timestamp, tol_days: int = 7) -> float:
    """Last observation on or before `date` (NaN if none within tolerance)."""
    s = s.dropna().loc[:date]
    if s.empty or (date - s.index[-1]).days > tol_days:
        return np.nan
    return float(s.iloc[-1])


# --- Crash detection --------------------------------------------------------
def detect_bear_markets(level: pd.Series, threshold: float = 0.20,
                        min_peak=None, labels: dict | None = None) -> pd.DataFrame:
    """Every stretch between all-time highs whose max drawdown >= threshold."""
    level = level.dropna()
    run_max = level.cummax()
    dd = level / run_max - 1
    sid = (level >= run_max).cumsum()          # new id at each all-time high
    df = pd.DataFrame({"dd": dd, "sid": sid})
    g = df.groupby("sid")
    out = pd.DataFrame({
        "peak": df.index.to_series().groupby(df["sid"]).first(),
        "trough": g["dd"].idxmin(),
        "depth": g["dd"].min(),
    })
    out["recovered"] = out.index != sid.iloc[-1]
    out = out[out["depth"] <= -threshold]
    if min_peak is not None:
        out = out[out["peak"] >= pd.Timestamp(min_peak)]
    labels = labels or {}
    out["name"] = [labels.get(p.year, f"{p:%b %Y} bear market") for p in out["peak"]]
    return out[["name", "peak", "trough", "depth", "recovered"]].reset_index(drop=True)


def crash_from_peak(level: pd.Series, peak_date, name: str | None = None) -> dict:
    """Build one crash record from a manually chosen peak date."""
    level = level.dropna()
    before = level.loc[:pd.Timestamp(peak_date)]
    p_date, p_val = before.index[-1], before.iloc[-1]
    after = level.loc[p_date:]
    higher = after.iloc[1:][after.iloc[1:] > p_val]
    end = higher.index[0] if len(higher) else after.index[-1]
    seg = after.loc[:end]
    return {"name": name or f"Custom: {p_date:%b %Y}", "peak": p_date,
            "trough": seg.idxmin(), "depth": seg.min() / p_val - 1,
            "recovered": len(higher) > 0}


def build_crash_table(level: pd.Series, threshold=0.20, min_peak=None,
                      labels=None, custom_peaks=()) -> pd.DataFrame:
    tbl = detect_bear_markets(level, threshold, min_peak, labels)
    extra = [crash_from_peak(level, d) for d in custom_peaks]
    if extra:
        tbl = pd.concat([tbl, pd.DataFrame(extra)], ignore_index=True)
    return tbl.drop_duplicates("peak").sort_values("peak").reset_index(drop=True)


# --- Event windows ----------------------------------------------------------
def event_window(levels: pd.DataFrame, peak, pre_months=12, post_months=24) -> pd.DataFrame:
    """Rebase every column to 100 at the peak; index = calendar days from peak."""
    peak = pd.Timestamp(peak)
    start = peak - pd.DateOffset(months=pre_months)
    end = peak + pd.DateOffset(months=post_months)
    w = levels.loc[start:end].copy()
    for col in w:
        base = _at(levels[col], peak)
        w[col] = w[col] / base * 100 if not np.isnan(base) else np.nan
    w.index = (w.index - peak).days
    w.index.name = "days_from_peak"
    return w


def summary_table(levels: pd.DataFrame, crashes: pd.DataFrame, post_months=24,
                  rebound_months=12, classes: dict | None = None) -> pd.DataFrame:
    """Per crash x series: peak->equity-trough return, rebound, drawdown, recovery."""
    rebound_col = f"trough to +{rebound_months}m"
    rows = []
    for c in crashes.to_dict("records"):
        peak, trough = c["peak"], c["trough"]
        end = peak + pd.DateOffset(months=post_months)
        for col in levels:
            s = levels[col].dropna()
            p0, p1 = _at(s, peak), _at(s, trough)
            row = {"crash": c["name"], "asset class": (classes or {}).get(col, ""),
                   "series": col, "peak to trough": np.nan, rebound_col: np.nan,
                   "max drawdown": np.nan, "recovery days": np.nan}
            if not np.isnan(p0):
                row["peak to trough"] = p1 / p0 - 1
                reb = trough + pd.DateOffset(months=rebound_months)
                if reb <= s.index[-1]:
                    p2 = _at(s, reb)
                    row[rebound_col] = p2 / p1 - 1
                w = s.loc[peak:end]
                row["max drawdown"] = (w / w.cummax() - 1).min()
                after = s.loc[trough:]
                back = after[after >= p0]
                if len(back):
                    row["recovery days"] = (back.index[0] - trough).days
            rows.append(row)
    return pd.DataFrame(rows)


def rolling_correlation(levels: pd.DataFrame, a: str, b: str, window: int = 126) -> pd.Series:
    """Rolling correlation of daily returns (126 trading days ~ 6 months)."""
    r = levels[[a, b]].pct_change().dropna()
    return r[a].rolling(window).corr(r[b]).dropna().rename(f"{a} vs {b}")
