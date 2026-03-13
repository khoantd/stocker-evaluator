from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

from stock_signal.analyzers.flow_analyzer import fetch_and_analyze_foreign_flow
from stock_signal.analyzers.sentiment_engine import score_text
from stock_signal.models.composite_scorer import CompositeScore, compute_composite_score


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunResult:
    composite: CompositeScore
    artifacts: Dict[str, Any]


def run_once(
    *,
    text: str,
    event_score: float = 0.0,
    macro_score: float = 0.0,
) -> RunResult:
    """
    Minimal runnable pipeline for the scaffold:
    - Sentiment from provided text (news/social snippet)
    - Flow from vn_stock_evaluator (if available) else neutral
    - Event/macro are caller-provided placeholders for now
    """
    logger.info(
        "run_once: start",
        extra={
            "text_len": len(text or ""),
            "text_preview": (text or "")[:80],
            "event_score": event_score,
            "macro_score": macro_score,
        },
    )

    sent = score_text(text)
    logger.debug(
        "run_once: sentiment scored",
        extra={"score": sent.score, "label": sent.label, "method": sent.method},
    )

    flow = fetch_and_analyze_foreign_flow()
    logger.debug(
        "run_once: flow analyzed",
        extra={"score": flow.score, "label": flow.label, "method": flow.method},
    )
    comp = compute_composite_score(
        sentiment_score=sent.score,
        flow_score=flow.score,
        event_score=event_score,
        macro_score=macro_score,
    )
    logger.info(
        "run_once: completed",
        extra={
            "final_score": comp.final_score,
            "signal": comp.signal,
            "sentiment_score": sent.score,
            "flow_score": flow.score,
        },
    )
    return RunResult(
        composite=comp,
        artifacts={
            "sentiment": {"score": sent.score, "label": sent.label, "method": sent.method},
            "flow": {"score": flow.score, "label": flow.label, "method": flow.method, "raw": flow.raw},
        },
    )


def configure_jobs() -> None:
    """
    Wire periodic jobs here. Kept empty by default to avoid background tasks
    unexpectedly running in environments that only want the library.
    """
    # Example:
    # schedule.every(60).minutes.do(lambda: logger.info("tick"))
    return None


def run_forever(*, poll_interval_s: float = 1.0) -> None:
    try:
        import schedule  # type: ignore
    except ModuleNotFoundError as e:
        raise RuntimeError(
            "Missing optional dependency 'schedule'. "
            "Install it (e.g. pip install schedule) to use run_forever()."
        ) from e

    configure_jobs()
    logger.info("stock_signal scheduler started.")
    while True:
        schedule.run_pending()
        time.sleep(poll_interval_s)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # Quick smoke: keep it deterministic and side-effect-free.
    result = run_once(text="Khuyến nghị mua FPT nhờ lợi nhuận tăng mạnh.")
    logger.info("Composite score: %s", result.composite)

