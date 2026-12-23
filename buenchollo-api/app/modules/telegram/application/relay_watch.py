"""Aviso al dueño si Telegram cierra la sesión del mensajero. Uno por caída: el
servicio recuerda que ya se dio. Nunca a un canal: el de Admin lo leen los suscriptores."""

import logging

from app.core.config import Settings
from app.modules.telegram.infrastructure.relay_client import RelayClient
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot

logger = logging.getLogger(__name__)

NOTICE = (
    "⚠️ Telegram ha cerrado la sesión del mensajero. Los chollos siguen saliendo en el canal, pero sin iconos animados. "
    "Para recuperarlos hay que volver a autorizarlo."
)


def _private_chat(settings: Settings, owner_id: int | None) -> str | None:
    """El chat de operaciones o, si no hay, el del dueño con el bot. Solo ids de persona."""
    for chat in (settings.telegram_ops_chat_id, owner_id):
        value = str(chat or "").strip()
        if value.isdigit() and int(value) > 0:
            return value
    return None


def check_relay_session(settings: Settings, client: RelayClient, bot: TelegramBot) -> bool:
    health = client.health()
    if health is None or not health.session_lost:
        return False
    logger.error("El mensajero de Telegram se ha quedado sin sesión: los posts salen por el bot")
    chat = _private_chat(settings, health.owner_id)
    if chat is None or not bot.send_admin_notification(NOTICE, chat_id=chat):
        return False  # se reintenta en el siguiente paso
    client.session_notified()
    return True


def run_relay_watch(settings: Settings) -> None:
    if not settings.telegram_relay_enabled or not settings.telegram_bot_token:
        return
    check_relay_session(
        settings, RelayClient(settings.telegram_relay_url, settings.telegram_relay_token),
        TelegramBot(settings.telegram_bot_token),
    )
