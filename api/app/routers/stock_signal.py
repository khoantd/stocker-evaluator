from __future__ import annotations

from typing import Any, Dict, List, Optional

import logging
from fastapi import APIRouter
from pydantic import BaseModel, Field

from stock_signal.scheduler import run_once


logger = logging.getLogger(__name__)
router = APIRouter(tags=["stock-signal"])


class StockSignalRequest(BaseModel):
    text: str = Field(..., min_length=1, description="News/social text to score.")
    event_score: float = Field(
        0.0,
        ge=-1.0,
        le=1.0,
        description="Placeholder event score in [-1, 1].",
    )
    macro_score: float = Field(
        0.0,
        ge=-1.0,
        le=1.0,
        description="Placeholder macro score in [-1, 1].",
    )
    tickers: List[str] = Field(
        default_factory=list,
        description="Optional list of tickers related to this text. If empty, scoring is text-level only.",
    )


class StockSignalResponse(BaseModel):
    final_score: float
    signal: str
    breakdown: Dict[str, Any]
    artifacts: Dict[str, Any]
    tickers: Dict[str, Dict[str, Any]] = Field(
        default_factory=dict,
        description="Per-ticker view of the same composite signal (mirrored for now).",
    )


@router.post("/stock-signal/score", summary="Compute non-technical composite stock signal")
def score_stock_signal(payload: StockSignalRequest) -> StockSignalResponse:
    """
    Compute composite score and signal using the stock_signal module.

    This endpoint is safe by default: it uses rule-based sentiment and optional
    integration with vn_stock_evaluator foreign flow (falls back to neutral).
    """
    logger.info(
        "score_stock_signal: request received",
        extra={
            "text_len": len(payload.text or ""),
            "text_preview": (payload.text or "")[:80],
            "event_score": payload.event_score,
            "macro_score": payload.macro_score,
            "tickers_count": len(payload.tickers),
        },
    )
    result = run_once(
        text=payload.text,
        event_score=payload.event_score,
        macro_score=payload.macro_score,
    )
    comp = result.composite

    # For now, mirror the same composite result for each ticker, so the API
    # supports per-ticker consumers without changing the scoring model.
    per_ticker: Dict[str, Dict[str, Any]] = {}
    for t in payload.tickers:
        key = t.upper()
        per_ticker[key] = {
            "final_score": comp.final_score,
            "signal": comp.signal,
        }

    logger.info(
        "score_stock_signal: response ready",
        extra={
            "final_score": comp.final_score,
            "signal": comp.signal,
            "tickers_count": len(per_ticker),
        },
    )

    return StockSignalResponse(
        final_score=comp.final_score,
        signal=comp.signal,
        breakdown=comp.breakdown,
        artifacts=result.artifacts,
        tickers=per_ticker,
    )

