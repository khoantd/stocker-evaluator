from __future__ import annotations

from typing import Any, Dict, List

from fastapi.testclient import TestClient
from unittest.mock import patch

import pandas as pd
import pytest

from api.app.main import app
import vn_stock_evaluator.data.fetcher as fetcher_module
import api.app.workflow as workflow_module


client = TestClient(app)


def test_health_check() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_index_overview_uses_fetcher_result() -> None:
    payload: Dict[str, Any] = {
        "last_close": 1000.0,
        "ma_20": 990.0,
        "trend": "BULL",
        "date": "2024-01-01",
    }

    with patch("api.app.routers.stocks.get_index_data", return_value=payload):
        response = client.get("/api/index")

    assert response.status_code == 200
    assert response.json() == payload


def test_foreign_flow_uses_fetcher_result() -> None:
    payload: Dict[str, Any] = {
        "net_value_vnd": 1_000_000_000.0,
        "sentiment": "POSITIVE",
        "interbank_rate": 0.0,
    }

    with patch("api.app.routers.stocks.get_foreign_flow", return_value=payload):
        response = client.get("/api/foreign-flow")

    assert response.status_code == 200
    assert response.json() == payload


def test_ohlcv_success() -> None:
    df = pd.DataFrame(
        [
            {
                "date": pd.Timestamp("2024-01-01"),
                "open": 10.0,
                "high": 11.0,
                "low": 9.5,
                "close": 10.5,
                "volume": 1_000_000,
            },
            {
                "date": pd.Timestamp("2024-01-02"),
                "open": 10.5,
                "high": 11.5,
                "low": 10.0,
                "close": 11.0,
                "volume": 1_200_000,
            },
        ]
    )

    with patch("api.app.routers.stocks.get_ohlcv", return_value=df):
        response = client.get("/api/ohlcv/VCB?days=5")

    assert response.status_code == 200
    data: List[Dict[str, Any]] = response.json()
    assert len(data) == 2
    assert set(data[0].keys()) == {"date", "open", "high", "low", "close", "volume"}


def test_ohlcv_not_found_returns_404() -> None:
    empty_df = pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])

    with patch("api.app.routers.stocks.get_ohlcv", return_value=empty_df):
        response = client.get("/api/ohlcv/VCB?days=5")

    assert response.status_code == 404
    body = response.json()
    assert body["detail"].startswith("No OHLCV data available for")


def test_ohlcv_days_validation() -> None:
    response = client.get("/api/ohlcv/VCB?days=0")
    assert response.status_code == 422


def test_fundamentals_uses_fetcher_result() -> None:
    payload: Dict[str, Any] = {"pe_ratio": 12.3, "sector": "Banking", "eps_growth_yoy": 0.15}

    with patch("api.app.routers.stocks.get_fundamentals", return_value=payload):
        response = client.get("/api/fundamentals/VCB")

    assert response.status_code == 200
    assert response.json() == payload


def test_news_uses_fetcher_result() -> None:
    payload: List[Dict[str, Any]] = [
        {
            "title": "Broker upgrades VCB",
            "source": "SomeBroker",
            "date": "2024-01-01",
            "url": "https://example.com/news/1",
        }
    ]

    with patch("api.app.routers.stocks.get_news", return_value=payload):
        response = client.get("/api/news/VCB?days=7")

    assert response.status_code == 200
    assert response.json() == payload


def test_earnings_calendar_uses_fetcher_result() -> None:
    payload: Dict[str, Any] = {"upcoming_earnings": True, "expected_date": "2024-01-10"}

    with patch("api.app.routers.stocks.get_earnings_calendar", return_value=payload):
        response = client.get("/api/earnings/VCB")

    assert response.status_code == 200
    assert response.json() == payload


