"""Ensambla el servicio de portadas con sus adaptadores reales (Amazon y Storage)."""

from sqlalchemy.ext.asyncio import AsyncSession
from supabase import create_client

from app.core.config import Settings
from app.modules.categories.application.cover_service import CategoryCoverService
from app.modules.categories.infrastructure.cover_store import CategoryCoverStore
from app.modules.categories.infrastructure.repository import CategoryRepository
from app.modules.products.infrastructure.amazon_client import AmazonProductClient


def build_cover_service(session: AsyncSession, settings: Settings) -> CategoryCoverService:
    has_amazon = bool(settings.amazon_client_id and settings.amazon_client_secret)
    has_storage = bool(settings.supabase_base_url and settings.supabase_key)
    return CategoryCoverService(
        CategoryRepository(session),
        finder=AmazonProductClient(settings) if has_amazon else None,
        store=(
            CategoryCoverStore(
                lambda: create_client(settings.supabase_base_url, settings.supabase_key),
                settings.supabase_base_url,
            )
            if has_storage
            else None
        ),
    )
