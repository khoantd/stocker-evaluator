from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, List, Optional

import requests
from bs4 import BeautifulSoup


@dataclass(frozen=True)
class NewsItem:
    source: str
    url: str
    title: str
    published_at: Optional[datetime] = None
    raw_text: Optional[str] = None


def _fetch_html(url: str, timeout_s: int = 15) -> str:
    r = requests.get(url, timeout=timeout_s, headers={"User-Agent": "stock-signal/0.1"})
    r.raise_for_status()
    return r.text


def scrape_rss_like_pages(urls: Iterable[str], source: str) -> List[NewsItem]:
    """
    Minimal, safe scraper that extracts <a> titles from simple listing pages.

    This is intentionally generic to avoid brittle site-specific parsing.
    """
    items: List[NewsItem] = []
    for url in urls:
        try:
            html = _fetch_html(url)
            soup = BeautifulSoup(html, "lxml")
            for a in soup.select("a[href]"):
                title = (a.get_text() or "").strip()
                href = (a.get("href") or "").strip()
                if not title or len(title) < 20:
                    continue
                if not href.startswith("http"):
                    continue
                items.append(NewsItem(source=source, url=href, title=title))
        except Exception:  # noqa: BLE001
            continue
    return items

