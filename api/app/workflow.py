"""
Workflow runner: executes the evaluator pipeline steps in sequence
and returns the result of each step for API consumers.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from vn_stock_evaluator.config import (
    INTERBANK_RATE_STRESS,
    MAX_HOLDING_SESSIONS,
    SKIP_TICKER_DATA_WHEN_ABORT,
)
from vn_stock_evaluator.data.fetcher import (
    get_earnings_calendar,
    get_foreign_flow,
    get_fundamentals,
    get_index_data,
    get_news,
    get_ohlcv,
)
from vn_stock_evaluator.data.margin_ban import get_margin_banned_tickers


logger = logging.getLogger(__name__)


def _compute_likely_action(result: Dict[str, Any], ticker: Optional[str]) -> Dict[str, Any]:
    """
    Derive a lightweight, heuristic investment action and confidence score
    from the existing workflow output. This is intentionally simple and
    non-binding; it should be treated as a hint, not advice.
    """
    market = result.get("step_1_market_gate") or {}
    index_data = market.get("index_data") or {}
    foreign_flow = market.get("foreign_flow") or {}
    market_gate = market.get("market_gate") or {}

    abort = bool(market_gate.get("abort"))
    reasons = []

    # 1. Market abort → STAY_OUT with high confidence.
    if abort:
        reasons.append(
            "Market gate aborted: VN-Index trend is BEAR with negative foreign flow on reliable data."
        )
        return {
            "action": "STAY_OUT",
            "confidence": 1.0,
            "reasons": reasons,
            "suggested_holding_sessions": None,
            "timeframe_label": None,
            "notes": "Heuristic signal only; not financial advice.",
        }

    # Helper for both ticker and market-only modes.
    def _market_score() -> int:
        score = 0
        trend = (index_data.get("trend") or "").upper()
        sentiment = (foreign_flow.get("sentiment") or "").upper()
        if trend == "BULL":
            score += 1
        if sentiment == "POSITIVE":
            score += 1
        return score

    # 2. If no ticker provided, base action purely on market context.
    if not ticker:
        score = _market_score()
        trend = (index_data.get("trend") or "").upper()
        sentiment = (foreign_flow.get("sentiment") or "").upper()

        if trend == "BULL":
            reasons.append("VN-Index is in a short-term BULL trend.")
        if sentiment == "POSITIVE":
            reasons.append("Foreign investors are net buyers (positive sentiment).")
        if score == 0:
            reasons.append("Market context is neutral; no strong positive signals detected.")

        if score <= 0:
            action = "WATCH"
        elif score == 1:
            action = "WATCH"
        else:
            action = "CONSIDER_BUY"

        confidence = min(score / 2.0, 1.0) if score > 0 else 0.5
        return {
            "action": action,
            "confidence": round(confidence, 2),
            "reasons": reasons,
            "suggested_holding_sessions": None,
            "timeframe_label": None,
            "notes": "Market-level heuristic only; not financial advice.",
        }

    # From here on, ticker is set.
    ticker_upper = ticker.upper()

    # 3. Margin ban → AVOID with strong confidence.
    margin = result.get("step_2_margin_banned") or {}
    banned_tickers = set(margin.get("tickers") or [])
    if ticker_upper in banned_tickers:
        reasons.append(f"{ticker_upper} is currently margin banned on HOSE.")
        return {
            "action": "AVOID",
            "confidence": 0.9,
            "reasons": reasons,
            "suggested_holding_sessions": None,
            "timeframe_label": None,
            "notes": "Heuristic signal only; not financial advice.",
        }

    # 4. Require at least some usable ticker data.
    ticker_data = result.get("step_3_ticker_data") or {}
    if not ticker_data or not ticker_data.get("data_available", False):
        reasons.append(f"No reliable price history or key fundamentals available for {ticker_upper}.")
        return {
            "action": "AVOID",
            "confidence": 0.7,
            "reasons": reasons,
            "suggested_holding_sessions": None,
            "timeframe_label": None,
            "notes": "Heuristic signal only; not financial advice.",
        }

    # 5. Scoring: combine market context, fundamentals, and simple catalysts.
    score = 0
    max_score = 6

    # 5.1 Market context.
    trend = (index_data.get("trend") or "").upper()
    sentiment = (foreign_flow.get("sentiment") or "").upper()
    if trend == "BULL":
        score += 1
        reasons.append("Market trend is BULL (close above 20-day MA).")
    if sentiment == "POSITIVE":
        score += 1
        reasons.append("Foreign flow is POSITIVE (net buying).")

    # 5.2 Fundamentals.
    fundamentals = ticker_data.get("fundamentals") or {}
    pe_ratio = fundamentals.get("pe_ratio")
    eps_growth = fundamentals.get("eps_growth_yoy")

    try:
        if eps_growth is not None and float(eps_growth) > 0:
            score += 1
            reasons.append("EPS growth year-over-year is positive.")
    except (TypeError, ValueError):
        pass

    try:
        if pe_ratio is not None:
            pe_val = float(pe_ratio)
            if 5.0 <= pe_val <= 25.0:
                score += 1
                reasons.append("P/E ratio is within a reasonable range (5–25).")
    except (TypeError, ValueError):
        pass

    # 5.3 Simple catalysts: upcoming earnings and bullish news keywords.
    earnings = ticker_data.get("earnings") or {}
    if earnings.get("upcoming_earnings"):
        score += 1
        reasons.append("Upcoming earnings release within the next few sessions.")

    news_items = ticker_data.get("news") or []
    if news_items:
        reasons.append(
            f"{len(news_items)} recent news or corporate announcements detected; review content before acting."
        )

        buy_keywords = [
            "mua",
            "buy",
            "khuyến nghị",
            "khuyen nghi",
            "target price",
            "tăng giá",
            "tang gia",
            "upside",
            "outperform",
        ]
        has_bullish_news = False
        for item in news_items:
            title = (item.get("title") or "").lower()
            if any(kw in title for kw in buy_keywords):
                has_bullish_news = True
                break
        if has_bullish_news:
            score += 1
            reasons.append("Recent news or broker notes contain bullish/BUY-related keywords.")

    # 6. Map score to discrete action.
    if score <= 1:
        action = "AVOID"
    elif 2 <= score <= 3:
        action = "WATCH"
    else:
        action = "CONSIDER_BUY"

    confidence = min(score / float(max_score), 1.0)

    # 7. Timeframe suggestion based on trade spec (short-term 1–2 sessions).
    if action == "CONSIDER_BUY":
        suggested_holding = MAX_HOLDING_SESSIONS
        timeframe_label = (
            f"Short-term trade; exit if no move within {MAX_HOLDING_SESSIONS} trading days."
        )
    elif action == "WATCH":
        suggested_holding = MAX_HOLDING_SESSIONS
        timeframe_label = (
            f"Monitor price action for up to {MAX_HOLDING_SESSIONS} trading days."
        )
    else:
        suggested_holding = None
        timeframe_label = None

    return {
        "action": action,
        "confidence": round(confidence, 2),
        "reasons": reasons,
        "suggested_holding_sessions": suggested_holding,
        "timeframe_label": timeframe_label,
        "notes": "Heuristic signal only; not financial advice.",
    }


def run_workflow(
    ticker: Optional[str] = None,
    ohlcv_days: int = 90,
    news_days: int = 7,
) -> Dict[str, Any]:
    """
    Run the full workflow steps and return each step's result.

    Steps:
      1. market_gate — index data, foreign flow, and derived gate (abort, liquidity_stress).
      2. margin_banned — list of margin-restricted tickers.
      3. ticker_data — (optional) if ticker is set: OHLCV, fundamentals, news, earnings for that ticker.

    Returns:
      A dict with keys step_1_market_gate, step_2_margin_banned, and optionally step_3_ticker_data.
      Each value is the result of that step's execution. Additionally, a derived
      likely_action block is included with a heuristic action and confidence score.
    """
    logger.info(
        "Running workflow: ticker=%s, ohlcv_days=%s, news_days=%s",
        ticker,
        ohlcv_days,
        news_days,
    )
    result: Dict[str, Any] = {}

    # --- Step 1: Market Gate ---
    logger.info("Step 1 — Market gate: fetching index and foreign flow.")
    index_data = get_index_data()
    foreign_flow = get_foreign_flow()
    interbank = foreign_flow.get("interbank_rate", 0.0) or 0.0
    liquidity_stress = float(interbank) > INTERBANK_RATE_STRESS
    index_quality = index_data.get("data_quality", "ok")
    flow_quality = foreign_flow.get("data_quality", "ok")
    has_reliable_data = index_quality == "ok" and flow_quality == "ok"
    abort = (
        has_reliable_data
        and index_data.get("trend") == "BEAR"
        and foreign_flow.get("sentiment") == "NEGATIVE"
    )
    logger.info(
        "Step 1 — Market gate: trend=%s, sentiment=%s, interbank_rate=%.3f, "
        "liquidity_stress=%s, abort=%s, index_quality=%s, flow_quality=%s",
        index_data.get("trend"),
        foreign_flow.get("sentiment"),
        float(interbank),
        liquidity_stress,
        abort,
        index_quality,
        flow_quality,
    )
    result["step_1_market_gate"] = {
        "index_data": index_data,
        "foreign_flow": foreign_flow,
        "market_gate": {
            "liquidity_stress": liquidity_stress,
            "abort": abort,
        },
    }

    # --- Step 2: Margin banned ---
    logger.info("Step 2 — Margin banned: loading margin-restricted tickers.")
    banned_set = get_margin_banned_tickers()
    sorted_banned = sorted(banned_set)
    result["step_2_margin_banned"] = {
        "tickers": sorted_banned,
    }
    logger.info(
        "Step 2 — Margin banned: %d tickers loaded.",
        len(sorted_banned),
    )

    # --- Step 3: Ticker data (optional) ---
    if ticker and not (SKIP_TICKER_DATA_WHEN_ABORT and abort):
        logger.info("Step 3 — Ticker data: enriching ticker=%s.", ticker)
        step3: Dict[str, Any] = {"ticker": ticker}
        # OHLCV
        try:
            df = get_ohlcv(ticker=ticker, days=ohlcv_days)
            step3["ohlcv"] = df.to_dict(orient="records") if not df.empty else []
        except Exception:  # noqa: BLE001
            step3["ohlcv"] = []
        # Fundamentals
        step3["fundamentals"] = get_fundamentals(ticker=ticker)
        # News
        step3["news"] = get_news(ticker=ticker, days=news_days)
        # Earnings
        step3["earnings"] = get_earnings_calendar(ticker=ticker)
        # Data availability flag
        fund = step3.get("fundamentals") or {}
        has_price_history = bool(step3.get("ohlcv"))
        has_any_fundamental = any(
            fund.get(k) is not None for k in ("pe_ratio", "sector", "eps_growth_yoy")
        )
        step3["data_available"] = bool(has_price_history or has_any_fundamental)
        logger.info(
            "Step 3 — Ticker data: ticker=%s, ohlcv_records=%d, data_available=%s",
            ticker,
            len(step3.get("ohlcv", [])),
            step3["data_available"],
        )
        result["step_3_ticker_data"] = step3
    elif ticker and SKIP_TICKER_DATA_WHEN_ABORT and abort:
        logger.info(
            "Step 3 — Ticker data skipped due to market gate abort: ticker=%s.",
            ticker,
        )

    # --- Likely action heuristic (non-binding) ---
    try:
        result["likely_action"] = _compute_likely_action(result, ticker)
    except Exception:  # noqa: BLE001
        # Never let heuristic scoring break the core workflow.
        logger.exception("Failed to compute likely_action for ticker=%s.", ticker)

    logger.info("Workflow completed for ticker=%s.", ticker)
    return result
