"""Devolver a la cola carpetas que se quedaron en borrador por un fallo ajeno al
artículo (p. ej. la IA caída): se borran su post y su registro, con copia previa,
y el job las vuelve a importar a su ritmo de un artículo al día. `restore`
deshace el cambio a partir de esa copia."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, inspect, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.domain.models import ALERT_KEY, BlogDriveImport

_REQUEUEABLE = ("needs_review", "error")
# Al crear el post, `updated_at` y `created_at` salen con microsegundos de
# diferencia. Es la segunda comprobación: la primera es la transacción.
_SAME_INSTANT = timedelta(milliseconds=50)


class BackupError(Exception):
    """La copia no es fiable: no se borra ni se restaura nada."""


# ── ¿se puede tocar? ─────────────────────────────────────────────────────────


def skip_reason(record: BlogDriveImport | None, post: BlogPost | None, *, same_transaction: bool) -> str | None:
    """Por qué no se puede devolver a la cola, o `None` si se puede.

    `same_transaction`: la última escritura del post y la de su registro son de
    la misma transacción de PostgreSQL (`xmin`). El publicador guarda los dos
    juntos; cualquier escritura posterior del post, aunque sea inmediata, es de
    otra. No necesita marcador, así que vale para los borradores ya creados."""
    if record is None:
        return "no está en el registro (¿ya ha vuelto a la cola?)"
    if record.drive_folder_id == ALERT_KEY:
        return "es el registro del aviso de caída, no una carpeta"
    if record.status not in _REQUEUEABLE:
        return f"su estado es «{record.status}»"
    if post is None:
        # Sin Markdown nunca hubo post; si lo hubo, alguien lo borró a propósito.
        return None if record.status == "error" and record.post_id is None else "su post ya no existe"
    if post.status != "draft":
        return f"el post está en «{post.status}»"
    if not same_transaction or abs(post.updated_at - post.created_at) > _SAME_INSTANT:
        return "el post se ha editado (o no se puede demostrar que no)"
    return None


# ── copia ────────────────────────────────────────────────────────────────────


def row_values(entity) -> dict[str, Any]:
    values = {column.key: getattr(entity, column.key) for column in inspect(entity).mapper.column_attrs}
    return {key: value.isoformat() if isinstance(value, datetime) else value for key, value in values.items()}


def _digest(record: dict, post: dict | None) -> str:
    payload = json.dumps([record, post], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def read_backup(path: Path) -> tuple[dict, dict | None]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        record, post = data["import"], data["post"]
        valid = data["sha256"] == _digest(record, post)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise BackupError(f"{path.name}: copia ilegible ({type(exc).__name__})") from exc
    if not valid:
        raise BackupError(f"{path.name}: la copia está alterada")
    return record, post


def _write_backup(path: Path, record: dict, post: dict | None) -> None:
    """Se escribe aparte, se relee y solo entonces toma su nombre: con ese
    nombre nunca hay una copia a medias. Si ya existe (una ejecución anterior se
    cortó antes de borrar), se aprovecha si es idéntica."""
    if path.exists():
        if read_backup(path) != (record, post):
            raise BackupError(f"{path.name}: ya hay una copia distinta")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.{os.getpid()}.partial")
    data = {"sha256": _digest(record, post), "import": record, "post": post}
    with partial.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.flush()
        os.fsync(file.fileno())
    if read_backup(partial) != (record, post):
        raise BackupError(f"{path.name}: la copia no coincide con la base de datos")
    os.replace(partial, path)


# ── casos de uso ─────────────────────────────────────────────────────────────


async def requeue(
    session: AsyncSession, folder_id: str, backup_dir: Path, *, dry_run: bool = False,
    allow_retry: Callable[[str], None] | None = None,
) -> str | None:
    """Devuelve el motivo si no se toca. Repetible: si se corta antes del commit
    no se ha borrado nada y la siguiente ejecución aprovecha la copia."""
    record, post, same_transaction = await _locked(session, folder_id)
    reason = skip_reason(record, post, same_transaction=same_transaction)
    if reason or dry_run:
        await session.rollback()
        return reason
    name = f"{record.id}_{post.id if post else 'sin-post'}.json"
    _write_backup(backup_dir / name, row_values(record), row_values(post) if post else None)
    await session.delete(record)
    await session.flush()
    if post is not None:
        await session.delete(post)
    if allow_retry:
        # Vuelve a haber intentos de portada, solo si de verdad vuelve a la cola. Si falla, no se confirma nada.
        await session.flush()
        allow_retry(folder_id)
    await session.commit()
    return None


async def _locked(session: AsyncSession, folder_id: str) -> tuple[BlogDriveImport | None, BlogPost | None, bool]:
    row = (
        await session.execute(
            select(BlogDriveImport, literal_column("blog_drive_imports.xmin::text"))
            .where(BlogDriveImport.drive_folder_id == folder_id)
            .with_for_update()
        )
    ).one_or_none()
    if row is None:
        return None, None, False
    record, record_tx = row
    if record.post_id is None:
        return record, None, False
    found = (
        await session.execute(
            select(BlogPost, literal_column("blog_posts.xmin::text"))
            .where(BlogPost.id == record.post_id)
            .with_for_update()
        )
    ).one_or_none()
    return (record, found[0], found[1] == record_tx) if found else (record, None, False)


def _entity(model, values: dict):
    columns = {column.key: column.columns[0].type for column in inspect(model).column_attrs}
    if unknown := values.keys() - columns.keys():
        raise BackupError(f"la copia tiene columnas que ya no existen: {', '.join(sorted(unknown))}")
    return model(**{
        key: datetime.fromisoformat(value) if value is not None and isinstance(columns[key], DateTime) else value
        for key, value in values.items()
    })


async def restore(session: AsyncSession, backup: Path) -> str | None:
    """Vuelve a crear el post y el registro tal como estaban. Nunca pisa nada:
    si la carpeta ya se ha vuelto a importar, devuelve el motivo y no toca nada."""
    record, post = read_backup(backup)
    existing = await session.execute(
        select(BlogDriveImport.status).where(
            or_(BlogDriveImport.id == record["id"], BlogDriveImport.drive_folder_id == record["drive_folder_id"])
        )
    )
    if status := existing.scalars().first():
        await session.rollback()
        return f"la carpeta ya existe en el registro («{status}»)"
    if post is not None:
        existing = await session.execute(
            select(BlogPost.id).where(or_(BlogPost.id == post["id"], BlogPost.slug == post["slug"]))
        )
        if existing.first():
            await session.rollback()
            return "ya existe un post con ese id o ese slug"
        await _insert(session, BlogPost, post)
    await _insert(session, BlogDriveImport, record)
    await session.commit()
    return None


async def _insert(session: AsyncSession, model, values: dict) -> None:
    entity = _entity(model, values)
    session.add(entity)
    await session.flush()
    await session.refresh(entity)
    stored = row_values(entity)
    if any(_comparable(stored[key]) != _comparable(value) for key, value in values.items()):
        raise BackupError(f"{model.__tablename__}: lo restaurado no coincide con la copia")


def _comparable(value):
    """La misma hora puede volver con otro formato de zona."""
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else value
    except ValueError:
        return value


@dataclass(frozen=True)
class Outcome:
    item: Any
    ok: bool  # False: falló; hay que mirarlo y repetir
    detail: str | None  # motivo por el que no se tocó, o el error


async def each(items: Iterable, action: Callable[[Any], Awaitable[str | None]], session: AsyncSession) -> list[Outcome]:
    """Elemento a elemento, cada uno en su transacción: uno que falla no para el resto."""
    outcomes = []
    for item in items:
        try:
            outcomes.append(Outcome(item, True, await action(item)))
        except Exception as exc:  # noqa: BLE001 — se informa y se sigue con el siguiente
            await session.rollback()
            outcomes.append(Outcome(item, False, f"{type(exc).__name__}: {str(exc)[:200]}"))
    return outcomes
