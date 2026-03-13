
spec = """# VN Stock Short-Term Evaluator — Python Implementation Spec
# Version: 1.0 | Target: Agent-executable implementation
# Date: 2026-03-02

spec_content = '''
================================================================
PROJECT: vn_stock_evaluator
PURPOSE: Automated daily pipeline to identify Vietnamese stocks
         with 1-5 day price movement potential, based on the
         VN-Index short-term trading framework.
================================================================

## 1. PROJECT STRUCTURE

vn_stock_evaluator/
├── main.py                    # Orchestrator — runs full pipeline
├── config.py                  # All thresholds, constants, watchlist
├── requirements.txt
├── data/
│   ├── fetcher.py             # All external data fetching (vnstock, SSI)
│   └── margin_ban.py          # HOSE margin restriction list loader
├── analysis/
│   ├── indicators.py          # TA computation (RSI, MACD, Ichimoku, OBV, ADX)
│   ├── screener.py            # Step 2: Universe filter logic
│   ├── pattern.py             # Step 3: Chart setup detection
│   └── catalyst.py            # Step 4: News + fundamentals enrichment
├── trade/
│   └── planner.py             # Step 5: Trade card generator (entry/SL/TP/RR)
├── output/
│   ├── notifier.py            # Telegram notification
│   └── logger.py              # Google Sheets / CSV trade log
└── tests/
    └── test_pipeline.py       # Unit tests for each module


## 2. DEPENDENCIES (requirements.txt)

vnstock>=3.2.0          # Vietnam stock data — VCI + TCBS sources
pandas>=2.0.0
pandas-ta>=0.3.14b      # RSI, MACD, OBV, ADX
numpy>=1.26.0
requests>=2.31.0
python-telegram-bot>=20.0
gspread>=5.12.0         # Google Sheets logging
python-dotenv>=1.0.0
schedule>=1.2.0         # Cron-like job scheduling
beautifulsoup4>=4.12.0  # HOSE margin list scraping
lxml>=4.9.0


## 3. config.py — CONSTANTS & PARAMETERS

# Market gate thresholds
MA_PERIOD = 20
ADX_THRESHOLD = 25
RSI_LOWER = 35
RSI_UPPER = 65
INTERBANK_RATE_STRESS = 10.0          # percent — triggers liquidity stress flag
MIN_DAILY_LIQUIDITY_VND = 50_000_000_000   # VND 50 billion

# Trade plan parameters
STOP_LOSS_PCT = 0.03                  # 3% below support
TARGET_PCT = 0.07                     # 7% above entry (first target)
MIN_RR_RATIO = 2.0                    # Minimum reward:risk to accept trade
STAGE1_SIZE_PCT = 0.50                # 50% position at confirmation
MAX_HOLDING_SESSIONS = 2              # Exit if no move within 2 sessions

# Priority sectors for screening
PRIORITY_SECTORS = ["Banking", "Real Estate", "Technology", "Securities"]

# FTSE flow beneficiaries — get +1 catalyst bonus
FTSE_TICKERS = ["VCB", "VHM", "VIC", "FPT", "STB", "CTG", "BID"]

# VNDirect conviction tickers — get +1 catalyst bonus
CONVICTION_TICKERS = ["BID", "TCB", "MBB", "VHM", "CTD", "POW", "HDG"]

# Data source
VNSTOCK_SOURCE = "VCI"     # fallback: "TCBS"
HISTORY_DAYS = 90          # days of OHLCV history to fetch per ticker

# Watchlist — seed list, override via config or Google Sheet
DEFAULT_WATCHLIST = [
    "VCB", "BID", "CTG", "MBB", "TCB", "ACB", "VPB", "HDB",
    "VHM", "VIC", "NLG", "DXG", "KDH", "PDR",
    "FPT", "CMG", "VGI",
    "SSI", "VND", "HCM", "MBS",
    "GEX", "REE", "POW", "NT2",
    "HPG", "HSG", "NKG",
    "MSN", "MWG", "PNJ"
]

# Telegram
TELEGRAM_BOT_TOKEN = ""    # load from .env
TELEGRAM_CHAT_ID = ""      # load from .env

# Google Sheets
GSHEET_CREDENTIALS_FILE = "credentials.json"
GSHEET_SPREADSHEET_NAME = "VN_Stock_Trade_Log"


## 4. data/fetcher.py

### 4.1 get_index_data() -> dict
"""
Fetch VN-Index daily close and compute 20-day MA.

