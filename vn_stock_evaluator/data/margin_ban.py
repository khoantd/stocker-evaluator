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
        logger.info("Margin ban cache not found at %s; skipping cache load.", CACHE_PATH)
        return set()
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        banned = set(data.get("banned", []))
        logger.info("Loaded %d tickers from margin ban cache.", len(banned))
        return banned
    except Exception:  # pragma: no cover - cache errors are non-critical
        logger.warning("Failed to load margin ban cache; will attempt live scrape next.", exc_info=True)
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
        logger.warning("Failed to write margin ban cache.", exc_info=True)


def _scrape_hose_margin_list() -> Set[str]:
    """
    Best-effort scraper for HOSE margin-restricted list.

    The exact HTML/PDF structure may evolve, so this implementation
    is deliberately defensive and falls back to the manual config list
    if anything unexpected happens.
    """
    base_url = "https://api.hsx.vn/l/api/v1/2/securities/margin-trade"
    page_index = 1
    page_size = 50
    banned: Set[str] = set()

    logger.info(
        "Starting HOSE margin list scrape from %s with pageSize=%d.",
        base_url,
        page_size,
    )

    while True:
        params = {"pageIndex": page_index, "pageSize": page_size}
        try:
            resp = requests.get(base_url, params=params, timeout=15)
            resp.raise_for_status()
        except Exception as exc:  # pragma: no cover - network dependent
            logger.warning(
                "Failed to fetch HOSE margin list page %d: %s",
                page_index,
                exc,
            )
            # On network error, stop and return what we have so far (may be empty).
            break

        try:
            payload = resp.json()
        except Exception as exc:  # pragma: no cover - parsing dependent
            logger.warning(
                "Failed to decode HOSE margin list JSON on page %d: %s",
                page_index,
                exc,
                exc_info=True,
            )
            break

        data = payload.get("data") or {}
        items = data.get("list") or []
        paging = data.get("paging") or {}

        if not items:
            logger.info(
                "HOSE margin list page %d returned no items; stopping pagination.",
                page_index,
            )
            break

        for item in items:
            code = (item.get("securitiesCode") or "").strip().upper()
            if 2 <= len(code) <= 10 and code.isalnum():
                banned.add(code)

        total_pages = int(paging.get("totalPages") or page_index)
        logger.info(
            "Processed HOSE margin list page %d/%d, cumulative tickers=%d.",
            page_index,
            total_pages,
            len(banned),
        )

        if page_index >= total_pages:
            break
        page_index += 1

    logger.info("Finished HOSE margin list scrape with %d tickers.", len(banned))
    return banned


def get_margin_banned_tickers() -> Set[str]:
    """
    Scrape or load the current margin restriction list from HOSE.

    Returns:
        Set of ticker strings that are margin-banned, e.g. {"NVL", "HVN", "VCK"}.
    """
    # Try cache first
    cached = _load_cache()
    if cached:
        logger.info("Using margin ban tickers from cache (%d tickers).", len(cached))
        return cached

    logger.info("Margin ban cache empty; attempting live scrape from HOSE.")
    scraped = _scrape_hose_margin_list()
    if scraped:
        logger.info("Using margin ban tickers from live HOSE scrape (%d tickers).", len(scraped))
        _save_cache(scraped)
        return scraped

    # Fallback to manual list from config for resilience.
    logger.warning(
        "Using manual margin-banned list from config fallback; "
        "cache was empty and live HOSE scrape yielded no tickers."
    )
    manual = set(MARGIN_BANNED_Q1_2026)
    logger.info("Manual margin-ban list contains %d tickers.", len(manual))
    return manual

