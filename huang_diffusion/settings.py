"""Paths and the trading day, shared by the capture and the measurement so they cannot disagree."""

from datetime import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "case-nvda.sqlite"
EVENTS_PATH = Path(__file__).parent / "events.json"
RESULTS_PATH = ROOT / "results" / "case-huang.json"
CONTEXT_PATH = ROOT / "results" / "context.json"
TEMPLATE_PATH = ROOT / "report" / "template.html"
REPORT_PATH = ROOT / "report" / "index.html"
SPILLOVER_PATH = ROOT / "results" / "spillover.json"
MINUTE_PATH = ROOT / "results" / "case-huang-minute.json"
SIGNIFICANCE_PATH = ROOT / "results" / "significance.json"
STRUCTURE_PATH = ROOT / "results" / "structure.json"
COVERAGE_PATH = ROOT / "results" / "coverage.json"

NY = "America/New_York"
DAY_OPEN = time(4, 0)  # pre-market opens
DAY_CLOSE = time(20, 0)  # after-hours trading ends
EARLY_CLOSE = time(17, 0)  # after-hours trading ends on a half-day
TABLES = {"1m": "bars_1m_ext", "5m": "bars_5m_ext"}
POLYGON_TABLE = "bars_1m_polygon"  # 1-minute bars from Polygon.io, kept apart from Yahoo's
POLYGON_KEY_PATHS = (ROOT / "data" / "polygon_key.txt", ROOT / "data" / "polygon_key.txt.txt")
