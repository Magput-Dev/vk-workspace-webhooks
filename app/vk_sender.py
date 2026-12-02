import logging
from typing import Any

logger = logging.getLogger(__name__)


class VKWorkspaceSender:
    """Synchronous mailru-im-bot wrapper. Calls should run in a worker thread."""

    def __init__(self, token: str, api_url: str, bot: Any | None = None) -> None:
        if bot is None:
            # The legacy SDK logs full request URLs (including its query-string token) at DEBUG.
            # Keep its transport logger quiet even if an operator enables global debug logging.
            logging.getLogger("bot.bot").setLevel(logging.INFO)
            # Import lazily so tests and readiness checks do not require SDK startup.
            from bot.bot import Bot

            bot = Bot(
                token=token,
                name="vk-workspace-alert-webhooks",
                version="0.1.0",
                api_url_base=api_url,
                is_myteam=True,
            )
        self._bot = bot

    def send_text(self, channel_id: str, text: str) -> None:
        response = self._bot.send_text(chat_id=channel_id, text=text)
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict) or result.get("ok") is not True:
            # Do not include a response body: it may contain user data or credentials.
            raise RuntimeError("VK Workspace API rejected the message")

    def close(self) -> None:
        session = getattr(self._bot, "http_session", None)
        if session is not None:
            session.close()
