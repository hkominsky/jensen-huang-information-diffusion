"""Paths and the few constants shared by every module."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("IDM_DATA_DIR", ROOT / "data"))
DB_PATH = DATA_DIR / "idm.sqlite"
RAW_DIR = DATA_DIR / "raw"

BENCHMARK = "SPY"
NY = "America/New_York"
BAR_MIN = 5
BARS_PER_DAY = 78  # 09:30 .. 15:55

# Sent to sites that do not ask for a contact address.
GENERIC_USER_AGENT = "information-diffusion-model/0.1 (research script)"
