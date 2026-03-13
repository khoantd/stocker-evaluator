from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Set

import requests
from bs4 import BeautifulSoup  # type: ignore

from vn_stock_evaluator.config import MARGIN_BANNED_Q1_2026

logger = logging.getLogger(__name__)

CACHE_PATH = Path(__file__).resolve().parent / "margin_ban_cache.json"


def _load_cache() -> Set[str]:
    if not CACHE_PATH.exists():
        return set()
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        return set(data.get("banned", []))
    except Exception:  # pragma: no cover - cache errors are non-critical
        logger.warning("Failed to load margin ban cache; falling back to manual list.")
        return set()


def _save_cache(banned: Set[str]) -> None:
    try:
        CACHE_PATH.write_text(
            json.dumps(
                {
                    "banned": sorted(banned),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception:  # pragma: no cover - non-critical
        logger.warning("Failed to write margin ban cache.")


def _scrape_hose_margin_list() -> Set[str]:
    """
    Best-effort scraper for HOSE margin-restricted list.

    The exact HTML/PDF structure may evolve, so this implementation
    is deliberately defensive and falls back to the manual config list
    if anything unexpected happens.
    """
    url = "https://www.hsx.vn/en/giao-dich-ky-quy"
    try:
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
    except Exception as exc:  # pragma: no cover - network dependent
        logger.warning("Failed to fetch HOSE margin list page: %s", exc)
        return set()

    try:
        soup = BeautifulSoup(resp.text, "lxml")
        table = soup.find("table")
        if not table:
            return set()

        banned: Set[str] = set()
        for row in table.find_all("tr"):
            cols = [c.get_text(strip=True) for c in row.find_all("td")]
            if not cols:
                continue
            # Heuristic: first column often contains ticker.
            ticker = cols[0].upper()
            if 2 <= len(ticker) <= 5 and ticker.isalpha():
                banned.add(ticker)
        return banned
    except Exception as exc:  # pragma: no cover - parsing dependent
        logger.warning("Failed to parse HOSE margin list: %s", exc)
        return set()


def get_margin_banned_tickers() -> Set[str]:
    """
    Scrape or load the current margin restriction list from HOSE.

    Returns:
        Set of ticker strings that are margin-banned, e.g. {"NVL", "HVN", "VCK"}.
    """
    # Try cache first
    cached = _load_cache()
    if cached:
        return cached

    scraped = _scrape_hose_margin_list()
    if scraped:
        _save_cache(scraped)
        return scraped

    # Fallback to manual list from config for resilience.
    logger.warning("Using manual margin-banned list from config fallback.")
    return set(MARGIN_BANNED_Q1_2026)

