from __future__ import annotations

import datetime as dt
import logging
from typing import Any, Dict, List, Optional

import pandas as pd
import requests

from vn_stock_evaluator.config import (
    FIREANT_BEARER_TOKEN,
    FIREANT_PROFILE_BASE_URL,
    HISTORY_DAYS,
    VNSTOCK_SOURCE,
)

logger = logging.getLogger(__name__)

try:
    from vnstock import Vnstock, Trading  # type: ignore
except Exception:  # pragma: no cover - library import guarded for environments without vnstock
    Vnstock = None  # type: ignore
    Trading = None  # type: ignore


def _today() -> dt.date:
    return dt.date.today()


def _get_sector_from_fireant(ticker: str) -> Optional[str]:
    """
    Best-effort sector lookup via FireAnt profile API.

    Uses FIREANT_PROFILE_BASE_URL and FIREANT_BEARER_TOKEN from config.
    Returns None on any error or when sector cannot be inferred.
    """
    if not FIREANT_PROFILE_BASE_URL or not FIREANT_BEARER_TOKEN:
        return None

    url = f"{FIREANT_PROFILE_BASE_URL.rstrip('/')}/{ticker}/profile"
    headers = {
        "Authorization": f"Bearer {FIREANT_BEARER_TOKEN}",
        "Accept": "application/json",
    }

    try:
        resp = requests.get(url, headers=headers, timeout=5)
        if resp.status_code != 200:
            logger.info(
                "FireAnt profile request for %s failed with status %s",
                ticker,
                resp.status_code,
            )
            return None

        data: Any = resp.json()
        # Some APIs may wrap the profile in a list.
        if isinstance(data, list) and data:
            data = data[0]
        if not isinstance(data, dict):
            return None

        # Try a set of likely keys for sector / industry fields.
        for key in (
            "industry",
            "industryName",
            "industryEnName",
            "icbName",
            "sector",
            "sectorName",
        ):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    except Exception as exc:  # noqa: BLE001
        logger.info("FireAnt sector lookup failed for %s: %s", ticker, exc)

    return None


def _get_fireant_base_url() -> Optional[str]:
    """
    Derive the FireAnt API base URL (without path) from the configured profile base URL.

    Example:
      FIREANT_PROFILE_BASE_URL = "https://restv2.fireant.vn/symbols"
      -> base URL = "https://restv2.fireant.vn"
    """
    if not FIREANT_PROFILE_BASE_URL:
        return None
    base = FIREANT_PROFILE_BASE_URL.rstrip("/")
    if "/symbols" in base:
        base = base.split("/symbols", maxsplit=1)[0]
    return base.rstrip("/") or None


def _get_news_from_fireant(ticker: str, cutoff: dt.date) -> List[Dict[str, Any]]:
    """
    Best-effort news fallback via FireAnt posts API.

    Uses the same bearer token as the profile API. Returns an empty list on any
    error so that existing vnstock-based behaviour is preserved.
    """
    if not FIREANT_BEARER_TOKEN:
        return []


