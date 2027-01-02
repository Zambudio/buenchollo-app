"""Cambiar la portada de los artículos ya publicados o programados por una ilustrada.

Como `recut`, en dos pasos, para publicar justo lo que se ha revisado:

1. `plan`: del más reciente al más antiguo, guarda la portada actual, genera las tres
   variantes en una carpeta y elige una. No escribe en la base de datos ni en Storage.
   Se guarda artículo a artículo: si se corta, al repetirlo sigue por donde iba.
2. `apply`: sube las variantes con nombre nuevo y cambia la portada, su alt y la imagen
   para compartir. Nada más del artículo cambia, tampoco sus fechas.

`undo` devuelve la portada anterior, que nunca se borra."""

from __future__ import annotations

import html
import json
import logging
from collections.abc import Callable, Collection, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.application.covers import RecentCover, cover_path, make_brief
from app.modules.blog_autopublish.application.recut import _nodes, _write_json
from app.modules.blog_autopublish.domain.cover_style import kind_of
from app.modules.blog_autopublish.domain.ports import CoverGenerator, ImageStore, ServiceUnavailableError
from app.modules.blog_autopublish.infrastructure.image_tools import to_cover_webp

logger = logging.getLogger(__name__)

_STATUSES = ("published", "scheduled")
_PLAN = "plan.json"
_MAX_PHOTOS = 4


@dataclass
class Item:
    post_id: str
    slug: str
    title: str
    old_url: str | None
    old_alt: str | None
    old_og: str | None
    kind: str | None = None  # la variante elegida; None: no se pudo generar
    alts: dict[str, str] = field(default_factory=dict)  # por variante
    urls: dict[str, str] = field(default_factory=dict)  # por variante, tras subirlas
    error: str | None = None


def read_plan(directory: Path) -> list[Item]:
    return [Item(**item) for item in json.loads((directory / _PLAN).read_text(encoding="utf-8"))]


def _write_plan(directory: Path, items: list[Item]) -> None:
    _write_json(directory / _PLAN, [asdict(item) for item in items])


def _products(content: dict) -> tuple[list[str], list[str]]:
    """Nombres y fotos de las fichas de producto del artículo."""
    cards = [node.get("attrs") or {} for node in _nodes(content) if node.get("type") == "productRecommendation"]
    names = [card["name"] for card in cards if card.get("name")]
    photos = [card["image_url"] for card in cards if card.get("image_url")]
    return list(dict.fromkeys(names)), list(dict.fromkeys(photos))


async def plan(
    session: AsyncSession,
    covers: CoverGenerator,
    download: Callable[[str], bytes],
    directory: Path,
    *,
    slugs: Collection[str] = (),
    limit: int | None = None,
) -> list[Item]:
    """`slugs`: solo esos, en cualquier estado y aunque ya tengan portada ilustrada.
    `limit`: cuántos se generan en esta ejecución."""
    items = read_plan(directory) if (directory / _PLAN).exists() else []
    done = {item.post_id for item in items if not item.error}
    moment = func.coalesce(BlogPost.published_at, BlogPost.scheduled_for, BlogPost.created_at)
    query = select(
        BlogPost.id, BlogPost.slug, BlogPost.title, BlogPost.excerpt, BlogPost.content,
        BlogPost.cover_image_url, BlogPost.cover_image_alt, BlogPost.og_image_url,
    ).order_by(moment.desc(), BlogPost.slug)
    query = query.where(BlogPost.slug.in_(slugs) if slugs else BlogPost.status.in_(_STATUSES))
    rows = (await session.execute(query)).all()
    await session.rollback()  # sin transacción abierta mientras se generan, que es lento

    pending = [row for row in rows if row.id not in done and (slugs or not kind_of(row.cover_image_url))]
    order = {row.id: position for position, row in enumerate(rows)}
    directory.mkdir(parents=True, exist_ok=True)
    for row in pending[:limit]:
        item = Item(row.id, row.slug, row.title, row.cover_image_url, row.cover_image_alt, row.og_image_url)
        try:
            _generate(item, row, covers, download, directory, _neighbours(rows, items, order[row.id]))
        except ServiceUnavailableError:
            raise  # fallarían todas: lo hecho queda en el plan
        except Exception as exc:  # noqa: BLE001 — se informa y se sigue con el siguiente
            item.error = f"{type(exc).__name__}: {str(exc)[:300]}"
            logger.warning("Portada de «%s» sin generar: %s", row.slug, item.error)
        items = [other for other in items if other.post_id != item.post_id] + [item]
        items.sort(key=lambda other: order.get(other.post_id, len(order)))
        _write_plan(directory, items)
        _write_sheet(directory, items)
        logger.info("%s: %s", item.slug, item.error or item.kind)
    return items


def _neighbours(rows, items: list[Item], position: int) -> list[RecentCover]:
    """Portadas que salen justo antes en la lista del blog: las del plan o, si ya están puestas, las de la web."""
    planned = {item.post_id: item for item in items if item.kind}
    found = []
    for row in reversed(rows[:position]):
        item = planned.get(row.id)
        found.append(
            RecentCover(item.kind, item.alts[item.kind]) if item
            else RecentCover(kind_of(row.cover_image_url), row.cover_image_alt)
        )
    return found