Returns:
    {
        "last_close": float,
        "ma_20": float,
        "trend": "BULL" | "BEAR",       # close > ma_20 → BULL
        "date": str (YYYY-MM-DD)
    }

Implementation:
    Use vnstock:
        from vnstock import Vnstock
        index = Vnstock().stock(symbol="VNINDEX", source="VCI")
        df = index.quote.history(start=<90d ago>, end=<today>, interval="1D")
    Compute MA:
        df["ma_20"] = df["close"].rolling(20).mean()
    Return last row values.
"""

### 4.2 get_foreign_flow() -> dict
"""
Fetch aggregate foreign net buy/sell value for the previous session on HOSE.

Returns:
    {
        "net_value_vnd": float,          # positive = net buy, negative = net sell
        "sentiment": "POSITIVE" | "NEGATIVE"
    }

Implementation:
    Use vnstock Trading class:
        from vnstock import Trading
        trading = Trading(symbol="VN30", source="VCI")
        df = trading.price_board(symbols_list=[...VN30 tickers...])
    Aggregate foreignBuyValue - foreignSellValue across all tickers.
    
    Fallback: SSI FC Data API
        POST https://fc-data.ssi.com.vn/api/v2/Market/ForeignTrade
        Headers: {"Authorization": "Bearer <token>"}
        Body: {"market": "HOSE", "date": "<YYYY-MM-DD>"}
"""

### 4.3 get_ohlcv(ticker: str, days: int = 90) -> pd.DataFrame
"""
Fetch daily OHLCV history for a single ticker.

Returns:
    DataFrame with columns: [date, open, high, low, close, volume]
    Sorted ascending by date.

Implementation:
    from vnstock import Vnstock
    stock = Vnstock().stock(symbol=ticker, source="VCI")
    df = stock.quote.history(
        start=(today - timedelta(days=days)).strftime("%Y-%m-%d"),
        end=today.strftime("%Y-%m-%d"),
        interval="1D"
    )
    Rename columns to lowercase: time→date, open, high, low, close, volume
    Return df.sort_values("date").reset_index(drop=True)
"""

### 4.4 get_fundamentals(ticker: str) -> dict
"""
Fetch latest P/E ratio, sector, and EPS growth for a ticker.

Returns:
    {
        "pe_ratio": float | None,
        "sector": str | None,
        "eps_growth_yoy": float | None    # year-over-year, as decimal e.g. 0.15
    }

Implementation:
    from vnstock import Vnstock
    stock = Vnstock().stock(symbol=ticker, source="VCI")
    ratios = stock.finance.ratio(period="year", lang="en", dropna=True)
    company = stock.company.profile()
    Extract: pe = ratios["priceToEarning"].iloc[-1]
    Extract: sector from company profile
    Compute eps_growth: (eps_current - eps_prev) / abs(eps_prev)
"""

### 4.5 get_news(ticker: str, days: int = 7) -> list[dict]
"""
Fetch recent news headlines and broker notes for a ticker.

Returns:
    [{"title": str, "source": str, "date": str, "url": str}, ...]

Implementation:
    Use vnstock company news:
        stock.company.news()
    Filter last N days.
    Look for keywords in title (case-insensitive):
        BUY_KEYWORDS = ["mua", "buy", "khuyến nghị", "target price",
                        "tăng giá", "upside", "outperform"]
"""

### 4.6 get_earnings_calendar(ticker: str) -> dict
"""
Check if an earnings release is due within the next 5 trading days.

Returns:
    {
        "upcoming_earnings": bool,
        "expected_date": str | None
    }

Implementation:
    Use vnstock company events:
        stock.company.events()
    Filter for event_type containing "BCTC" or "earnings"
    Check if any event date falls within today + 5 days.
