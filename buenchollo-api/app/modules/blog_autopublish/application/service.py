"""Casos de uso: importar una carpeta (post en borrador y, si está completo,
programado), y mover a «Publicados» las carpetas cuyo post ya salió."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import events
from app.modules.blog.application.blog_service import BlogPostService
from app.modules.blog.domain.exceptions import PostNotPublishableError
from app.modules.blog.domain.utils import slugify
from app.modules.blog.infrastructure.repository import BlogCategoryRepository, BlogPostRepository
from app.modules.blog_autopublish.application.builder import ArticleBuilder, ArticleBuildError, BuiltArticle, Category
from app.modules.blog_autopublish.domain.article import ArticleParseError
from app.modules.blog_autopublish.domain.models import BlogDriveImport
from app.modules.blog_autopublish.domain.ports import ArticleSource, FolderRef
from app.modules.blog_autopublish.infrastructure.repository import CLAIM_RENEWAL, DriveImportRepository

logger = logging.getLogger(__name__)

# Estados cuyo post, si alguien lo publica (el job o el dueño a mano), deja la
# carpeta lista para moverse a «Publicados».
_AWAITING_MOVE = ("scheduled", "needs_review")


@dataclass
class ImportResult:
    folder: FolderRef
    status: str
    post_id: str | None = None
    scheduled_for: datetime | None = None
    missing: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    built: BuiltArticle | None = None


class AutopublishService:
    def __init__(
        self,
        session: AsyncSession,
        source: ArticleSource,
        builder: ArticleBuilder,
        author_id: str,
        *,
        record: bool = True,
    ) -> None:
        self._session = session
        self._source = source
        self._builder = builder
        self._author_id = author_id
        self._record = record
        self._posts_repo = BlogPostRepository(session)
        self._categories = BlogCategoryRepository(session)
        self._posts = BlogPostService(self._posts_repo, self._categories)
        self.imports = DriveImportRepository(session)

    async def _active_categories(self) -> list[Category]:
        return [Category(c.id, c.name) for c in await self._categories.get_all_active()]

    async def import_folder(self, folder: FolderRef, publish_at: datetime | None) -> ImportResult:
        """Crea el post en borrador y, si no falta nada y hay fecha, lo programa
        con la programación nativa del blog. Nunca publica dos veces el mismo
        slug ni la misma carpeta: antes de crear nada se reserva la carpeta y,
        si algo falla, se libera la reserva para reintentarla."""
        if self._record and not await self.imports.claim(folder.id, folder.name, publish_at):
            return ImportResult(folder, "busy", notes=["Otra pasada está importando esta carpeta o este día"])
        try:
            return await self._import(folder, publish_at)
        except Exception:
            if self._record:
                await self.imports.release(folder.id)
            raise

    async def _import(self, folder: FolderRef, publish_at: datetime | None) -> ImportResult:
        try:
            article, _files = await asyncio.to_thread(self._builder.read_article, folder)
        except (ArticleBuildError, ArticleParseError, UnicodeDecodeError) as exc:
            return await self._finish(ImportResult(folder, "error", missing=[str(exc)]))

        existing = await self._posts_repo.get_by_slug(slugify(article.meta.slug or article.title))
        if existing is not None:
            return await self._finish(ImportResult(
                folder, "duplicate", post_id=existing.id,
                notes=[f"Ya existe el artículo «{existing.title}» con ese slug: no se crea otro"],
            ))

        try:
            built = await self._build(folder)
        except ArticleBuildError as exc:
            return await self._finish(ImportResult(folder, "error", missing=[str(exc)]))
        post = await self._posts.create_post(built.fields, author_id=self._author_id)
        result = ImportResult(folder, "needs_review", post_id=post.id, missing=list(built.missing),
                              notes=list(built.notes), built=built)
        if built.complete and publish_at is not None:
            try:
                await self._posts.schedule_post(post.id, publish_at)
                result.status, result.scheduled_for = "scheduled", publish_at
            except PostNotPublishableError as exc:
                result.missing.append(f"El blog no deja programarlo: faltan {', '.join(exc.payload['missing_fields'])}")
        return await self._finish(result)

    async def _build(self, folder: FolderRef) -> BuiltArticle:
        """Monta el artículo en otro hilo y, mientras tanto, renueva la reserva."""
        building = asyncio.create_task(
            asyncio.to_thread(
                self._builder.build, folder, await self._active_categories(), await self.imports.recent_covers()
            )
        )
        while self._record and not (await asyncio.wait({building}, timeout=CLAIM_RENEWAL.total_seconds()))[0]:
            try:
                await self.imports.renew_claim(folder.id)
            except Exception:
                # Un corte no tira la importación: quedan más intentos antes de que caduque.
                logger.warning("No se pudo renovar la reserva de «%s»", folder.name, exc_info=True)
                await self._session.rollback()
        return await building

    async def _finish(self, result: ImportResult) -> ImportResult:
        if self._record:
            record = await self.imports.get_by_folder(result.folder.id) or BlogDriveImport(
                drive_folder_id=result.folder.id
            )
            record.folder_name = result.folder.name
            record.status = result.status
            record.post_id = result.post_id
            record.missing = result.missing
            record.notes = result.notes
            record.scheduled_for = result.scheduled_for
            await self.imports.save(record)
        if result.status in ("needs_review", "error", "duplicate"):
            await events.publish(events.AdminAlert(text=alert_text(result)))
        logger.info("Blog desde Drive: «%s» → %s %s", result.folder.name, result.status, result.missing or "")
        return result

    async def sync_published(self) -> int:
        """Mueve a «Publicados» las carpetas cuyo post ya está publicado. Cada
        movimiento se reserva antes (`moving`): con dos pasadas a la vez, solo
        una mueve la carpeta; si falla, vuelve a su estado para reintentarlo."""
        rows = [
            (r.id, r.drive_folder_id, r.folder_name, r.status, r.post_id)
            for r in await self.imports.list_by_status((*_AWAITING_MOVE, "moving"))
        ]
        published = await self._posts_repo.published_among([post_id for *_, post_id in rows if post_id])
        moved = 0
        for record_id, folder_id, name, status, post_id in rows:
            if post_id not in published:
                continue
            if not await self.imports.claim_move(record_id, status):
                continue
            try:
                await asyncio.to_thread(self._source.move_to_published, folder_id)
            except Exception:
                logger.exception("No se pudo mover a «Publicados» la carpeta %s", name)
                await self.imports.finish_move(record_id, status if status != "moving" else "scheduled")
                continue
            await self.imports.finish_move(record_id, "published", datetime.now(timezone.utc))
            moved += 1
        return moved


def alert_text(result: ImportResult) -> str:
    if result.status == "duplicate":
        return "\n".join([
            f"📝 Blog desde Drive: «{result.folder.name}» no se importa.",
            *(f"• {note}" for note in result.notes),
            "Si es un artículo nuevo, cámbiale el slug y súbelo en otra carpeta. Si no, mueve la carpeta a «Publicados».",
        ])
    outcome = "no se puede importar" if result.status == "error" else "se queda en borrador"
    lines = [f"📝 Blog desde Drive: «{result.folder.name}» {outcome}."]
    lines += [f"• {item}" for item in result.missing]
    if result.post_id:
        lines.append(f"Revísalo en el panel: /admin/blog/{result.post_id}")
    return "\n".join(lines)
