"""Streamlit dashboard.  Run:  streamlit run app.py"""
import pandas as pd
import streamlit as st

import config
import data
import events
import plots

st.set_page_config(page_title="Crash event study", layout="wide")
st.title("Stocks, bonds, credit and commodities around major crashes")


@st.cache_data(show_spinner="Loading prices...")
def get_prices():
    return data.load_prices()


@st.cache_data(show_spinner="Loading custom ticker...")
def get_custom_price(symbol: str):
    return data.load_custom_price(symbol)


with st.sidebar:
    if st.button("Refresh data from Yahoo / FRED"):
        with st.spinner("Downloading..."):
            data.load_prices(refresh=True)
            data.clear_custom_cache()
        st.cache_data.clear()
        st.rerun()
    threshold = st.slider("Crash = S&P drawdown of at least", 10, 40,
                          int(config.DETECT_THRESHOLD * 100), format="%d%%") / 100
    pre = st.slider("Months before peak", 3, 24, 12)
    post = st.slider("Months after peak", 6, 48, 24)

try:
    levels, sources = get_prices()
except Exception as e:
    st.error(f"Could not load data: {e}")
    st.stop()

classes = {s.name: s.asset_class for s in config.SERIES}
available = list(levels.columns)

crashes_all = events.build_crash_table(
    levels[config.STOCK_SERIES], threshold, config.DETECT_FROM,
    config.EVENT_LABELS, config.CUSTOM_PEAKS)

with st.sidebar:
    chosen_crashes = st.multiselect("Crashes", crashes_all["name"].tolist(),
                                    default=crashes_all["name"].tolist())
    series = st.multiselect("Series", available,
                            default=[s for s in config.DEFAULT_SHOW if s in available])
    st.divider()
    custom_mode = st.toggle("Custom Yahoo Finance symbol", value=False)
    custom_symbol_raw = st.text_input("Custom ticker symbol", placeholder="e.g. NVDA, AAPL, ^GSPC")
    corr_window = st.select_slider("Correlation window (trading days)",
                                   [63, 126, 252], value=126)

custom_symbol = custom_symbol_raw.strip().upper()
custom_error = None
chart_levels, chart_series = levels, series

if custom_mode:
    if not custom_symbol:
        st.sidebar.info("Enter a Yahoo Finance ticker symbol (e.g. NVDA).")
    else:
        try:
            custom_s = get_custom_price(custom_symbol)
            chart_levels = custom_s.to_frame(name=custom_symbol)
            chart_series = [custom_symbol]
        except Exception as e:
            custom_error = str(e)
            st.sidebar.error(f"Could not load '{custom_symbol}': {custom_error}")

crashes = crashes_all[crashes_all["name"].isin(chosen_crashes)]
if crashes.empty:
    st.info("Pick at least one crash.")
    st.stop()
if not custom_mode and not series:
    st.info("Pick at least one series.")
    st.stop()

tab0, tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["Timeline", "Panels", "Single crash", "Summary table", "Stock/bond correlation", "Data audit"])


def _custom_ready() -> bool:
    if not custom_mode:
        return True
    if not custom_symbol:
        st.info("Enter a Yahoo Finance ticker symbol in the sidebar.")
        return False
    if custom_error:
        st.error(f"Could not load `{custom_symbol}`: {custom_error}")
        return False
    return True


with tab0:
    if _custom_ready():
        min_date = chart_levels.index.min().date()
        max_date = chart_levels.index.max().date()
        if min_date < max_date:
            start_date, end_date = st.slider(
                "Date range", min_value=min_date, max_value=max_date,
                value=(min_date, max_date), format="YYYY-MM-DD",
                key=f"timeline_range_{min_date}_{max_date}")
        else:
            start_date, end_date = min_date, max_date
        st.plotly_chart(plots.timeline_figure(chart_levels, chart_series,
                                              pd.Timestamp(start_date), pd.Timestamp(end_date)),
                        use_container_width=True)
        st.caption("Each series is indexed to 100 at its first available date in the selected range.")

with tab1:
    if _custom_ready():
        st.plotly_chart(plots.event_panels(chart_levels, crashes, chart_series, pre, post),
                        use_container_width=True)
        st.caption("Grey dotted line = S&P 500 peak. Red dotted line = S&P 500 trough.")

with tab2:
    if _custom_ready():
        name = st.selectbox("Crash", crashes["name"].tolist())
        crash = crashes[crashes["name"] == name].iloc[0].to_dict()
        st.plotly_chart(plots.single_event(chart_levels, crash, chart_series, pre, post),
                        use_container_width=True)

with tab3:
    if not series:
        st.info("Pick at least one series in the sidebar to view the summary table.")
    else:
        tbl = events.summary_table(levels[series], crashes, post, 12, classes)
        pct = [c for c in tbl.columns if c in ("peak to trough", "max drawdown")
               or c.startswith("trough to")]
        st.dataframe(tbl.style.format({c: "{:.1%}" for c in pct} | {"recovery days": "{:.0f}"},
                                      na_rep="n/a"), use_container_width=True, hide_index=True)
        st.download_button("Download CSV", tbl.to_csv(index=False), "crash_summary.csv")
        st.caption("Returns are total-return, measured from the S&P peak to the S&P trough. "
                   "Recovery days = days from the S&P trough until the series is back at its peak-date level.")

with tab4:
    bond_opts = [s for s in available if classes[s] == "Treasuries"] or available
    bond = st.selectbox("Bond series", bond_opts)
    corr = events.rolling_correlation(levels, config.STOCK_SERIES, bond, corr_window)
    st.plotly_chart(plots.correlation_figure(corr, crashes), use_container_width=True)

with tab5:
    st.write("Where each series switches from its long-history proxy to the ETF:")
    st.dataframe(data.splice_audit(sources), use_container_width=True, hide_index=True)
    st.write("Notes:")
    for s in config.SERIES:
        st.markdown(f"- **{s.name}**: {s.note}")
    st.caption(f"Data through {levels.index.max():%Y-%m-%d}")