"""


## 5. data/margin_ban.py

### 5.1 get_margin_banned_tickers() -> set[str]
"""
Scrape current quarter's margin restriction list from HOSE.

Returns:
    Set of ticker strings that are margin-banned, e.g. {"NVL", "HVN", "VCK"}

Implementation:
    URL = "https://www.hsx.vn/Modules/Listed/Web/SecurityList"
    OR parse the quarterly PDF announcement from hsx.vn/en/news
    
    Fallback: maintain a manually updated set in config.py:
        MARGIN_BANNED_Q1_2026 = {"NVL", "HVN", "VCK", "TCX", "MCH", "BCG"}
    
    Cache result for 7 days in a local JSON file: data/margin_ban_cache.json
    {
        "fetched_at": "2026-03-02",
        "banned": ["NVL", "HVN", ...]
    }
"""


## 6. analysis/indicators.py

### 6.1 compute_indicators(df: pd.DataFrame) -> pd.DataFrame
"""
Add all required technical indicators as columns to the OHLCV DataFrame.

Input:  df with columns [date, open, high, low, close, volume]
Output: df with added columns:
    - rsi_14          : RSI with period 14 (pandas-ta)
    - macd_hist       : MACD histogram (12, 26, 9)
    - macd_line       : MACD line
    - signal_line     : Signal line
    - obv             : On-Balance Volume
    - adx             : ADX with period 14
    - kijun_sen       : Ichimoku Base Line (26-period)
    - tenkan_sen      : Ichimoku Conversion Line (9-period)
    - ma_20           : 20-period SMA of close
    - support_20      : Rolling 20-period low
    - resistance_20   : Rolling 20-period high
    - avg_vol_20      : Rolling 20-period average volume
    - avg_val_20      : Rolling 20-period average (close * volume) — liquidity proxy

Implementation:
    import pandas_ta as ta

    df["rsi_14"] = ta.rsi(df["close"], length=14)
    
    macd = ta.macd(df["close"], fast=12, slow=26, signal=9)
    df["macd_line"] = macd["MACD_12_26_9"]
    df["signal_line"] = macd["MACDs_12_26_9"]
    df["macd_hist"] = macd["MACDh_12_26_9"]
    
    df["obv"] = ta.obv(df["close"], df["volume"])
    df["adx"] = ta.adx(df["high"], df["low"], df["close"], length=14)["ADX_14"]
    
    # Ichimoku (manual — pandas-ta ichimoku returns tuple)
    period9_high = df["high"].rolling(9).max()
    period9_low = df["low"].rolling(9).min()
    df["tenkan_sen"] = (period9_high + period9_low) / 2

    period26_high = df["high"].rolling(26).max()
    period26_low = df["low"].rolling(26).min()
    df["kijun_sen"] = (period26_high + period26_low) / 2
    
    df["ma_20"] = df["close"].rolling(20).mean()
    df["support_20"] = df["low"].rolling(20).min()
    df["resistance_20"] = df["high"].rolling(20).max()
    df["avg_vol_20"] = df["volume"].rolling(20).mean()
    df["avg_val_20"] = (df["close"] * df["volume"]).rolling(20).mean()

    return df
"""


## 7. analysis/screener.py

### 7.1 screen_universe(watchlist: list, margin_banned: set) -> list[dict]
"""
Apply Step 2 filters to the full watchlist.

For each ticker in watchlist:
1. Fetch OHLCV → compute indicators
2. Apply all filters (see below)
3. Return list of passing tickers with indicator snapshot