def _parse_news_date(raw: Any) -> pd.Timestamp:
    """
    Robust parser for news dates coming from different providers.

    - Handles standard ISO/date strings via pandas.
    - Detects epoch-based numeric timestamps and converts them correctly:
      * >= 1e11 → milliseconds since Unix epoch (common in VCI news payloads).
      * otherwise → seconds since Unix epoch.
    - Returns NaT on any parse error.
    """
    if raw is None:
        return pd.NaT

    try:
        # Numeric: treat as Unix epoch in seconds or milliseconds.
        if isinstance(raw, (int, float)) and not pd.isna(raw):
            # Heuristic: large values are almost certainly milliseconds.
            if abs(raw) >= 10**11:
                return pd.to_datetime(raw, unit="ms", origin="unix")
            return pd.to_datetime(raw, unit="s", origin="unix")

        # Fallback: let pandas infer from string / datetime-like.
        return pd.to_datetime(raw)
    except Exception:  # noqa: BLE001
        return pd.NaT

    base = _get_fireant_base_url()
    if not base:
        return []

    url = f"{base}/posts"
    headers = {
        "Authorization": f"Bearer {FIREANT_BEARER_TOKEN}",
        "Accept": "application/json",
    }
    params = {
        "symbol": ticker,
        "type": 1,  # company news
        "offset": 0,
        "limit": 50,
    }

    try:
        resp = requests.get(url, headers=headers, params=params, timeout=5)
        if resp.status_code != 200:
            logger.info(
                "FireAnt posts request for %s failed with status %s",
                ticker,
                resp.status_code,
            )
            return []

        data: Any = resp.json()
        if isinstance(data, dict) and "data" in data:
            data = data.get("data")
        if not isinstance(data, list):
            return []

        results: List[Dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue

            raw_date: Optional[Any] = None
            for key in (
                "publishedDate",
                "publishDate",
                "createdDate",
                "created_at",
                "date",
                "time",
            ):
                if key in item and item.get(key):
                    raw_date = item.get(key)
                    break

            if raw_date is None:
                continue

            try:
                date_val = pd.to_datetime(raw_date)
            except Exception:  # noqa: BLE001
                continue
            if pd.isna(date_val):
                continue

            if date_val.date() < cutoff:
                continue

            title = (
                item.get("title")
                or item.get("subject")
                or item.get("news_title")
                or ""
            )
            source = (
                item.get("source")
                or item.get("sourceName")
                or item.get("news_source")
                or "FireAnt"
            )
            url_field = (
                item.get("url")
                or item.get("shareUrl")
                or item.get("sourceUrl")
                or item.get("news_source_link")
                or ""
            )

            results.append(
                {
                    "title": str(title),
                    "source": str(source),
                    "date": date_val.date().isoformat(),
                    "url": str(url_field),
                }
            )

        logger.info("Fetched %d news items for %s from FireAnt.", len(results), ticker)
        return results
    except Exception as exc:  # noqa: BLE001
        logger.info("FireAnt news lookup failed for %s: %s", ticker, exc)
        return []


def get_index_data() -> Dict[str, Any]:
    """
    Fetch VN-Index daily close and compute 20-day MA.

    Returns:
        {
            "last_close": float,
            "ma_20": float,
            "trend": "BULL" | "BEAR",
            "date": "YYYY-MM-DD",
            "data_quality": "ok" | "fallback",
        }
    """
    _fallback = {"last_close": 0.0, "ma_20": 0.0, "trend": "BEAR", "date": _today().isoformat(), "data_quality": "fallback"}

    if Vnstock is None:
        logger.warning("vnstock library not available; returning placeholder index data.")
        return _fallback

    logger.info("Fetching VN-Index data from source %s for last %d days.", VNSTOCK_SOURCE, HISTORY_DAYS)
    try:
        index = Vnstock().stock(symbol="VNINDEX", source=VNSTOCK_SOURCE)
        start = _today() - dt.timedelta(days=HISTORY_DAYS)
        df = index.quote.history(
            start=start.strftime("%Y-%m-%d"),
            end=_today().strftime("%Y-%m-%d"),
            interval="1D",
        )
        if df.empty:
            raise ValueError("Empty VNINDEX history DataFrame")

        df = df.sort_values("time").reset_index(drop=True)
        df["ma_20"] = df["close"].rolling(20).mean()
        last = df.iloc[-1]
        trend = "BULL" if last["close"] > last["ma_20"] else "BEAR"
        logger.info(
            "Fetched VN-Index data from %s: date=%s, last_close=%.2f, ma_20=%.2f, trend=%s",
            VNSTOCK_SOURCE,
            pd.to_datetime(last["time"]).date().isoformat(),
            float(last["close"]),
            float(last["ma_20"]),
            trend,
        )
        return {
            "last_close": float(last["close"]),
            "ma_20": float(last["ma_20"]),
            "trend": trend,
            "date": pd.to_datetime(last["time"]).date().isoformat(),
            "data_quality": "ok",
        }
    except Exception as exc:  # pragma: no cover - network dependent
        logger.exception("Failed to fetch VN-Index data: %s", exc)
        return _fallback


def get_foreign_flow() -> Dict[str, Any]:
    """
    Fetch aggregate foreign net buy/sell value for the previous session on HOSE.

    Returns:
        {
            "net_value_vnd": float,  # positive = net buy, negative = net sell
            "sentiment": "POSITIVE" | "NEGATIVE" | "NEUTRAL",
            "interbank_rate": float,  # placeholder, currently 0.0
            "data_quality": "ok" | "fallback",
        }
    """
    _fallback = {"net_value_vnd": 0.0, "sentiment": "NEGATIVE", "interbank_rate": 0.0, "data_quality": "fallback"}

    if Trading is None:
        logger.warning("vnstock Trading class not available; returning neutral foreign flow.")
        return _fallback

    logger.info("Fetching foreign flow basket from source %s.", VNSTOCK_SOURCE)
    try:
        # Prefer a basket of liquid tickers to approximate HOSE foreign flow.
        # This avoids relying on index-level rows, which often report zero
        # foreign values for providers like VCI.
        from vn_stock_evaluator.config import DEFAULT_WATCHLIST

        trading = Trading(symbol="VNINDEX", source=VNSTOCK_SOURCE)
        df = trading.price_board(symbols_list=DEFAULT_WATCHLIST)
        if df is None or df.empty:
            # Fallback: keep previous behaviour using the VN30 index row.
            logger.info(
                "Basket foreign flow DataFrame empty; falling back to VN30 index row."
            )
            trading = Trading(symbol="VN30", source=VNSTOCK_SOURCE)
            df = trading.price_board(symbols_list=[trading.symbol])
            if df is None or df.empty:
                raise ValueError("Empty foreign flow DataFrame")

        # Column names may vary across vnstock versions and providers.
        # Normalise column labels (including MultiIndex) to strings before searching.
        def _col_name(col: Any) -> str:
            if isinstance(col, tuple):
                return "_".join(str(part) for part in col)
            return str(col)

        buy_col = next(
            (
                c
                for c in df.columns
                if "foreignbuyvalue" in _col_name(c).lower()
                or "foreign_buy_value" in _col_name(c).lower()
            ),
            None,
        )
        sell_col = next(
            (
                c
                for c in df.columns
                if "foreignsellvalue" in _col_name(c).lower()
                or "foreign_sell_value" in _col_name(c).lower()
            ),
            None,
        )
        if not buy_col or not sell_col:
            logger.warning("Foreign flow columns not found; returning fallback values.")
            return _fallback

        net_value = float((df[buy_col] - df[sell_col]).sum())
        if net_value > 0:
            sentiment = "POSITIVE"
        elif net_value < 0:
            sentiment = "NEGATIVE"
        else:
            sentiment = "NEUTRAL"
        logger.info(
            "Fetched foreign flow for VN30 from %s: net_value_vnd=%.0f, sentiment=%s",
            VNSTOCK_SOURCE,
            net_value,
            sentiment,
        )
        # Interbank rate not provided by vnstock; keep as 0.0 placeholder.
        return {"net_value_vnd": net_value, "sentiment": sentiment, "interbank_rate": 0.0, "data_quality": "ok"}
    except Exception as exc:  # pragma: no cover - network dependent
        logger.exception("Failed to fetch foreign flow data: %s", exc)
        return _fallback


def get_ohlcv(ticker: str, days: int = HISTORY_DAYS) -> pd.DataFrame:
    """
    Fetch daily OHLCV history for a single ticker.

    Returns a DataFrame with columns: [date, open, high, low, close, volume]
    sorted ascending by date.
    """
    if Vnstock is None:
        logger.warning("vnstock library not available; returning empty OHLCV for %s.", ticker)
        return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])

    logger.info("Fetching OHLCV for %s from source %s over last %d days.", ticker, VNSTOCK_SOURCE, days)
    try:
        stock = Vnstock().stock(symbol=ticker, source=VNSTOCK_SOURCE)
        start = _today() - dt.timedelta(days=days)
        df = stock.quote.history(
            start=start.strftime("%Y-%m-%d"),
            end=_today().strftime("%Y-%m-%d"),
            interval="1D",
        )
        if df.empty:
            logger.warning("OHLCV history empty for %s.", ticker)
            return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])

        df = df.rename(
            columns={
                "time": "date",
                "Open": "open",
                "High": "high",
                "Low": "low",
                "Close": "close",
                "Volume": "volume",
            }
        )
        # Normalize columns to lowercase
        df.columns = [c.lower() for c in df.columns]
        df = df[["date", "open", "high", "low", "close", "volume"]]
        df["date"] = pd.to_datetime(df["date"]).dt.date
        df = df.sort_values("date").reset_index(drop=True)
        logger.info("Fetched %d OHLCV rows for %s from %s.", len(df), ticker, VNSTOCK_SOURCE)
        return df
    except Exception as exc:  # pragma: no cover - network dependent
        logger.exception("Failed to fetch OHLCV for %s: %s", ticker, exc)
        return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])


