from __future__ import annotations

"""
Lightweight Streamlit dashboard for the stock_signal pipeline.

This module is intentionally small and only imported when you run the
Streamlit app, to avoid forcing Streamlit into all environments by default.

Usage (from project root):

    streamlit run stock_signal/outputs/streamlit_app.py
"""

from typing import List, Optional, Dict, Any
from pathlib import Path
import sys

import streamlit as st

# Ensure project root is on sys.path when run via "streamlit run path/to/streamlit_app.py"
try:
    from stock_signal.scheduler import RunResult, run_once
except ModuleNotFoundError:  # pragma: no cover - environment-specific
    project_root = Path(__file__).resolve().parents[2]
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    from stock_signal.scheduler import RunResult, run_once

try:
    # Optional data source integration from vn_stock_evaluator.
    from vn_stock_evaluator.data.fetcher import get_news  # type: ignore
except Exception:  # pragma: no cover - optional integration
    get_news = None  # type: ignore


def _build_text_from_news(tickers: List[str], days: int = 7) -> tuple[Optional[str], List[Dict[str, Any]]]:
    """
    Fetch recent news for the given tickers and turn them into a single
    text blob for the sentiment engine.
    """
    if not tickers:
        return None, []
    if get_news is None:
        return None, []

    all_items: List[Dict[str, Any]] = []
    for t in tickers:
        try:
            items = get_news(t, days=days)
        except Exception:
            items = []
        for it in items or []:
            title = str(it.get("title") or "").strip()
            if not title:
                continue
            all_items.append(
                {
                    "ticker": t,
                    "title": title,
                    "source": str(it.get("source") or "").strip(),
                }
            )

    if not all_items:
        return None, []

    # Simple heuristic: join titles; the sentiment engine is keyword-based.
    lines = [f"[{it['ticker']}] {it['title']}" for it in all_items]
    return "\n".join(lines), all_items


def _render_header() -> None:
    st.set_page_config(
        page_title="Stock Signal Demo",
        page_icon="📈",
        layout="wide",
    )
    st.title("Stock Signal – Composite Score Demo")
    st.caption(
        "Rule-based sentiment + foreign flow + event/macro placeholders. "
        "This is a thin UI over the existing `run_once` pipeline."
    )


def _render_input_form() -> RunResult | None:
    with st.form("signal_input"):
        col_left, col_right = st.columns([2, 1])

        with col_left:
            mode = st.radio(
                "Text source",
                options=["Manual input", "Auto from latest news"],
                index=0,
                horizontal=True,
            )
            text = st.text_area(
                "News / social text"
                + (" (ignored in auto mode)" if mode == "Auto from latest news" else ""),
                placeholder=(
                    "Nhập tin tức, nhận định thị trường, khuyến nghị cổ phiếu..."
                    " (hoặc chọn 'Auto from latest news' để dùng tin tức gần đây)"
                ),
                height=180,
            )

        with col_right:
            st.markdown("**Scenario scores**")
            event_score = st.slider(
                "Event score",
                min_value=-1.0,
                max_value=1.0,
                value=0.0,
                step=0.1,
                help="Manual placeholder score for specific events (KQKD, M&A, ...).",
            )
            macro_score = st.slider(
                "Macro score",
                min_value=-1.0,
                max_value=1.0,
                value=0.0,
                step=0.1,
                help="Manual placeholder score for macro environment.",
            )

            tickers_raw = st.text_input(
                "Tickers (optional, comma‑separated)",
                placeholder="VD: FPT, VHM, VCB",
            )

        submitted = st.form_submit_button("Compute signal", type="primary")

        if not submitted:
            return None

        tickers: List[str] = []
        if tickers_raw:
            tickers = [t.strip().upper() for t in tickers_raw.split(",") if t.strip()]

        if mode == "Auto from latest news":
            if not tickers:
                st.warning("Vui lòng nhập ít nhất 1 mã cổ phiếu khi chọn chế độ tự động.")
                return None
            if get_news is None:
                st.error(
                    "Không thể lấy tin tự động vì thiếu module `vn_stock_evaluator`. "
                    "Vui lòng cài đặt / cấu hình trước."
                )
                return None
            with st.spinner("Đang lấy tin tức và tính toán tín hiệu..."):
                news_text, news_items = _build_text_from_news(tickers)
                if not news_text:
                    st.warning("Không tìm thấy tin tức gần đây cho các mã đã nhập.")
                    return None
                result = run_once(
                    text=news_text,
                    event_score=event_score,
                    macro_score=macro_score,
                )
            st.success("Đã tính xong tín hiệu (dựa trên tin tức gần đây).")
            if news_items:
                with st.expander("Tin tức đã dùng để tính tín hiệu"):
                    for item in news_items:
                        line = f"[{item['ticker']}] {item['title']}"
                        if item.get("source"):
                            line += f" — {item['source']}"
                        st.write(line)
            return result

        text = (text or "").strip()
        if not text:
            st.warning("Vui lòng nhập nội dung tin tức / nhận định trước khi tính điểm.")
            return None

        with st.spinner("Đang tính toán tín hiệu..."):
            result = run_once(
                text=text,
                event_score=event_score,
                macro_score=macro_score,
            )

        st.success("Đã tính xong tín hiệu.")
        return result


def _render_result(result: RunResult) -> None:
    comp = result.composite
    artifacts = result.artifacts

    col_main, col_side = st.columns([2, 1])

    with col_main:
        st.subheader("Composite signal")
        col_score, col_signal = st.columns(2)
        with col_score:
            st.metric("Final score", f"{comp.final_score:.3f}")
        with col_signal:
            st.metric("Signal", comp.signal)

        st.markdown("**Breakdown**")
        st.json(comp.breakdown)

    with col_side:
        st.subheader("Inputs snapshot")
        sentiment = artifacts.get("sentiment", {})
        flow = artifacts.get("flow", {})

        st.markdown("**Sentiment**")
        st.write(
            f"Score: {sentiment.get('score', 0.0):.3f}  "
            f"Label: {sentiment.get('label', 'N/A')}  "
            f"Method: {sentiment.get('method', 'N/A')}"
        )

        st.markdown("**Foreign flow**")
        st.write(
            f"Score: {flow.get('score', 0.0):.3f}  "
            f"Label: {flow.get('label', 'N/A')}  "
            f"Method: {flow.get('method', 'N/A')}"
        )

        if flow.get("raw"):
            with st.expander("Raw flow data"):
                st.json(flow["raw"])


def main() -> None:
    _render_header()
    result = _render_input_form()
    if result is not None:
        _render_result(result)


if __name__ == "__main__":
    main()