Filter conditions (ALL must be True):
    last_row["avg_val_20"] >= MIN_DAILY_LIQUIDITY_VND
    last_row["close"] >= last_row["ma_20"]
        OR (close within 2% below support and volume surge)  # reversal condition
    RSI_LOWER <= last_row["rsi_14"] <= RSI_UPPER
    ticker NOT IN margin_banned
    fundamentals["sector"] IN PRIORITY_SECTORS  (soft filter — log but don't hard-exclude)

Returns:
    [
        {
            "ticker": str,
            "close": float,
            "ma_20": float,
            "rsi_14": float,
            "adx": float,
            "avg_val_20": float,
            "sector": str,
            "df": pd.DataFrame   # full indicator df for pattern analysis
        },
        ...
    ]
"""


## 8. analysis/pattern.py

### 8.1 detect_setup(ticker_data: dict) -> dict
"""
Detect which of the 3 high-probability setups is present.

Input: ticker_data dict from screener (includes "df" with indicators)

Setup detection (use last 2 rows: row = df.iloc[-1], prev = df.iloc[-2]):

SETUP A — Support Bounce:
    condition_1: row["close"] <= row["support_20"] * 1.02     # within 2% of support
    condition_2: row["volume"] > row["avg_vol_20"] * 1.5      # volume surge
    condition_3: row["rsi_14"] > prev["rsi_14"]               # RSI turning up
    → if all 3 True: setup = "support_bounce"

SETUP B — Breakout:
    condition_1: row["close"] > prev["resistance_20"]          # close above resistance
    condition_2: row["volume"] > row["avg_vol_20"] * 1.5       # volume confirmation
    → if both True: setup = "breakout"

SETUP C — Ichimoku Kijun Bounce:
    condition_1: abs(row["close"] - row["kijun_sen"]) / row["kijun_sen"] < 0.015
                                                               # within 1.5% of Kijun
    condition_2: row["macd_hist"] > prev["macd_hist"]          # MACD histogram rising
    → if both True: setup = "kijun_bounce"

Minimum confidence gate:
    ADX must be > ADX_THRESHOLD (25) for any setup to pass

Returns:
    {
        "ticker": str,
        "setup": str | None,       # "support_bounce" | "breakout" | "kijun_bounce" | None
        "confidence": int,         # count of True conditions (max 3)
        "support_level": float,
        "resistance_level": float,
        "kijun_sen": float,
        "adx": float,
        "close": float,
        "rsi_14": float,
        "macd_hist": float
    }

    If no setup detected OR adx <= ADX_THRESHOLD → return with setup = None
    (caller discards these)
"""


## 9. analysis/catalyst.py

### 9.1 score_catalyst(ticker: str, setup_data: dict) -> dict
"""
Enrich a setup-qualified ticker with catalyst scoring.

Scoring rules (additive):
    +2 : broker_note_found — any BUY_KEYWORDS hit in news within last 7 days
    +2 : upcoming_earnings — earnings release within next 5 trading days
    +1 : pe_below_sector   — pe_ratio < sector average P/E
                             Use hardcoded sector P/E benchmarks:
                             SECTOR_PE = {
                                "Banking": 14.0,
                                "Real Estate": 20.0,
                                "Technology": 25.0,
                                "Securities": 18.0,
                                "Other": 16.0
                             }
    +1 : ftse_beneficiary  — ticker in FTSE_TICKERS list
    +1 : conviction_ticker — ticker in CONVICTION_TICKERS list

Returns setup_data dict extended with:
    {
        ...setup_data,
        "catalyst_score": int,
        "broker_note": bool,
        "upcoming_earnings": bool,
        "pe_below_sector": bool,
        "sector": str,
        "pe_ratio": float | None
    }
"""


## 10. trade/planner.py

### 10.1 generate_trade_plan(enriched: dict) -> dict | None
"""
Generate a complete trade card. Discard if R:R < MIN_RR_RATIO.

Calculations:
    entry_price  = enriched["close"]
    stop_loss    = enriched["support_level"] * (1 - STOP_LOSS_PCT)
    target_1     = enriched["resistance_level"]
    risk         = entry_price - stop_loss
    reward       = target_1 - entry_price
    rr_ratio     = reward / risk if risk > 0 else 0

    IF rr_ratio < MIN_RR_RATIO: return None

    session_deadline = next_n_trading_days(today, MAX_HOLDING_SESSIONS)
    stage2_trigger   = "Holds above support in next session"

Returns:
    {
        "ticker": str,
        "setup": str,
        "catalyst_score": int,
        "entry_price": float,
        "stop_loss": float,
        "target_1": float,
        "risk_pct": float,             # (entry - stop) / entry * 100
        "reward_pct": float,           # (target - entry) / entry * 100
        "rr_ratio": float,
        "stage1_size": "50%",
        "stage2_trigger": str,
        "session_deadline": str,       # YYYY-MM-DD
        "sector": str,
        "broker_note": bool,
        "upcoming_earnings": bool
    }

Helper:
    next_n_trading_days(date, n) → skip weekends, return date string
"""


## 11. output/notifier.py

### 11.1 send_telegram_briefing(market_gate: dict, trade_plans: list[dict])
"""
Send morning briefing to Telegram.

Message format (Markdown):
    🇻🇳 *VN Stock Morning Scan — {date}*

    📊 *Market Gate*
    VN-Index: {last_close} | Trend: {trend}
    Foreign Flow: {net_value_vnd formatted} ({sentiment})
    Liquidity Stress: {YES/NO}

    ✅ *Top Picks* (sorted by catalyst_score DESC, then rr_ratio DESC)
    Limit to top 3 plans.

    For each plan:
    🔹 *{ticker}* | Setup: {setup}
    Entry: {entry_price} | SL: {stop_loss} | TP: {target_1}
    R:R {rr_ratio:.1f} | Catalyst: {catalyst_score}/7
    Deadline: {session_deadline}
    {🔔 Earnings soon!  if upcoming_earnings}
    {📰 Broker note  if broker_note}

    ⚠️ *Reminders*
    - Do not chase ATC spikes (14:30–14:45)
    - Exit if no move within {MAX_HOLDING_SESSIONS} sessions
    - Verify margin eligibility before entry

Use python-telegram-bot:
    bot = telegram.Bot(token=TELEGRAM_BOT_TOKEN)
    await bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=msg, parse_mode="Markdown")
