"""HTTP routes for product preview operations."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings
from app.core.rate_limit import limiter
from app.core.security import require_admin
from app.modules.deals.api.router import get_deal_repository
from app.core.database import get_db
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.products.api.schemas import (
    ProductEnrichRequest,
    ProductEnrichResponse,
    ProductPreviewFromUrlRequest,
    ProductPreviewResponse,
)
from app.modules.products.application.existing_deal import resolve_existing_deal
from app.modules.products.application.preview_product_from_url import (
    EnrichProductUseCase,
    PreviewProductFromUrlUseCase,
)
from app.modules.products.infrastructure.amazon_client import (
    AmazonProductClient,
    extract_asin_from_url,
)
from app.modules.products.infrastructure.openai_client import OpenAIAssistant
from app.modules.products.infrastructure.supabase_client import SupabaseCategoryClient
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository

router = APIRouter(prefix="/products", tags=["products"])


def get_amazon_client(settings: Settings = Depends(get_settings)) -> AmazonProductClient:
    """Build the Amazon adapter dependency."""
    return AmazonProductClient(settings)


def get_category_client(settings: Settings = Depends(get_settings)) -> SupabaseCategoryClient:
    """Build the Supabase category client dependency."""
    return SupabaseCategoryClient(settings)


def get_ai_assistant(settings: Settings = Depends(get_settings)) -> OpenAIAssistant:
    """Build the OpenAI assistant dependency."""
    return OpenAIAssistant(settings)


def get_scheduled_deal_repository(db: AsyncSession = Depends(get_db)) -> ScheduledDealRepository:
    """Programaciones: un ASIN con publicación pendiente no se vuelve a programar."""
    return ScheduledDealRepository(db)


def get_preview_use_case(
    amazon_client: AmazonProductClient = Depends(get_amazon_client),
    category_client: SupabaseCategoryClient = Depends(get_category_client),
    ai_assistant: OpenAIAssistant = Depends(get_ai_assistant),
) -> PreviewProductFromUrlUseCase:
    """Build the use case dependency with all sub-services."""
    return PreviewProductFromUrlUseCase(amazon_client, category_client, ai_assistant)


# Solo admin (TD-23): cada llamada consume cupo de Amazon Creators y del motor de IA.
# Los usuarios proponen chollos por `/submissions/check-link`.
@router.post(
    "/preview-from-url",
    response_model=ProductPreviewResponse,
    dependencies=[Depends(require_admin)],
)
@limiter.limit("10/minute")  # caro: hace HTTP a Amazon Creators + OpenAI
async def preview_from_url(
    request: Request,
    payload: ProductPreviewFromUrlRequest,
    use_case: PreviewProductFromUrlUseCase = Depends(get_preview_use_case),
    deal_repo: DealRepository = Depends(get_deal_repository),
    schedule_repo: ScheduledDealRepository = Depends(get_scheduled_deal_repository),
    db: AsyncSession = Depends(get_db),
) -> ProductPreviewResponse:
    """Generate a normalized product preview from an Amazon URL or ASIN.

    Antes de invocar el caso de uso (que hace fetch a Amazon y llama a
    OpenAI) comprobamos si el ASIN ya tiene un chollo asociado, para no
    gastar en IA generando una preview que el admin no podrá guardar.
    Borradores y «Sin oferta» no cortan: la respuesta trae `existing_deal_id`
    para reaprovechar ese registro; un chollo publicado solo con
    `reuse_existing` (botón «Programar de nuevo»).

    Excepciones del caso de uso (`ProductNotFoundError`,
    `ProductProviderUnavailableError`) heredan de `DomainError` y son
    traducidas a HTTP por el handler global en `main.py`.
    """
    asin = await run_in_threadpool(extract_asin_from_url, payload.url)
    existing_deal_id = None
    if asin:
        existing_deal_id = await resolve_existing_deal(
            asin, deal_repo, schedule_repo, reuse_published=payload.reuse_existing
        )

    # Solo se ha leído: suelta la conexión del pool antes de esperar a Amazon y a la IA.
    await db.rollback()
    product = await run_in_threadpool(use_case.execute, payload.url, payload.provider)
    response = ProductPreviewResponse.model_validate(product)
    response.existing_deal_id = existing_deal_id
    return response


def get_enrich_use_case(
    category_client: SupabaseCategoryClient = Depends(get_category_client),
    ai_assistant: OpenAIAssistant = Depends(get_ai_assistant),
) -> EnrichProductUseCase:
    """Caso de uso de enriquecimiento (sin Amazon)."""
    return EnrichProductUseCase(category_client, ai_assistant)


# Solo admin: cada llamada consume cupo del motor de IA. Lo usa el autocompletado
# de Awin / Tradedoubler para la descripción corta, la categoría y el post.
@router.post(
    "/enrich",
    response_model=ProductEnrichResponse,
    dependencies=[Depends(require_admin)],
)
@limiter.limit("10/minute")
async def enrich_product(
    request: Request,
    payload: ProductEnrichRequest,
    use_case: EnrichProductUseCase = Depends(get_enrich_use_case),
    db: AsyncSession = Depends(get_db),
) -> ProductEnrichResponse:
    """Copywriting y categoría con IA a partir de los datos del catálogo."""
    await db.rollback()  # `require_admin` ya abrió la transacción
    product = await run_in_threadpool(
        lambda: use_case.execute(
            title=payload.title,
            description=payload.description,
            brand=payload.brand,
            category_hint=payload.category_hint,
            provider=payload.provider,
        )
    )
    return ProductEnrichResponse.model_validate(product)
