from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from vn_stock_evaluator.data.fetcher import (
    get_earnings_calendar,
    get_foreign_flow,
    get_fundamentals,
    get_index_data,
    get_news,
    get_ohlcv,
)
from vn_stock_evaluator.data.margin_ban import get_margin_banned_tickers

from api.app.workflow import run_workflow


router = APIRouter(tags=["stocks"])


@router.get("/index", summary="Get VN-Index overview")
def index_overview() -> Dict[str, Any]:
    """
    Return VN-Index daily close, 20-day MA, and trend.
    """
    return get_index_data()


@router.get("/foreign-flow", summary="Get foreign flow summary")
def foreign_flow() -> Dict[str, Any]:
    """
    Return aggregate foreign net buy/sell value and sentiment.
    """
    return get_foreign_flow()


@router.get("/margin-ban", summary="Get margin ban list")
def margin_ban() -> Dict[str, List[str]]:
    """
    Return the list of tickers that are margin-restricted on HOSE (scraped or from cache/config fallback).
    """
    banned = get_margin_banned_tickers()
    return {"tickers": sorted(banned)}


@router.get("/ohlcv/{ticker}", summary="Get OHLCV history for a ticker")
def ohlcv(
    ticker: str,
    days: int = Query(365, ge=1, le=3650, description="Number of days of history to fetch."),
) -> List[Dict[str, Any]]:
    """
    Return daily OHLCV history for a single ticker as a list of records.
    """
    df = get_ohlcv(ticker=ticker, days=days)
    if df.empty:
        # Surface as 404 so callers can distinguish from network issues.
        raise HTTPException(status_code=404, detail=f"No OHLCV data available for {ticker!r}.")
    # Convert DataFrame to list-of-dicts for JSON serialization.
    return df.to_dict(orient="records")


@router.get("/fundamentals/{ticker}", summary="Get basic fundamentals for a ticker")
def fundamentals(ticker: str) -> Dict[str, Optional[Any]]:
    """
    Return latest P/E ratio, sector, and EPS growth for a ticker.
    """
    return get_fundamentals(ticker=ticker)


@router.get("/news/{ticker}", summary="Get recent news for a ticker")
def news(
    ticker: str,
    days: int = Query(7, ge=1, le=90, description="How many recent days of news to include."),
) -> List[Dict[str, Any]]:
    """
    Return recent news headlines and broker notes for a ticker.
    """
    return get_news(ticker=ticker, days=days)


@router.get("/earnings/{ticker}", summary="Get upcoming earnings calendar for a ticker")
def earnings_calendar(ticker: str) -> Dict[str, Any]:
    """
    Return whether an earnings release is due soon for the ticker.
    """
    return get_earnings_calendar(ticker=ticker)


@router.get("/workflow", summary="Run full workflow and return each step result")
def workflow(
    ticker: Optional[str] = Query(None, description="Optional ticker; if set, step 3 returns OHLCV, fundamentals, news, earnings for this ticker."),
    ohlcv_days: int = Query(90, ge=1, le=3650, description="Days of OHLCV history when ticker is requested."),
    news_days: int = Query(7, ge=1, le=90, description="Days of news when ticker is requested."),
) -> Dict[str, Any]:
    """
    Execute the evaluator workflow steps in sequence and return the result of each step.

    - **Step 1 — Market gate**: VN-Index overview, foreign flow, and derived gate (abort, liquidity_stress).
    - **Step 2 — Margin banned**: List of margin-restricted tickers.
    - **Step 3 — Ticker data** (only when `ticker` is provided): OHLCV, fundamentals, news, earnings for that ticker.
    """
    return run_workflow(ticker=ticker, ohlcv_days=ohlcv_days, news_days=news_days)