def test_workflow_returns_all_steps_without_ticker() -> None:
    workflow_result: Dict[str, Any] = {
        "step_1_market_gate": {
            "index_data": {"last_close": 1000.0, "ma_20": 990.0, "trend": "BULL", "date": "2024-01-01"},
            "foreign_flow": {"net_value_vnd": 1e9, "sentiment": "POSITIVE", "interbank_rate": 0.0},
            "market_gate": {"liquidity_stress": False, "abort": False},
        },
        "step_2_margin_banned": {"tickers": ["NVL", "HVN"]},
    }
    with patch("api.app.routers.stocks.run_workflow", return_value=workflow_result):
        response = client.get("/api/workflow")

    assert response.status_code == 200
    data = response.json()
    assert "step_1_market_gate" in data
    assert "step_2_margin_banned" in data
    assert data["step_1_market_gate"]["market_gate"]["abort"] is False
    assert set(data["step_2_margin_banned"]["tickers"]) == {"HVN", "NVL"}
    assert "step_3_ticker_data" not in data


def test_workflow_with_ticker_includes_step_3() -> None:
    workflow_result: Dict[str, Any] = {
        "step_1_market_gate": {
            "index_data": {"last_close": 1000.0, "ma_20": 990.0, "trend": "BULL", "date": "2024-01-01"},
            "foreign_flow": {"net_value_vnd": 0.0, "sentiment": "NEUTRAL", "interbank_rate": 0.0},
            "market_gate": {"liquidity_stress": False, "abort": False},
        },
        "step_2_margin_banned": {"tickers": []},
        "step_3_ticker_data": {
            "ticker": "VCB",
            "ohlcv": [{"date": "2024-01-01", "close": 90.0, "volume": 1e6}],
            "fundamentals": {"pe_ratio": 12.0, "sector": "Banking", "eps_growth_yoy": 0.1},
            "news": [],
            "earnings": {"upcoming_earnings": False, "expected_date": None},
        },
    }
    with patch("api.app.routers.stocks.run_workflow", return_value=workflow_result):
        response = client.get("/api/workflow?ticker=VCB")

    assert response.status_code == 200
    data = response.json()
    assert "step_3_ticker_data" in data
    assert data["step_3_ticker_data"]["ticker"] == "VCB"
    assert "ohlcv" in data["step_3_ticker_data"]
    assert "fundamentals" in data["step_3_ticker_data"]
    assert "news" in data["step_3_ticker_data"]
    assert "earnings" in data["step_3_ticker_data"]


# ---------------------------------------------------------------------------
# Section 16 tests — Market Gate & Workflow Robustness (v1.1)
# ---------------------------------------------------------------------------

# 16.1 / 16.2 — get_index_data() data_quality flag

def test_get_index_data_fallback_when_vnstock_unavailable() -> None:
    with patch.object(fetcher_module, "Vnstock", None):
        result = fetcher_module.get_index_data()
    assert result["data_quality"] == "fallback"
    assert result["last_close"] == 0.0
    assert result["trend"] == "BEAR"


def test_get_index_data_fallback_when_history_empty() -> None:
    mock_stock = _make_mock_stock(empty=True)
    with patch.object(fetcher_module, "Vnstock", lambda: mock_stock):
        result = fetcher_module.get_index_data()
    assert result["data_quality"] == "fallback"


def test_get_index_data_ok_on_success() -> None:
    import datetime as dt
    import numpy as np

    dates = pd.date_range("2024-01-01", periods=25, freq="D")
    df = pd.DataFrame(
        {
            "time": dates,
            "close": np.linspace(100, 125, 25),
            "open": np.linspace(99, 124, 25),
            "high": np.linspace(101, 126, 25),
            "low": np.linspace(98, 123, 25),
            "volume": [1_000_000] * 25,
        }
    )
    mock_stock = _make_mock_stock(df=df)
    with patch.object(fetcher_module, "Vnstock", lambda: mock_stock):
        result = fetcher_module.get_index_data()
    assert result["data_quality"] == "ok"
    assert result["last_close"] > 0


# 16.1 / 16.2 — get_foreign_flow() data_quality flag and NEUTRAL sentiment

