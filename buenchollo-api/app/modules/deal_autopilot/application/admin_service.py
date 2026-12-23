"""Interruptor, marcas y estado del publicador automático para el panel."""

from datetime import datetime, timedelta

from app.core.channels import channel_kind
from app.core.config import Settings
from app.core.exceptions import ConflictError
from app.modules.deal_autopilot.application.prepare import author_id
from app.modules.deal_autopilot.domain.brands import DEFAULT_BRANDS, clean_brand_lines
from app.modules.deal_autopilot.domain.models import MODE_OFF, MODE_TEST
from app.modules.deal_autopilot.domain.rhythm import MADRID, day_start
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository

FILTER_DAYS = 7


class AutopilotNotReadyError(ConflictError):
    """Falta configuración para encender el publicador."""


def missing_requirements(settings: Settings) -> list[str]:
    checks = [
        (settings.telegram_enabled and settings.telegram_bot_token, "el bot de Telegram"),
        (channel_kind(settings.telegram_main_channel_id, settings) == "main", "el canal principal de Telegram"),
        (channel_kind(settings.telegram_admin_channel_id, settings) == "admin", "un canal Admin distinto del principal"),
        (settings.deal_card_enabled, "la tarjeta de oferta (DEAL_CARD_ENABLED)"),
        (settings.amazon_client_id and settings.amazon_client_secret, "las credenciales de Amazon"),
        (settings.amazon_affiliate_tag, "el tag de afiliado de Amazon"),
        (settings.openai_api_key, "la clave de OpenAI"),
        (author_id(settings), "el autor (AUTOPILOT_AUTHOR_ID o BLOG_AUTOPUBLISH_AUTHOR_ID)"),
    ]
    return [name for ok, name in checks if not ok]


class AutopilotAdminService:
    def __init__(self, repo: AutopilotRepository, settings: Settings):
        self.repo = repo
        self.settings = settings

    async def set_mode(self, mode: str, user_id: str, now: datetime) -> None:
        if mode != MODE_OFF and (missing := missing_requirements(self.settings)):
            raise AutopilotNotReadyError("No se puede encender: falta " + ", ".join(missing))
        await self.repo.ensure_state()
        values = {"test_sent": 0, "last_test_at": None} if mode == MODE_TEST else {}
        await self.repo.update_state(
            mode=mode, mode_changed_at=now, mode_changed_by=user_id, heartbeat_at=now, failing_since=None,
            last_failure=None, last_failure_at=None, incident_alerted_at=None, queue_checked_at=None, **values,
        )

    async def set_brands(self, lines: list[str] | None) -> None:
        """`None` vuelve a la lista de fábrica."""
        await self.repo.ensure_state()
        cleaned = clean_brand_lines(lines) if lines is not None else None
        if cleaned is not None and not cleaned:
            raise ConflictError("La lista de marcas no puede quedar vacía")
        await self.repo.update_state(brands=cleaned)

    async def status(self, now: datetime) -> dict:
        s, state = self.settings, await self.repo.state(with_brands=True)
        today = now.astimezone(MADRID).date()
        queue = await self.repo.queue_preview(now, 30)
        return {
            "mode": state.mode if state else MODE_OFF,
            "mode_changed_at": state and state.mode_changed_at,
            "missing": missing_requirements(s),
            "interval_minutes": state.interval_minutes if state else 60,
            "start_hour": s.autopilot_start_hour,
            "end_hour": s.autopilot_end_hour,
            "min_discount": s.autopilot_min_discount,
            "min_discount_expensive": s.autopilot_min_discount_expensive,
            "expensive_from": s.autopilot_expensive_from,
            "max_discount": s.autopilot_max_discount,
            "min_price": s.autopilot_min_price,
            "similar_hours": s.autopilot_similar_hours,
            "queue_size": await self.repo.queue_size(now),
            "queue": queue,
            "published_today": await self.repo.published_today(day_start(now)),
            "last_published_at": await self.repo.last_published_at(),
            "amazon_calls": state.amazon_calls if state and state.amazon_calls_day == today else 0,
            "amazon_limit": s.autopilot_amazon_daily_limit,
            "amazon_paused_until": (
                state.amazon_backoff_until
                if state and state.amazon_backoff_until and state.amazon_backoff_until > now else None
            ),
            "test_sent": state.test_sent if state else 0,
            "test_limit": s.autopilot_test_max_posts,
            "last_discovery_at": state and state.last_discovery_at,
            "heartbeat_at": state and state.heartbeat_at,
            "failing_since": state and state.failing_since,
            "last_failure": state and state.last_failure,
            "last_failure_at": state and state.last_failure_at,
            "filter_days": FILTER_DAYS,
            "filters": await self.repo.filter_counts(today - timedelta(days=FILTER_DAYS - 1)),
            "brands": (state.brands if state else None) or sorted(set(DEFAULT_BRANDS), key=str.lower),
            "custom_brands": bool(state and state.brands),
        }
