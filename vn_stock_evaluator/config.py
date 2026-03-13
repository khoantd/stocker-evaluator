from __future__ import annotations

import os
from typing import List

"""
Configuration constants and parameters for the VN stock evaluator.

Values are derived from the functional specification in `specs.md`.
"""

# Market gate thresholds
MA_PERIOD: int = 20
ADX_THRESHOLD: int = 25
RSI_LOWER: int = 35
RSI_UPPER: int = 65
INTERBANK_RATE_STRESS: float = 10.0  # percent — triggers liquidity stress flag
MIN_DAILY_LIQUIDITY_VND: int = 50_000_000_000  # VND 50 billion

# Trade plan parameters
STOP_LOSS_PCT: float = 0.03  # 3% below support
TARGET_PCT: float = 0.07  # 7% above entry (first target)
MIN_RR_RATIO: float = 2.0  # Minimum reward:risk to accept trade
STAGE1_SIZE_PCT: float = 0.50  # 50% position at confirmation
MAX_HOLDING_SESSIONS: int = 2  # Exit if no move within 2 sessions

# Priority sectors for screening
PRIORITY_SECTORS: List[str] = ["Banking", "Real Estate", "Technology", "Securities"]

# FTSE flow beneficiaries — get +1 catalyst bonus
FTSE_TICKERS: List[str] = ["VCB", "VHM", "VIC", "FPT", "STB", "CTG", "BID"]

# VNDirect conviction tickers — get +1 catalyst bonus
CONVICTION_TICKERS: List[str] = ["BID", "TCB", "MBB", "VHM", "CTD", "POW", "HDG"]

# Data source
VNSTOCK_SOURCE: str = "VCI"  # fallback: "TCBS"
HISTORY_DAYS: int = 90  # days of OHLCV history to fetch per ticker

# Watchlist — seed list, override via config or Google Sheet
DEFAULT_WATCHLIST: List[str] = [
    "VCB",
    "BID",
    "CTG",
    "MBB",
    "TCB",
    "ACB",
    "VPB",
    "HDB",
    "VHM",
    "VIC",
    "NLG",
    "DXG",
    "KDH",
    "PDR",
    "FPT",
    "CMG",
    "VGI",
    "SSI",
    "VND",
    "HCM",
    "MBS",
    "GEX",
    "REE",
    "POW",
    "NT2",
    "HPG",
    "HSG",
    "NKG",
    "MSN",
    "MWG",
    "PNJ",
]

# Telegram (values loaded from .env at runtime)
TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")

# FireAnt company profile API (values loaded from .env at runtime)
# Example base URL: "https://restv2.fireant.vn/symbols"
FIREANT_PROFILE_BASE_URL: str = os.getenv("FIREANT_PROFILE_BASE_URL", "")
FIREANT_BEARER_TOKEN: str = os.getenv("FIREANT_BEARER_TOKEN", "")

# Google Sheets
GSHEET_CREDENTIALS_FILE: str = "credentials.json"
GSHEET_SPREADSHEET_NAME: str = "VN_Stock_Trade_Log"

# Manual fallback margin-ban list for resilience
MARGIN_BANNED_Q1_2026 = {"NVL", "HVN", "VCK", "TCX", "MCH", "BCG"}

# When True, Step 3 ticker enrichment is skipped if the market gate has aborted.
# Default False preserves existing behaviour.
SKIP_TICKER_DATA_WHEN_ABORT: bool = False