def test_get_foreign_flow_fallback_when_trading_unavailable() -> None:
    with patch.object(fetcher_module, "Trading", None):
        result = fetcher_module.get_foreign_flow()
    assert result["data_quality"] == "fallback"
    assert result["net_value_vnd"] == 0.0


def test_get_foreign_flow_fallback_when_df_empty() -> None:
    mock_trading = _make_mock_trading(empty=True)
    with patch.object(fetcher_module, "Trading", lambda **kw: mock_trading):
        result = fetcher_module.get_foreign_flow()
    assert result["data_quality"] == "fallback"


def test_get_foreign_flow_ok_positive_sentiment() -> None:
    df = pd.DataFrame({"foreignBuyValue": [500.0], "foreignSellValue": [200.0]})
    mock_trading = _make_mock_trading(df=df)
    with patch.object(fetcher_module, "Trading", lambda **kw: mock_trading):
        result = fetcher_module.get_foreign_flow()
    assert result["data_quality"] == "ok"
    assert result["sentiment"] == "POSITIVE"
    assert result["net_value_vnd"] == 300.0


def test_get_foreign_flow_ok_negative_sentiment() -> None:
    df = pd.DataFrame({"foreignBuyValue": [100.0], "foreignSellValue": [400.0]})
    mock_trading = _make_mock_trading(df=df)
    with patch.object(fetcher_module, "Trading", lambda **kw: mock_trading):
        result = fetcher_module.get_foreign_flow()
    assert result["data_quality"] == "ok"
    assert result["sentiment"] == "NEGATIVE"


def test_get_foreign_flow_neutral_when_net_zero() -> None:
    df = pd.DataFrame({"foreignBuyValue": [300.0], "foreignSellValue": [300.0]})
    mock_trading = _make_mock_trading(df=df)
    with patch.object(fetcher_module, "Trading", lambda **kw: mock_trading):
        result = fetcher_module.get_foreign_flow()
    assert result["data_quality"] == "ok"
    assert result["sentiment"] == "NEUTRAL"
    assert result["net_value_vnd"] == 0.0


# 16.3 — Market gate abort uses data_quality

def test_abort_true_when_both_ok_and_bear_negative() -> None:
    index_ok = {"last_close": 1000.0, "ma_20": 1100.0, "trend": "BEAR", "date": "2024-01-01", "data_quality": "ok"}
    flow_neg = {"net_value_vnd": -1e9, "sentiment": "NEGATIVE", "interbank_rate": 0.0, "data_quality": "ok"}
    with patch("api.app.workflow.get_index_data", return_value=index_ok), \
         patch("api.app.workflow.get_foreign_flow", return_value=flow_neg), \
         patch("api.app.workflow.get_margin_banned_tickers", return_value=set()):
        result = workflow_module.run_workflow()
    assert result["step_1_market_gate"]["market_gate"]["abort"] is True


def test_abort_false_when_index_fallback() -> None:
    index_fb = {"last_close": 0.0, "ma_20": 0.0, "trend": "BEAR", "date": "2024-01-01", "data_quality": "fallback"}
    flow_neg = {"net_value_vnd": -1e9, "sentiment": "NEGATIVE", "interbank_rate": 0.0, "data_quality": "ok"}
    with patch("api.app.workflow.get_index_data", return_value=index_fb), \
         patch("api.app.workflow.get_foreign_flow", return_value=flow_neg), \
         patch("api.app.workflow.get_margin_banned_tickers", return_value=set()):
        result = workflow_module.run_workflow()
    assert result["step_1_market_gate"]["market_gate"]["abort"] is False