def _get_fundamentals_for_source(ticker: str, source: str) -> Dict[str, Optional[Any]]:
    """Internal helper to fetch fundamentals for a specific vnstock source."""
    logger.info("Fetching fundamentals for %s from source %s.", ticker, source)
    stock = Vnstock().stock(symbol=ticker, source=source)
    ratios = stock.finance.ratio(period="year", lang="en", dropna=True)

    company_raw: Optional[Any] = None
    try:
        company_raw = stock.company.profile()
    except Exception as profile_exc:  # pragma: no cover - network dependent
        # Profile is a best-effort enrichment; log at lower level to avoid noisy output.
        logger.info("Company profile unavailable for %s from %s: %s", ticker, source, profile_exc)
        try:
            company_raw = stock.company.overview()
        except Exception as overview_exc:  # pragma: no cover - network dependent
            logger.info("Company overview unavailable for %s from %s: %s", ticker, source, overview_exc)
            company_raw = None

    pe_ratio = None
    if not ratios.empty:
        # Preferred direct column for providers that expose a simple name.
        pe_col: Optional[Any] = "priceToEarning" if "priceToEarning" in ratios.columns else None

        # Fallback: handle MultiIndex or Vietnamese-labelled columns such as
        # ('Chỉ tiêu định giá', 'P/E').
        if pe_col is None:
            for col in ratios.columns:
                parts = col if isinstance(col, tuple) else (col,)
                metric = str(parts[-1]).strip().lower()
                flat = " ".join(str(p).strip().lower() for p in parts)
                if "p/e" in metric or "p/e" in flat or metric == "pe":
                    pe_col = col
                    break

        if pe_col is not None:
            try:
                pe_val = ratios[pe_col].iloc[-1]
                if pd.notna(pe_val):
                    pe_ratio = float(pe_val)
            except Exception:  # noqa: BLE001
                pe_ratio = None

    sector = None
    if isinstance(company_raw, dict):
        sector = company_raw.get("industry", None) or company_raw.get("sector", None)
    if sector is None:
        # Fallback: attempt to enrich sector via FireAnt profile API, if configured.
        fireant_sector = _get_sector_from_fireant(ticker)
        if fireant_sector:
            sector = fireant_sector

    eps_growth_yoy = None
    if not ratios.empty:
        eps_col: Optional[Any] = "eps" if "eps" in ratios.columns else None

        # Fallback: handle MultiIndex or Vietnamese-labelled EPS columns such as
        # ('Chỉ tiêu định giá', 'EPS (VND)').
        if eps_col is None:
            for col in ratios.columns:
                parts = col if isinstance(col, tuple) else (col,)
                metric = str(parts[-1]).strip().lower()
                flat = " ".join(str(p).strip().lower() for p in parts)
                if "eps" in metric or "eps" in flat:
                    eps_col = col
                    break

        if eps_col is not None:
            try:
                series = ratios[eps_col]
                if len(series) >= 2:
                    eps_current = float(series.iloc[-1])
                    eps_prev = float(series.iloc[-2])
                    if eps_prev != 0:
                        eps_growth_yoy = (eps_current - eps_prev) / abs(eps_prev)
            except Exception:  # noqa: BLE001
                eps_growth_yoy = None

    logger.info(
        "Fetched fundamentals for %s from %s: pe_ratio=%s, sector=%s, eps_growth_yoy=%s",
        ticker,
        source,
        None if pe_ratio is None else float(pe_ratio),
        sector,
        eps_growth_yoy,
    )
    return {"pe_ratio": pe_ratio, "sector": sector, "eps_growth_yoy": eps_growth_yoy}


