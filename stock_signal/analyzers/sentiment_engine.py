from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from stock_signal.config import StockSignalConfig, load_config
from stock_signal.processors.text_cleaning import normalize_vietnamese


@dataclass(frozen=True)
class SentimentResult:
    score: float  # [-1, 1]
    label: str  # POSITIVE / NEUTRAL / NEGATIVE
    method: str  # RULE_BASED (default)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def score_text_rule_based(
    text: str,
    *,
    positive_keywords: Iterable[str],
    negative_keywords: Iterable[str],
) -> SentimentResult:
    """
    Dependency-free keyword sentiment (Vietnamese/English mixed).
    """
    t = normalize_vietnamese(text).lower()
    pos_hits = sum(1 for kw in positive_keywords if str(kw).lower() in t)
    neg_hits = sum(1 for kw in negative_keywords if str(kw).lower() in t)

    raw = 0.0
    if pos_hits or neg_hits:
        raw = (pos_hits - neg_hits) / float(pos_hits + neg_hits)
    score = _clamp(raw, -1.0, 1.0)

    if score >= 0.2:
        label = "POSITIVE"
    elif score <= -0.2:
        label = "NEGATIVE"
    else:
        label = "NEUTRAL"

    return SentimentResult(score=score, label=label, method="RULE_BASED")


def score_text(text: str, config: Optional[StockSignalConfig] = None) -> SentimentResult:
    """
    Default entrypoint.

    In this scaffold, we keep the default method stable and dependency-free.
    Transformer/LLM-based scoring can be added later without breaking callers.
    """
    cfg = config or load_config()
    kws = cfg.sentiment_keywords
    return score_text_rule_based(
        text,
        positive_keywords=kws["positive"],
        negative_keywords=kws["negative"],
    )

