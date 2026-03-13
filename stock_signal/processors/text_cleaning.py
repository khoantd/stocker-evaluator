from __future__ import annotations

import re
import unicodedata
from typing import Iterable


_WS_RE = re.compile(r"\s+")


def normalize_vietnamese(text: str) -> str:
    """
    Lightweight Unicode normalization. Keeps it dependency-free by default.
    """
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u200b", "")  # zero-width space
    text = _WS_RE.sub(" ", text).strip()
    return text


def extract_candidate_tickers(text: str, allow: Iterable[str] | None = None) -> list[str]:
    """
    Heuristic ticker extraction:
    - Matches uppercase 2-5 letters/nums (e.g., VNM, FPT, HPG).
    - If allow list is provided, filters to it.
    """
    text = text or ""
    candidates = sorted(set(re.findall(r"\b[A-Z0-9]{2,5}\b", text)))
    if allow is None:
        return candidates
    allowed = {x.upper() for x in allow}
    return [c for c in candidates if c in allowed]

