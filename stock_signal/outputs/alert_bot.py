from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class AlertMessage:
    title: str
    body: str
    severity: str = "info"


def send_telegram_alert(
    msg: AlertMessage,
    *,
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> bool:
    """
    Stub: keep side-effects optional.
    The repo already uses python-telegram-bot elsewhere; wire-up can be added later.
    """
    if not bot_token or not chat_id:
        return False
    # Implement later: import telegram, send message.
    return False