"""


## 12. output/logger.py

### 12.1 log_to_csv(trade_plans: list[dict], path: str = "output/trade_log.csv")
"""
Append trade plans to a local CSV trade log.
Columns match all fields in the trade plan dict + "logged_at" timestamp.
Create file with headers if not exists.
"""

### 12.2 log_to_gsheet(trade_plans: list[dict])
"""
Append trade plans to Google Sheets spreadsheet.
Use gspread with service account credentials from GSHEET_CREDENTIALS_FILE.
Sheet name: "TradeLog"
Same columns as CSV log.
Skip if credentials file not found — log warning only.
"""


## 13. main.py — ORCHESTRATOR

"""
Entry point. Run full pipeline in sequence.

def run_pipeline():
    # Load env
    load_dotenv()

    # --- STEP 1: Market Gate ---
    index_data    = fetcher.get_index_data()
    foreign_flow  = fetcher.get_foreign_flow()
    market_gate   = {
        **index_data,
        **foreign_flow,
        "liquidity_stress": foreign_flow.get("interbank_rate", 0) > INTERBANK_RATE_STRESS,
        "abort": index_data["trend"] == "BEAR" and foreign_flow["sentiment"] == "NEGATIVE"
    }

    if market_gate["abort"]:
        send_telegram_briefing(market_gate, [])
        return

    # --- STEP 2: Universe Screen ---
    margin_banned = margin_ban.get_margin_banned_tickers()
    candidates    = screener.screen_universe(DEFAULT_WATCHLIST, margin_banned)

    if not candidates:
        send_telegram_briefing(market_gate, [])
        return

    # --- STEP 3: Pattern Detection ---
    setups = []
    for c in candidates:
        result = pattern.detect_setup(c)
        if result["setup"] is not None:
            setups.append(result)

    # --- STEP 4: Catalyst Enrichment ---
    enriched = [catalyst.score_catalyst(s["ticker"], s) for s in setups]
    enriched.sort(key=lambda x: x["catalyst_score"], reverse=True)

    # --- STEP 5: Trade Plan Generation ---
    trade_plans = []
    for e in enriched:
        plan = planner.generate_trade_plan(e)
        if plan:
            trade_plans.append(plan)

    # --- OUTPUT ---
    notifier.send_telegram_briefing(market_gate, trade_plans[:3])
    logger.log_to_csv(trade_plans)
    logger.log_to_gsheet(trade_plans)


# Scheduling
import schedule, time

schedule.every().day.at("08:30").do(run_pipeline)