def test_abort_false_when_flow_fallback() -> None:
    index_ok = {"last_close": 1000.0, "ma_20": 1100.0, "trend": "BEAR", "date": "2024-01-01", "data_quality": "ok"}
    flow_fb = {"net_value_vnd": 0.0, "sentiment": "NEGATIVE", "interbank_rate": 0.0, "data_quality": "fallback"}
    with patch("api.app.workflow.get_index_data", return_value=index_ok), \
         patch("api.app.workflow.get_foreign_flow", return_value=flow_fb), \
         patch("api.app.workflow.get_margin_banned_tickers", return_value=set()):
        result = workflow_module.run_workflow()
    assert result["step_1_market_gate"]["market_gate"]["abort"] is False


def test_abort_false_when_both_fallback() -> None:
    index_fb = {"last_close": 0.0, "ma_20": 0.0, "trend": "BEAR", "date": "2024-01-01", "data_quality": "fallback"}
    flow_fb = {"net_value_vnd": 0.0, "sentiment": "NEGATIVE", "interbank_rate": 0.0, "data_quality": "fallback"}
    with patch("api.app.workflow.get_index_data", return_value=index_fb), \
         patch("api.app.workflow.get_foreign_flow", return_value=flow_fb), \
         patch("api.app.workflow.get_margin_banned_tickers", return_value=set()):
        result = workflow_module.run_workflow()
    assert result["step_1_market_gate"]["market_gate"]["abort"] is False


# 16.4 — Step 3 data_available flag

def _make_step3_mocks(*, ohlcv_empty: bool, fundamentals: Dict[str, Any]) -> None:
    """Context-manager helper is inline in each test for clarity."""