def _generate(item: Item, row, covers: CoverGenerator, download, directory: Path, recent: list[RecentCover]) -> None:
    folder = directory / item.slug
    folder.mkdir(exist_ok=True)
    if item.old_url:  # antes de gastar: sin copia de la anterior no se sigue
        (folder / "anterior.webp").write_bytes(download(item.old_url))
    names, urls = _products(row.content)
    photos = []
    for url in urls[:_MAX_PHOTOS]:
        try:
            photos.append(download(url))
        except Exception:  # noqa: BLE001 — solo ayuda a dibujar el producto
            logger.warning("%s: no se pudo bajar la foto de producto %s", item.slug, url)
    result = covers.generate(make_brief(row.title, row.slug, row.excerpt, names, photos, recent))
    for cover in (result.best, *result.others):
        (folder / f"{cover.kind}.webp").write_bytes(to_cover_webp(cover.image))
        item.alts[cover.kind] = cover.alt
    item.kind = result.best.kind


def _write_sheet(directory: Path, items: list[Item]) -> None:
    """`revision.html`: la portada anterior y las tres nuevas de cada artículo, para revisarlas de un vistazo."""
    rows = []
    for item in items:
        figures = ['<figure><img src="{0}/anterior.webp"><figcaption>anterior</figcaption></figure>'.format(item.slug)]
        figures += [
            f'<figure class="{"elegida" if kind == item.kind else ""}"><img loading="lazy" src="{item.slug}/{kind}.webp">'
            f"<figcaption>{kind}{' (elegida)' if kind == item.kind else ''}: {html.escape(alt)}</figcaption></figure>"
            for kind, alt in item.alts.items()
        ]
        error = f"<p>{html.escape(item.error)}</p>" if item.error else ""
        rows.append(f"<h2>{html.escape(item.title)}</h2><code>{item.slug}</code>{error}<div>{''.join(figures)}</div>")
    (directory / "revision.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Portadas</title><style>body{font-family:sans-serif;background:#0b1220;'
        "color:#eee}div{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}figure{margin:0}"
        "img{width:100%;border-radius:6px}.elegida img{outline:4px solid #22d3ee}</style>" + "".join(rows),
        encoding="utf-8",
    )


async def apply(
    session: AsyncSession,
    store: ImageStore,
    directory: Path,
    *,
    skip: Collection[str] = (),
    choose: Mapping[str, str] | None = None,
) -> list[str]:
    """Publica el plan revisado, un artículo por transacción. Repetible: lo ya subido no
    se vuelve a subir. `choose`: {slug: variante}, para cambiar la elegida, también después."""
    items = read_plan(directory)
    for slug, kind in (choose or {}).items():
        item = next((item for item in items if item.slug == slug), None)
        if item is None or kind not in item.alts:
            raise ValueError(f"el plan no tiene la variante «{kind}» de «{slug}»")
        item.kind = kind
    _write_plan(directory, items)
    report = []
    for item in items:
        if item.error or item.slug in skip:
            continue
        for kind in item.alts:
            if kind not in item.urls:
                data = (directory / item.slug / f"{kind}.webp").read_bytes()
                item.urls[kind] = store.upload(cover_path(item.slug, kind), data, "image/webp")
                _write_plan(directory, items)  # antes de tocar el artículo: `undo` lo necesita
        report.append(await _swap(session, item, back=False))
    return report


async def undo(session: AsyncSession, directory: Path, slugs: Collection[str] = ()) -> list[str]:
    return [
        await _swap(session, item, back=True)
        for item in read_plan(directory)
        if item.urls and (not slugs or item.slug in slugs)
    ]


async def _swap(session: AsyncSession, item: Item, *, back: bool) -> str:
    post = (
        await session.execute(
            select(BlogPost).where(BlogPost.id == item.post_id).with_for_update().execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    ours = set(item.urls.values())
    target = item.old_url if back else item.urls[item.kind]
    if post is None:
        outcome = "el artículo ya no existe"
    elif post.cover_image_url == target:
        outcome = "nada que cambiar"
    elif post.cover_image_url not in (ours if back else ours | {item.old_url}):
        outcome = "NO se toca: alguien ha cambiado la portada después"
    else:
        # Lo que se haya editado a mano entre medias (alt, imagen para compartir) se respeta.
        known_alts = {item.old_alt, *item.alts.values()}
        if post.cover_image_alt in known_alts:
            post.cover_image_alt = item.old_alt if back else item.alts[item.kind]
        # Sin imagen propia para compartir, la web usa la portada.
        if post.og_image_url == (None if back else item.old_og):
            post.og_image_url = item.old_og if back else None
        post.cover_image_url = target
        # Cambiar la portada no es actualizar el artículo: se conserva la fecha (ver `recut`).
        flag_modified(post, "updated_at")
        await session.commit()
        return f"{item.slug}: {'portada anterior' if back else f'portada nueva ({item.kind})'}"
    await session.rollback()
    return f"{item.slug}: {outcome}"
