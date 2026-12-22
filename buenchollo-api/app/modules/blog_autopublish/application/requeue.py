"""Devolver a la cola carpetas que se quedaron en borrador por un fallo ajeno al
artículo (p. ej. la IA caída): se borran su post y su registro, con copia previa,
y el job las vuelve a importar a su ritmo de un artículo al día."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.domain.models import BlogDriveImport

_REQUEUEABLE = ("needs_review", "error")
# El post se crea y se guarda en la misma transacción: cualquier cambio
# posterior (el dueño lo editó) separa `updated_at` de `created_at`.
_UNTOUCHED = timedelta(seconds=2)


def skip_reason(record: BlogDriveImport | None, post: BlogPost | None) -> str | None:
    """Por qué no se puede devolver a la cola, o `None` si se puede."""
    if record is None:
        return "no está en el registro"
    if record.status not in _REQUEUEABLE:
        return f"su estado es «{record.status}»"
    if post is None:
        return None
    if post.status != "draft":
        return f"el post está en «{post.status}»"
    if post.updated_at - post.created_at > _UNTOUCHED:
        return "el post se ha editado"
    return None


def _row(entity) -> dict:
    return {column.key: getattr(entity, column.key) for column in inspect(entity).mapper.column_attrs}


async def requeue(session: AsyncSession, folder_id: str, backup_dir: Path) -> str | None:
    """Devuelve el motivo si no se toca. La copia se escribe antes de borrar."""
    record = (
        await session.execute(
            select(BlogDriveImport).where(BlogDriveImport.drive_folder_id == folder_id).with_for_update()
        )
    ).scalar_one_or_none()
    post = None
    if record is not None and record.post_id:
        post = (
            await session.execute(select(BlogPost).where(BlogPost.id == record.post_id).with_for_update())
        ).scalar_one_or_none()
    reason = skip_reason(record, post)
    if reason:
        await session.rollback()
        return reason
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = {"import": _row(record), "post": _row(post) if post else None}
    # «x»: nunca pisa una copia anterior.
    with (backup_dir / f"{folder_id}.json").open("x", encoding="utf-8") as file:
        json.dump(backup, file, ensure_ascii=False, indent=2, default=str)
    await session.delete(record)
    await session.flush()
    if post is not None:
        await session.delete(post)
    await session.commit()
    return None
