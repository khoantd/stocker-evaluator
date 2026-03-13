from __future__ import annotations

"""
Small helper script to inspect raw vnstock data for a given ticker.

Usage (from repo root):

    python -m vn_stock_evaluator.debug_vnstock_ticker VCB

or:

    python vn_stock_evaluator/debug_vnstock_ticker.py VCB
"""

import sys
from typing import Any

import pandas as pd

from vn_stock_evaluator.config import VNSTOCK_SOURCE
from vn_stock_evaluator.data.fetcher import (
    Vnstock,
    get_earnings_calendar,
    get_fundamentals,
    get_news,
)


def _print_header(title: str) -> None:
    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


def inspect_ticker(ticker: str) -> None:
    print(f"Inspecting vnstock data for ticker={ticker}, source={VNSTOCK_SOURCE}")

    if Vnstock is None:
        _print_header("Vnstock not available")
        print("The vnstock library could not be imported in this environment.")
        return

    stock = Vnstock().stock(symbol=ticker, source=VNSTOCK_SOURCE)

    # --- Raw finance ratios ---
    _print_header("Raw finance.ratio()")
    try:
        ratios = stock.finance.ratio(period="year", lang="en", dropna=True)
        if ratios is None or ratios.empty:
            print("ratios: <empty>")
        else:
            print("ratios columns:", list(ratios.columns))
            print("tail(5):")
            print(ratios.tail(5))
    except Exception as exc:  # noqa: BLE001
        print(f"Error fetching finance.ratio: {exc}")

    # --- Raw company profile / overview ---
    _print_header("Raw company.profile() / overview()")
    company_raw: Any = None
    try:
        company_raw = stock.company.profile()
        print("company.profile() type:", type(company_raw))
        if isinstance(company_raw, dict):
            print("keys:", list(company_raw.keys()))
        print("company.profile() value:", company_raw)
    except Exception as exc:  # noqa: BLE001
        print(f"Error fetching company.profile(): {exc}")
        try:
            company_raw = stock.company.overview()
            print("company.overview() type:", type(company_raw))
            if isinstance(company_raw, dict):
                print("keys:", list(company_raw.keys()))
            print("company.overview() value:", company_raw)
        except Exception as exc2:  # noqa: BLE001
            print(f"Error fetching company.overview(): {exc2}")

    # --- Raw news ---
    _print_header("Raw company.news() (no date filtering)")
    try:
        news_df = stock.company.news()
        if news_df is None or news_df.empty:
            print("news: <empty>")
        else:
            print("news columns:", list(news_df.columns))
            print("head(5):")
            print(news_df.head(5))
    except Exception as exc:  # noqa: BLE001
        print(f"Error fetching company.news(): {exc}")

    # --- Raw events ---
    _print_header("Raw company.events()")
    try:
        events_df = stock.company.events()
        if events_df is None or events_df.empty:
            print("events: <empty>")
        else:
            print("events columns:", list(events_df.columns))
            print("head(10):")
            # Limit width for readability
            with pd.option_context("display.max_columns", None, "display.width", 200):
                print(events_df.head(10))
    except Exception as exc:  # noqa: BLE001
        print(f"Error fetching company.events(): {exc}")

    # --- What the fetcher currently computes ---
    _print_header("fetcher.get_fundamentals()")
    try:
        print(get_fundamentals(ticker=ticker))
    except Exception as exc:  # noqa: BLE001
        print(f"Error in get_fundamentals: {exc}")

    _print_header("fetcher.get_news() (default 7 days)")
    try:
        news = get_news(ticker=ticker, days=7)
        print(f"{len(news)} items")
        for item in news[:5]:
            print(item)
    except Exception as exc:  # noqa: BLE001
        print(f"Error in get_news: {exc}")

    _print_header("fetcher.get_earnings_calendar() (next 5 days)")
    try:
        print(get_earnings_calendar(ticker=ticker))
    except Exception as exc:  # noqa: BLE001
        print(f"Error in get_earnings_calendar: {exc}")


def main(argv: list[str]) -> None:
    if len(argv) >= 2:
        ticker = argv[1].upper()
    else:
        ticker = "VCB"
    inspect_ticker(ticker)


if __name__ == "__main__":
    main(sys.argv)