def get_fundamentals(ticker: str) -> Dict[str, Optional[Any]]:
    """
    Fetch latest P/E ratio, sector, and EPS growth for a ticker.

    Returns:
        {
            "pe_ratio": float | None,
            "sector": str | None,
            "eps_growth_yoy": float | None,
        }
    """
    if Vnstock is None:
        logger.warning("vnstock library not available; returning empty fundamentals for %s.", ticker)
        return {"pe_ratio": None, "sector": None, "eps_growth_yoy": None}

    # Primary attempt: use configured VNSTOCK_SOURCE (e.g. "VCI").
    try:
        return _get_fundamentals_for_source(ticker, VNSTOCK_SOURCE)
    except Exception as exc:  # pragma: no cover - network dependent
        logger.exception("Failed to fetch fundamentals for %s from %s: %s", ticker, VNSTOCK_SOURCE, exc)

    # Fallback attempt: if the primary source is not TCBS, try TCBS once
    # to mitigate upstream issues like HTTP 502 from a single provider.
    if VNSTOCK_SOURCE != "TCBS":
        try:
            logger.info("Retrying fundamentals for %s using TCBS fallback source.", ticker)
            return _get_fundamentals_for_source(ticker, "TCBS")
        except Exception as exc:  # pragma: no cover - network dependent
            logger.exception("Fallback fundamentals fetch for %s from TCBS also failed: %s", ticker, exc)

    return {"pe_ratio": None, "sector": None, "eps_growth_yoy": None}


