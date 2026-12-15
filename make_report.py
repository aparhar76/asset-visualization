"""No-server option: writes a standalone HTML report + CSV.  Run: python make_report.py"""
from pathlib import Path

import config
import data
import events
import plots

levels, _ = data.load_prices()
crashes = events.build_crash_table(levels[config.STOCK_SERIES], config.DETECT_THRESHOLD,
                                   config.DETECT_FROM, config.EVENT_LABELS, config.CUSTOM_PEAKS)
classes = {s.name: s.asset_class for s in config.SERIES}
out = Path("out"); out.mkdir(exist_ok=True)
plots.event_panels(levels, crashes, list(levels.columns)).write_html(out / "crash_panels.html")
events.summary_table(levels, crashes, classes=classes).to_csv(out / "crash_summary.csv", index=False)
print(crashes)
print(f"Wrote {out}/crash_panels.html and crash_summary.csv")