if __name__ == "__main__":
    run_pipeline()   # run once immediately on start
    while True:
        schedule.run_pending()
        time.sleep(60)
"""


## 14. ERROR HANDLING & RESILIENCE

- All fetcher functions must catch exceptions and return None / empty DataFrame
- If OHLCV fetch fails for a ticker → skip that ticker, log warning
- If Telegram send fails → log to file, do not crash pipeline
- If Google Sheets unavailable → silently fall back to CSV only
- Rate limiting: add time.sleep(0.5) between vnstock calls in batch loops
- All API tokens loaded from .env via python-dotenv — never hardcoded


## 15. TESTING (tests/test_pipeline.py)

Write unit tests covering:
- test_compute_indicators: verify RSI/MACD/Kijun columns exist and non-null
- test_screen_universe: mock OHLCV data, verify filter logic
- test_detect_setup: inject known setup conditions, assert correct setup label
- test_generate_trade_plan: verify RR discard logic and correct SL/TP math
- test_catalyst_score: verify scoring rules sum correctly
- Use pytest + unittest.mock to mock all vnstock and API calls
'''

# Write spec to file
with open("vn_stock_evaluator_spec.md", "w", encoding="utf-8") as f:
    f.write(spec_content)

print("Spec file written successfully.")
print(f"Character count: {len(spec_content)}")


## 16. FIX SPEC — MARKET GATE & WORKFLOW ROBUSTNESS (v1.1)

This section defines non-breaking enhancements to make the workflow output more robust when data is missing or degraded, based on observed payloads where:

- `index_data.last_close == 0`, `index_data.ma_20 == 0`, `index_data.trend == "BEAR"`
- `foreign_flow.net_value_vnd == 0`, `foreign_flow.sentiment == "NEGATIVE"`, `foreign_flow.interbank_rate == 0`
- `step_3_ticker_data.ohlcv == []` and `fundamentals` fields are all `null`

### 16.1 Data quality flags for index and foreign flow

**Goal**: Distinguish real market conditions from fallback/placeholder values so that `abort` is not triggered purely by missing data.

- **Change `get_index_data()` return schema** (vn_stock_evaluator/data/fetcher.py):
  - Add a new field: `data_quality: "ok" | "fallback"`.
  - When vnstock is unavailable, VNINDEX history is empty, or an exception occurs:
    - Keep existing placeholder values (`last_close = 0.0`, `ma_20 = 0.0`, `trend = "BEAR"`, `date = today`) for backward compatibility.
    - Set `data_quality = "fallback"`.
  - When data is successfully fetched and MA is computed:
    - Set `data_quality = "ok"`.

- **Change `get_foreign_flow()` return schema** (vn_stock_evaluator/data/fetcher.py):
  - Add a new field: `data_quality: "ok" | "fallback"`.
  - When Trading is unavailable, DataFrame is empty, required columns are missing, or an exception occurs:
    - Keep existing placeholder values (`net_value_vnd = 0.0`, `sentiment = "NEGATIVE"`, `interbank_rate = 0.0`) for backward compatibility.
    - Set `data_quality = "fallback"`.
  - When foreign flow is successfully aggregated:
    - Set `data_quality = "ok"`.

### 16.2 Foreign flow sentiment when net flow is exactly zero

**Goal**: Avoid treating zero net foreign flow as explicitly negative.

- In `get_foreign_flow()`:
  - Compute `net_value_vnd` as today.
  - Set `sentiment` as:
    - `"POSITIVE"` if `net_value_vnd > 0`
    - `"NEGATIVE"` if `net_value_vnd < 0`
    - `"NEUTRAL"` if `net_value_vnd == 0`
- Keep the numeric `net_value_vnd` unchanged so existing clients relying on the number continue to work.

### 16.3 Market gate abort logic uses data quality

**Goal**: Only trigger `market_gate.abort == True` when both index and foreign flow are based on real data, not fallbacks.

- In `api/app/workflow.py::run_workflow` (Step 1 — Market Gate):
  - After fetching `index_data` and `foreign_flow`, read:
    - `index_quality = index_data.get("data_quality", "ok")`
    - `flow_quality = foreign_flow.get("data_quality", "ok")`
  - Define a helper boolean:
    - `has_reliable_data = (index_quality == "ok" and flow_quality == "ok")`
  - Compute `abort` as:
    - `abort = (has_reliable_data and index_data.get("trend") == "BEAR" and foreign_flow.get("sentiment") == "NEGATIVE")`
  - Behavior when either data source is fallback:
    - `abort` MUST be `False`.
  - **No breaking changes** to existing keys:
    - `step_1_market_gate.index_data` shape remains the same, plus optional `data_quality`.
    - `step_1_market_gate.foreign_flow` shape remains the same, plus optional `data_quality`.
    - `step_1_market_gate.market_gate.abort` remains a boolean but will no longer be driven purely by fallback values.

### 16.4 Step 3 ticker data completeness flag

**Goal**: Let API consumers distinguish between “ticker fully enriched” and “ticker data unavailable/partial”.

- In `api/app/workflow.py::run_workflow` (Step 3 — Ticker data):
  - After populating `step3["ohlcv"]`, `step3["fundamentals"]`, `step3["news"]`, and `step3["earnings"]`, compute:
    - `has_price_history = bool(step3.get("ohlcv"))`
    - `fund = step3.get("fundamentals") or {}`
    - `has_any_fundamental = any(fund.get(k) is not None for k in ("pe_ratio", "sector", "eps_growth_yoy"))`
  - Add a new field:
    - `step3["data_available"] = bool(has_price_history or has_any_fundamental)`
  - Semantics:
    - `data_available == True`: at least one of OHLCV or key fundamentals is present and usable.
    - `data_available == False`: no OHLCV and all key fundamentals are `null`/missing; news/earnings alone are not considered sufficient for short-term evaluation.
  - Do not remove or rename existing keys in `step_3_ticker_data`.

### 16.5 Optional: Configurable skipping of Step 3 on abort

**Goal**: Allow environments that want to skip heavy ticker enrichment when the market gate has aborted, without forcing this behavior on all users.

- Add a new config flag in `vn_stock_evaluator/config.py`:
  - `SKIP_TICKER_DATA_WHEN_ABORT = False  # default to preserve current behavior`
- In `run_workflow`:
  - Before executing Step 3, compute:
    - `abort = result["step_1_market_gate"]["market_gate"]["abort"]`
  - Only run Step 3 when:
    - `ticker` is not `None`, and
    - `not (SKIP_TICKER_DATA_WHEN_ABORT and abort)`
  - If Step 3 is skipped due to this rule, omit `step_3_ticker_data` from the response (current behavior when `ticker` is not provided is unchanged).

### 16.6 Testing requirements for fixes

Add or update tests in `api/tests/test_api.py` and corresponding vn_stock_evaluator tests to cover:

- Index and foreign flow:
  - `get_index_data()` sets `data_quality == "fallback"` when vnstock is missing or history is empty.
  - `get_foreign_flow()` sets `data_quality == "fallback"` on failure and `"ok"` on success.
  - `get_foreign_flow()` returns `"NEUTRAL"` sentiment when `net_value_vnd == 0`.
- Market gate:
  - When both data_quality flags are `"ok"` and conditions `(trend == "BEAR" and sentiment == "NEGATIVE")` hold, `abort` is `True`.
  - When either data_quality is `"fallback"`, `abort` is always `False` even if trend is `"BEAR"` and sentiment is `"NEGATIVE"`.
- Ticker data:
  - When OHLCV is non-empty OR any of `pe_ratio`, `sector`, `eps_growth_yoy` is non-null, `step_3_ticker_data["data_available"]` is `True`.
  - When OHLCV is empty AND all three fundamental fields are null, `step_3_ticker_data["data_available"]` is `False`.
- Optional Step 3 skipping:
  - With `SKIP_TICKER_DATA_WHEN_ABORT = True` and `abort == True`, workflow output does NOT contain `step_3_ticker_data` even if `ticker` is provided.
  - With `SKIP_TICKER_DATA_WHEN_ABORT = False`, Step 3 is still executed when `ticker` is provided, regardless of `abort`.