def get_news(ticker: str, days: int = 7) -> List[Dict[str, Any]]:
    """
    Fetch recent news headlines and broker notes for a ticker.

    Returns:
        [{"title": str, "source": str, "date": str, "url": str}, ...]
    """
    cutoff = _today() - dt.timedelta(days=days)

    # Primary source: vnstock, with FireAnt as a best-effort fallback when available.
    if Vnstock is None:
        logger.warning(
            "vnstock library not available; attempting FireAnt news fallback for %s.",
            ticker,
        )
        return _get_news_from_fireant(ticker, cutoff)

    logger.info("Fetching news for %s from source %s (last %d days).", ticker, VNSTOCK_SOURCE, days)
    try:
        stock = Vnstock().stock(symbol=ticker, source=VNSTOCK_SOURCE)
        news_df = stock.company.news()
        if news_df is None or news_df.empty:
            # Fallback to FireAnt posts API when vnstock has no news.
            return _get_news_from_fireant(ticker, cutoff)

        results: List[Dict[str, Any]] = []
        for _, row in news_df.iterrows():
            # Prefer explicit publish date fields; fall back to provider-specific
            # Vietnamese names such as "public_date" or "created_at". For some
            # providers (e.g. VCI), these may be epoch-millisecond integers,
            # which are normalised via _parse_news_date.
            raw_date = (
                row.get("publishDate")
                or row.get("date")
                or row.get("public_date")
                or row.get("created_at")
            )
            date_val = _parse_news_date(raw_date)
            if pd.isna(date_val):
                continue
            if date_val.date() < cutoff:
                continue

            results.append(
                {
                    # Map common English names first, then Vietnamese/TCBS style fields.
                    "title": str(
                        row.get("title")
                        or row.get("news_title")
                        or row.get("news_sub_title")
                        or ""
                    ),
                    "source": str(
                        row.get("source")
                        or row.get("news_source")
                        or ""
                    ),
                    "date": date_val.date().isoformat(),
                    "url": str(
                        row.get("url")
                        or row.get("news_source_link")
                        or ""
                    ),
                }
            )
        logger.info("Fetched %d news items for %s from %s.", len(results), ticker, VNSTOCK_SOURCE)
        if results:
            return results

        # If vnstock returned only out-of-range or malformed rows, try FireAnt.
        return _get_news_from_fireant(ticker, cutoff)
    except Exception as exc:  # pragma: no cover - network dependent
        logger.exception("Failed to fetch news for %s from %s: %s", ticker, VNSTOCK_SOURCE, exc)
        # On upstream error, also attempt FireAnt before giving up.
        return _get_news_from_fireant(ticker, cutoff)


