"""Presentation layer: Plotly figures only. Same objects work in notebooks, HTML, Streamlit."""
import math

import plotly.graph_objects as go
from plotly.subplots import make_subplots

import config
import events

CLASS_COLORS = {"Stocks": "#1f77b4", "Treasuries": "#2ca02c",
                "Credit": "#9467bd", "Commodities": "#ff7f0e",
                "Currencies": "#d62728"}
DASHES = ["solid", "dash", "dot", "dashdot"]
M = 30.4375  # days per month


def _styles() -> dict:
    """Colour by asset class, dash by position within the class (stable across selections)."""
    seen, out = {}, {}
    for s in config.SERIES:
        i = seen.get(s.asset_class, 0)
        seen[s.asset_class] = i + 1
        out[s.name] = dict(color=CLASS_COLORS.get(s.asset_class, "gray"),
                           dash=DASHES[i % len(DASHES)])
    return out


def _add_lines(fig, window, series, styles, row=None, col=None, legend=True):
    for name in series:
        if name not in window or window[name].dropna().empty:
            continue
        kw = dict(row=row, col=col) if row else {}
        fig.add_trace(go.Scatter(
            x=window.index / M, y=window[name], name=name, legendgroup=name,
            showlegend=legend, line=dict(width=1.8, **styles.get(name, {})),
            hovertemplate=f"{name}: %{{y:.1f}}<extra></extra>"), **kw)


def _markers(fig, crash, window_days, row=None, col=None):
    kw = dict(row=row, col=col) if row else {}
    fig.add_vline(x=0, line_dash="dot", line_color="gray", **kw)
    tm = (crash["trough"] - crash["peak"]).days
    lo, hi = window_days
    if lo is not None and hi is not None and not (math.isnan(lo) or math.isnan(hi)):
        if lo <= tm <= hi:
            fig.add_vline(x=tm / M, line_dash="dot", line_color="crimson", **kw)
    fig.add_hline(y=100, line_width=0.5, line_color="lightgray", **kw)


def _has_window_data(w, series) -> bool:
    return any(name in w and not w[name].dropna().empty for name in series)


def event_panels(levels, crashes, series, pre_months=12, post_months=24, ncols=2):
    """Small multiples: one panel per crash. Grey line = peak, red line = equity trough."""
    recs = crashes.to_dict("records")
    if not recs:
        return go.Figure()
    nrows = math.ceil(len(recs) / ncols)
    titles = [f"{c['name']}<br><sup>peak {c['peak']:%Y-%m-%d}, S&P {c['depth']:.0%}</sup>"
              for c in recs]
    fig = make_subplots(rows=nrows, cols=ncols, subplot_titles=titles,
                        vertical_spacing=0.14 / max(nrows, 1) * 2, horizontal_spacing=0.06)
    styles = _styles()
    legend_shown = False
    for i, c in enumerate(recs):
        r, k = i // ncols + 1, i % ncols + 1
        w = events.event_window(levels[series], c["peak"], pre_months, post_months)
        has_data = _has_window_data(w, series)
        _add_lines(fig, w, series, styles, r, k, legend=(has_data and not legend_shown))
        if has_data:
            legend_shown = True
            _markers(fig, c, (w.index.min(), w.index.max()), r, k)
        else:
            fig.add_annotation(
                text="No data for this period", x=0.5, y=0.5,
                xref="x domain", yref="y domain", showarrow=False,
                font=dict(color="gray", size=12), row=r, col=k)
        fig.update_xaxes(title_text="months from peak" if r == nrows else None, row=r, col=k)
    fig.update_layout(height=340 * nrows, template="plotly_white",
                      legend=dict(orientation="h", y=-0.08), hovermode="x unified",
                      margin=dict(t=60, b=40))
    fig.update_yaxes(title_text="peak = 100", col=1)
    return fig


def single_event(levels, crash, series, pre_months=12, post_months=24):
    w = events.event_window(levels[series], crash["peak"], pre_months, post_months)
    fig = go.Figure()
    has_data = _has_window_data(w, series)
    _add_lines(fig, w, series, _styles())
    if has_data:
        _markers(fig, crash, (w.index.min(), w.index.max()))
    else:
        fig.add_annotation(
            text="No data for this period", x=0.5, y=0.5,
            xref="paper", yref="paper", showarrow=False,
            font=dict(color="gray", size=14))
    fig.update_layout(
        title=f"{crash['name']} (peak {crash['peak']:%Y-%m-%d}, trough {crash['trough']:%Y-%m-%d})",
        xaxis_title="months from S&P 500 peak", yaxis_title="indexed, peak = 100",
        template="plotly_white", hovermode="x unified", height=520,
        legend=dict(orientation="h", y=-0.15))
    return fig


def timeline_figure(levels, series, start_date=None, end_date=None):
    """Full-history (or sliced) series on actual dates, rebased to 100 at window start."""
    w = levels[series].loc[start_date:end_date].copy()
    fig = go.Figure()
    styles = _styles()
    for name in series:
        s = w[name].dropna()
        if s.empty:
            continue
        rebased = s / s.iloc[0] * 100
        fig.add_trace(go.Scatter(
            x=rebased.index, y=rebased.values, name=name,
            line=dict(width=1.8, **styles.get(name, {})),
            hovertemplate=f"{name}: %{{y:.1f}}<extra></extra>"))
    fig.add_hline(y=100, line_width=0.5, line_color="lightgray")
    fig.update_layout(
        yaxis_title="indexed, start = 100",
        xaxis=dict(dtick="M3", tickformat="%b %Y", hoverformat="%Y-%m-%d"),
        template="plotly_white", hovermode="x unified", height=540,
        legend=dict(orientation="h", y=-0.18),
        margin=dict(t=30, b=40))
    return fig


def correlation_figure(corr, crashes):
    fig = go.Figure(go.Scatter(x=corr.index, y=corr.values, name=corr.name,
                               line=dict(color="#444", width=1.6)))
    for c in crashes.to_dict("records"):
        fig.add_vrect(x0=c["peak"], x1=c["trough"], fillcolor="crimson",
                      opacity=0.12, line_width=0)
    fig.add_hline(y=0, line_width=1, line_color="gray")
    fig.update_layout(title=f"Rolling correlation: {corr.name} (shaded = peak to trough)",
                      yaxis=dict(title="correlation", range=[-1, 1]),
                      template="plotly_white", height=420)
    return fig
