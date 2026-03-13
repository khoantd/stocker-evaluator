from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional

import logging


@dataclass(frozen=True)
class FlowSignal:
    score: float  # [-1, 1]
    label: str  # POSITIVE / NEUTRAL / NEGATIVE
    raw: Dict[str, Any]
    method: str


def _as_float(x: Any) -> Optional[float]:
    try:
        if x is None:
            return None
        return float(x)
    except (TypeError, ValueError):
        return None


def analyze_foreign_flow(raw_flow: Dict[str, Any]) -> FlowSignal:
    """
    Convert a raw foreign-flow summary into a normalized signal.

    Accepts either:
    - {"net_value": <number>} or {"net_value_vnd": <number>} (preferred)
    - vn_stock_evaluator.get_foreign_flow()-like dicts with sentiment.
    """
    logger = logging.getLogger(__name__)

    # 1) Try numeric net value in several common keys.
    net = _as_float(raw_flow.get("net_value"))
    if net is None:
        net = _as_float(raw_flow.get("net_value_vnd"))
    if net is None:
        # vn_stock_evaluator shape: might have "net_buy_value" or nested fields
        net = _as_float(raw_flow.get("net_buy_value")) or _as_float(raw_flow.get("net"))

    if net is not None:
        if net > 0:
            signal = FlowSignal(score=0.5, label="POSITIVE", raw=raw_flow, method="HEURISTIC_NUMERIC")
        elif net < 0:
            signal = FlowSignal(score=-0.5, label="NEGATIVE", raw=raw_flow, method="HEURISTIC_NUMERIC")
        else:
            signal = FlowSignal(score=0.0, label="NEUTRAL", raw=raw_flow, method="HEURISTIC_NUMERIC")
        logger.debug(
            "analyze_foreign_flow: using numeric net value",
            extra={"net_value": net, "label": signal.label},
        )
        return signal

    # 2) Fallback: use textual sentiment when available.
    sentiment = str(raw_flow.get("sentiment") or "").upper()
    if sentiment in {"POSITIVE", "NEGATIVE", "NEUTRAL"}:
        if sentiment == "POSITIVE":
            score = 0.5
        elif sentiment == "NEGATIVE":
            score = -0.5
        else:
            score = 0.0
        signal = FlowSignal(score=score, label=sentiment, raw=raw_flow, method="HEURISTIC_SENTIMENT")
        logger.debug(
            "analyze_foreign_flow: using textual sentiment",
            extra={"sentiment": sentiment, "score": score},
        )
        return signal

    logger.debug(
        "analyze_foreign_flow: missing usable net value or sentiment",
        extra={"keys": list(raw_flow.keys())},
    )
    return FlowSignal(score=0.0, label="NEUTRAL", raw=raw_flow, method="MISSING")


def fetch_and_analyze_foreign_flow() -> FlowSignal:
    """
    Optional integration: reuse vn_stock_evaluator if present.
    This keeps stock_signal independent while benefiting from existing fetchers.
    """
    try:
        from vn_stock_evaluator.data.fetcher import get_foreign_flow  # type: ignore

        raw = get_foreign_flow()
        return analyze_foreign_flow(raw)
    except Exception:  # noqa: BLE001
        return FlowSignal(score=0.0, label="NEUTRAL", raw={}, method="UNAVAILABLE")

