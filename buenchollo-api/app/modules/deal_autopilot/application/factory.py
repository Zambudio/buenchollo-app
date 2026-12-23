"""Montaje de los servicios del publicador automático con sus piezas reales."""

from app.core.config import Settings
from app.modules.ai.infrastructure.llm_client import OpenAICompatibleLLMClient
from app.modules.ai.infrastructure.product_enricher import ProductAIEnricher
from app.modules.ai.infrastructure.telegram_ai_service import TelegramAIService
from app.modules.catalog.infrastructure.repository import CatalogRepository
from app.modules.deal_autopilot.application.copywriter import CopyWriter
from app.modules.deal_autopilot.application.discover import DiscoverDeals
from app.modules.deal_autopilot.application.prepare import PrepareDeal
from app.modules.deal_autopilot.infrastructure.amazon_search import AutopilotAmazonClient, BudgetedAmazon
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository
from app.modules.deals.application.deal_service import DealService
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.scheduled_deals.application.schedule_service import ScheduleService
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository
from app.modules.telegram.infrastructure.category_repository import JsonCategoryRepository
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot


class _OpenAIOnly:
    """El etiquetado también con OpenAI oficial: sin él pasaría antes por los
    modelos gratuitos."""

    def __init__(self, client: OpenAICompatibleLLMClient):
        self._client = client

    async def agenerate_text(self, messages, **kwargs):
        return await self._client.agenerate_text(messages, **{**kwargs, "provider": "openai"})


def build_copywriter(settings: Settings) -> CopyWriter:
    client = OpenAICompatibleLLMClient(settings.model_copy(update={"openai_model": settings.autopilot_ai_model}))
    return CopyWriter(ProductAIEnricher(client), TelegramAIService(_OpenAIOnly(client)), JsonCategoryRepository().load())


def _amazon(repo: AutopilotRepository, settings: Settings) -> BudgetedAmazon:
    return BudgetedAmazon(AutopilotAmazonClient(settings), repo, settings)


def build_discovery(session, settings: Settings) -> DiscoverDeals:
    repo = AutopilotRepository(session)
    return DiscoverDeals(repo, _amazon(repo, settings), settings)


def build_prepare(session, settings: Settings) -> PrepareDeal:
    repo, scheduled_repo = AutopilotRepository(session), ScheduledDealRepository(session)
    deal_service = DealService(DealRepository(session), catalog=CatalogRepository(session))
    return PrepareDeal(
        repo,
        scheduled_repo,
        ScheduleService(scheduled_repo, deal_service),
        _amazon(repo, settings),
        build_copywriter(settings),
        TelegramBot(settings.telegram_bot_token),
        settings,
    )
