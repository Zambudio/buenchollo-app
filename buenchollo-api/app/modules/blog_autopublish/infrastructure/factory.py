"""Ensambla el publicador con sus adaptadores reales."""

from __future__ import annotations

from pathlib import Path

from supabase import create_client

from app.core.config import Settings
from app.modules.blog_autopublish.application.builder import ArticleBuilder
from app.modules.blog_autopublish.domain.ports import ArticleSource, ImageStore
from app.modules.blog_autopublish.infrastructure.amazon_catalog import AmazonCatalog
from app.modules.blog_autopublish.infrastructure.google_drive import GoogleDriveSource
from app.modules.blog_autopublish.infrastructure.image_download import ImageDownloader
from app.modules.blog_autopublish.infrastructure.openai_assistant import OpenAIEditorialAssistant
from app.modules.blog_autopublish.infrastructure.openai_cover_generator import OpenAICoverGenerator
from app.modules.blog_autopublish.infrastructure.rembg_client import RembgClient
from app.modules.blog_autopublish.infrastructure.storage import BlogImageStore


# En el volumen de la API: sobrevive a reinicios y a reconstruir la imagen.
COVER_DIR = Path(__file__).resolve().parents[4] / "backups" / "portadas-publicador"


def drive_configured(settings: Settings) -> bool:
    return bool(
        settings.google_drive_client_id
        and settings.google_drive_client_secret
        and settings.google_drive_refresh_token
        and settings.blog_drive_pending_folder_id
        and settings.blog_drive_published_folder_id
    )


def build_drive_source(settings: Settings) -> GoogleDriveSource:
    return GoogleDriveSource(
        settings.google_drive_client_id,
        settings.google_drive_client_secret,
        settings.google_drive_refresh_token,
        settings.blog_drive_pending_folder_id,
        settings.blog_drive_published_folder_id,
    )


def build_image_store(settings: Settings) -> BlogImageStore:
    return BlogImageStore(
        lambda: create_client(settings.supabase_base_url, settings.supabase_key),
        settings.supabase_base_url,
    )


def build_cover_generator(settings: Settings) -> OpenAICoverGenerator | None:
    if not settings.openai_api_key:
        return None
    return OpenAICoverGenerator(
        settings.openai_api_key,
        settings.blog_autopublish_cover_model,
        settings.blog_autopublish_ai_model,
        settings.blog_autopublish_cover_quality,
    )


def build_image_downloader(settings: Settings) -> ImageDownloader:
    return ImageDownloader(settings.supabase_base_url)


def build_builder(
    settings: Settings, source: ArticleSource, store: ImageStore | None = None, cover_dir: Path = COVER_DIR
) -> ArticleBuilder:
    assistant = (
        OpenAIEditorialAssistant(
            settings.openai_api_key,
            settings.blog_autopublish_ai_model,
            settings.blog_autopublish_writer_model,
        )
        if settings.openai_api_key
        else None
    )
    return ArticleBuilder(
        source=source,
        catalog=AmazonCatalog(settings),
        remover=RembgClient(settings.rembg_url),
        store=store or build_image_store(settings),
        assistant=assistant,
        covers=build_cover_generator(settings),
        cover_dir=cover_dir,
    )