def test_step3_data_available_true_when_ohlcv_present() -> None:
    df = pd.DataFrame([{"date": "2024-01-01", "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5, "volume": 1e6}])
    with patch("api.app.workflow.get_index_data", return_value=_ok_index()), \
         patch("api.app.workflow.get_foreign_flow", return_value=_ok_flow()), \
         patch("api.app.workflow.get_margin_banned_tickers", return_value=set()), \
         patch("api.app.workflow.get_ohlcv", return_value=df), \
         patch("api.app.workflow.get_fundamentals", return_value={"pe_ratio": None, "sector": None, "eps_growth_yoy": None}), \
         patch("api.app.workflow.get_news", return_value=[]), \
         patch("api.app.workflow.get_earnings_calendar", return_value={"upcoming_earnings": False, "expected_date": None}):
        result = workflow_module.run_workflow(ticker="VCB")
    assert result["step_3_ticker_data"]["data_available"] is True


def test_step3_data_available_true_when_fundamentals_present() -> None:
    empty_df = pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
    with patch("api.app.workflow.get_index_data", return_value=_ok_index()), \
         patch("api.app.workflow.get_foreign_flow", return_value=_ok_flow()), \
         patch("api.app.workflow.get_margin_banned_tickers", return_value=set()), \
         patch("api.app.workflow.get_ohlcv", return_value=empty_df), \
         patch("api.app.workflow.get_fundamentals", return_value={"pe_ratio": 12.0, "sector": None, "eps_growth_yoy": None}), \
         patch("api.app.workflow.get_news", return_value=[]), \
         patch("api.app.workflow.get_earnings_calendar", return_value={"upcoming_earnings": False, "expected_date": None}):
        result = workflow_module.run_workflow(ticker="VCB")
    assert result["step_3_ticker_data"]["data_available"] is True


def test_step3_data_available_false_when_all_missing() -> None:
    empty_df = pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
    with patch("api.app.workflow.get_index_data", return_value=_ok_index()), \
         patch("api.app.workflow.get_foreign_flow", return_value=_ok_flow()), \
         patch("api.app.workflow.get_margin_banned_tickers", return_value=set()), \
         patch("api.app.workflow.get_ohlcv", return_value=empty_df), \
         patch("api.app.workflow.get_fundamentals", return_value={"pe_ratio": None, "sector": None, "eps_growth_yoy": None}), \
         patch("api.app.workflow.get_news", return_value=[]), \
         patch("api.app.workflow.get_earnings_calendar", return_value={"upcoming_earnings": False, "expected_date": None}):
        result = workflow_module.run_workflow(ticker="VCB")
    assert result["step_3_ticker_data"]["data_available"] is False


# 16.5 — SKIP_TICKER_DATA_WHEN_ABORT

def test_step3_skipped_when_abort_and_flag_true() -> None:
    index_ok = {"last_close": 1000.0, "ma_20": 1100.0, "trend": "BEAR", "date": "2024-01-01", "data_quality": "ok"}
    flow_neg = {"net_value_vnd": -1e9, "sentiment": "NEGATIVE", "interbank_rate": 0.0, "data_quality": "ok"}
    with patch("api.app.workflow.get_index_data", return_value=index_ok), \
         patch("api.app.workflow.get_foreign_flow", return_value=flow_neg), \
         patch("api.app.workflow.get_margin_banned_tickers", return_value=set()), \
         patch.object(workflow_module, "SKIP_TICKER_DATA_WHEN_ABORT", True):
        result = workflow_module.run_workflow(ticker="VCB")
    assert "step_3_ticker_data" not in result


def test_step3_not_skipped_when_abort_and_flag_false() -> None:
    index_ok = {"last_close": 1000.0, "ma_20": 1100.0, "trend": "BEAR", "date": "2024-01-01", "data_quality": "ok"}
    flow_neg = {"net_value_vnd": -1e9, "sentiment": "NEGATIVE", "interbank_rate": 0.0, "data_quality": "ok"}
    empty_df = pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
    with patch("api.app.workflow.get_index_data", return_value=index_ok), \
         patch("api.app.workflow.get_foreign_flow", return_value=flow_neg), \
         patch("api.app.workflow.get_margin_banned_tickers", return_value=set()), \
         patch("api.app.workflow.get_ohlcv", return_value=empty_df), \
         patch("api.app.workflow.get_fundamentals", return_value={"pe_ratio": None, "sector": None, "eps_growth_yoy": None}), \
         patch("api.app.workflow.get_news", return_value=[]), \
         patch("api.app.workflow.get_earnings_calendar", return_value={"upcoming_earnings": False, "expected_date": None}), \
         patch.object(workflow_module, "SKIP_TICKER_DATA_WHEN_ABORT", False):
        result = workflow_module.run_workflow(ticker="VCB")
    assert "step_3_ticker_data" in result


# ---------------------------------------------------------------------------
# Helpers for section 16 tests
# ---------------------------------------------------------------------------

def _ok_index() -> Dict[str, Any]:
    return {"last_close": 1200.0, "ma_20": 1100.0, "trend": "BULL", "date": "2024-01-01", "data_quality": "ok"}


def _ok_flow() -> Dict[str, Any]:
    return {"net_value_vnd": 1e9, "sentiment": "POSITIVE", "interbank_rate": 0.0, "data_quality": "ok"}


class _MockQuote:
    def __init__(self, df: pd.DataFrame) -> None:
        self._df = df

    def history(self, **kwargs: Any) -> pd.DataFrame:
        return self._df


class _MockStockObj:
    def __init__(self, df: pd.DataFrame) -> None:
        self.quote = _MockQuote(df)

    def stock(self, **kwargs: Any) -> "_MockStockObj":
        return self


def _make_mock_stock(*, empty: bool = False, df: pd.DataFrame | None = None) -> Any:
    if empty:
        frame = pd.DataFrame()
    elif df is not None:
        frame = df
    else:
        frame = pd.DataFrame()

    class _VnstockFactory:
        def stock(self, **kwargs: Any) -> "_MockStockObj":
            return _MockStockObj(frame)

    return _VnstockFactory()


class _MockPriceBoard:
    def __init__(self, df: pd.DataFrame | None) -> None:
        self._df = df

    def price_board(self) -> pd.DataFrame | None:
        return self._df


def _make_mock_trading(*, empty: bool = False, df: pd.DataFrame | None = None) -> Any:
    if empty:
        frame: pd.DataFrame | None = pd.DataFrame()
    else:
        frame = df
    return _MockPriceBoard(frame)

