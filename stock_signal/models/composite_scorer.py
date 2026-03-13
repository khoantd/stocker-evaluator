from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional

from stock_signal.config import StockSignalConfig, load_config


@dataclass(frozen=True)
class CompositeScore:
    final_score: float
    signal: str  # STRONG_BUY / WATCH_BUY / NEUTRAL / SELL_AVOID
    breakdown: Dict[str, Any]


def _clamp(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def compute_composite_score(
    *,
    sentiment_score: float,
    flow_score: float,
    event_score: float,
    macro_score: float,
    config: Optional[StockSignalConfig] = None,
) -> CompositeScore:
    """
    Implements the scoring formula from the design doc:
      Final Score =
        0.30 × Sentiment
      + 0.25 × Flow
      + 0.25 × Event
      + 0.20 × Macro
    """
    cfg = config or load_config()
    w = cfg.weights

    s = _clamp(float(sentiment_score))
    f = _clamp(float(flow_score))
    e = _clamp(float(event_score))
    m = _clamp(float(macro_score))

    final = (w["sentiment"] * s) + (w["flow"] * f) + (w["event"] * e) + (w["macro"] * m)
    final = _clamp(final)

    t = cfg.thresholds
    if final >= t["strong_buy"]:
        signal = "STRONG_BUY"
    elif final >= t["watch_buy"]:
        signal = "WATCH_BUY"
    elif final <= t["neutral_low"]:
        signal = "SELL_AVOID"
    else:
        signal = "NEUTRAL"

    return CompositeScore(
        final_score=round(final, 4),
        signal=signal,
        breakdown={
            "weights": w,
            "inputs": {
                "sentiment": s,
                "flow": f,
                "event": e,
                "macro": m,
            },
        },
    )