def get_earnings_calendar(ticker: str) -> Dict[str, Any]:
    """
    Check if an earnings release is due within the next 5 trading days.

    Returns:
        {
            "upcoming_earnings": bool,
            "expected_date": str | None,
        }
    """
    if Vnstock is None:
        logger.warning("vnstock library not available; returning empty earnings calendar for %s.", ticker)
        return {"upcoming_earnings": False, "expected_date": None}

    today = _today()
    horizon = today + dt.timedelta(days=5)

    logger.info("Fetching earnings calendar for %s from source %s up to %s.", ticker, VNSTOCK_SOURCE, horizon)
    try:
        stock = Vnstock().stock(symbol=ticker, source=VNSTOCK_SOURCE)
        events_df = stock.company.events()
        if events_df is None or events_df.empty:
            return {"upcoming_earnings": False, "expected_date": None}

        # Column names for event type/description vary across vnstock providers.
        # Heuristically pick the first column whose name suggests an event type/title.
        event_type_col: Optional[str] = None
        for col in events_df.columns:
            name = str(col).lower()
            if any(
                key in name
                for key in (
                    "event_type",
                    "eventtype",
                    "event_desc",
                    "event_name",
                    "eventname",
                    "event_list_name",
                    "event_list",
                    "event_title",
                    "description",
                    "content",
                )
            ):
                event_type_col = col
                break

        if not event_type_col:
            logger.warning(
                "Earnings event type column not found for %s; available columns: %s",
                ticker,
                list(events_df.columns),
            )
            return {"upcoming_earnings": False, "expected_date": None}

        mask = events_df[event_type_col].astype(str).str.contains("BCTC|earnings", case=False, na=False)
        candidates = events_df[mask]
        for _, row in candidates.iterrows():
            # Try multiple possible date fields used by different providers.
            raw_date: Optional[Any] = None
            for key in ("event_date", "date", "public_date", "issue_date", "record_date", "exright_date"):
                if key in row and pd.notna(row.get(key)):
                    raw_date = row.get(key)
                    break

            if raw_date is None:
                continue

            date_val = pd.to_datetime(raw_date)
            if pd.isna(date_val):
                continue
            if today <= date_val.date() <= horizon:
                logger.info(
                    "Upcoming earnings detected for %s on %s (source %s).",
                    ticker,
                    date_val.date().isoformat(),
                    VNSTOCK_SOURCE,
                )
                return {
                    "upcoming_earnings": True,
                    "expected_date": date_val.date().isoformat(),
                }

        return {"upcoming_earnings": False, "expected_date": None}
    except Exception as exc:  # pragma: no cover - network dependent
        logger.exception("Failed to fetch earnings calendar for %s: %s", ticker, exc)
        return {"upcoming_earnings": False, "expected_date": None}

