from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import yaml


@dataclass(frozen=True)
class StockSignalConfig:
    raw: Dict[str, Any]

    @property
    def weights(self) -> Dict[str, float]:
        weights = dict(self.raw.get("weights") or {})
        return {
            "sentiment": float(weights.get("sentiment", 0.30)),
            "flow": float(weights.get("flow", 0.25)),
            "event": float(weights.get("event", 0.25)),
            "macro": float(weights.get("macro", 0.20)),
        }

    @property
    def thresholds(self) -> Dict[str, float]:
        t = dict(self.raw.get("thresholds") or {})
        return {
            "strong_buy": float(t.get("strong_buy", 0.60)),
            "watch_buy": float(t.get("watch_buy", 0.30)),
            "neutral_low": float(t.get("neutral_low", -0.30)),
        }

    @property
    def sentiment_keywords(self) -> Dict[str, list[str]]:
        scoring = dict(self.raw.get("scoring") or {})
        sent = dict(scoring.get("sentiment") or {})
        pos = list(sent.get("positive_keywords") or [])
        neg = list(sent.get("negative_keywords") or [])
        return {"positive": [str(x) for x in pos], "negative": [str(x) for x in neg]}


def load_config(path: Optional[str | Path] = None) -> StockSignalConfig:
    """
    Load YAML config for the stock_signal module.

    Defaults to stock_signal/config.yaml.
    """
    if path is None:
        path = Path(__file__).with_name("config.yaml")
    else:
        path = Path(path)

    raw: Dict[str, Any] = {}
    if path.exists():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return StockSignalConfig(raw=raw)

