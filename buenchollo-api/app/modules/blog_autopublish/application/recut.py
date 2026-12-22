"""Rehacer recortes malos de artículos ya publicados o programados.

En dos pasos, para que se publique justo lo que se ha revisado:

1. `plan` (simulación): vuelve a bajar la foto de Amazon, la recorta con el
   método actual y deja en una carpeta el original, lo publicado y lo nuevo de
   cada foto que cambiaría. No escribe en la base de datos ni en Storage. El plan
   se guarda foto a foto: si se corta, al repetirlo sigue por donde iba.
2. `apply`: sube lo nuevo con otro nombre (las URL llevan un año de caché) y
   cambia la dirección en el artículo. El archivo anterior no se borra.

`undo` devuelve las direcciones anteriores sin tocar el resto del artículo."""

from __future__ import annotations

import copy
import json
import os
import re
import uuid
from collections.abc import Callable, Collection, Iterator
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.modules.blog.domain.models import BlogPost
from app.modules.blog.domain.utils import slugify
from app.modules.blog_autopublish.domain.ports import (
    BackgroundRemover,
    CutoutUnavailableError,
    ImageStore,
    ProductCatalog,
)

_STATUSES = ("published", "scheduled")
_OURS = "/blog-images/autopublish/"  # las fotos subidas a mano no se tocan
_ASIN = re.compile(r"/dp/([A-Z0-9]{10})")
_PLAN = "plan.json"
_FACTS_BATCH = 10


@dataclass
class Item:
    post_id: str
    slug: str
    name: str
    asin: str
    old_url: str
    method: str  # cómo sale con el método actual, o por qué no se puede rehacer
    folder: str | None = None  # original, actual y nuevo; None: no cambia
    new_url: str | None = None  # solo tras aplicar


# ── documento del editor ─────────────────────────────────────────────────────


def _nodes(node) -> Iterator[dict]:
    if isinstance(node, dict):
        yield node
        for child in node.get("content") or []:
            yield from _nodes(child)


def product_photos(content: dict) -> list[tuple[str, str, str]]:
    """(nombre, ASIN, URL) de cada ficha de producto con foto del publicador."""
    found = []
    for node in _nodes(content):
        attrs = node.get("attrs") or {}
        url = attrs.get("image_url") or ""
        asin = _ASIN.search(attrs.get("affiliate_url") or "")
        if node.get("type") == "productRecommendation" and _OURS in url and asin:
            found.append((attrs.get("name") or asin[1], asin[1], url))
    return list(dict.fromkeys(found))


def swap_urls(content: dict, urls: dict[str, str]) -> tuple[dict, set[str]]:
    """Copia del documento con las URL cambiadas (foto y ficha) y cuáles estaban."""
    result, seen = copy.deepcopy(content), set()
    for node in _nodes(result):
        attrs = node.get("attrs") or {}
        key = {"image": "src", "productRecommendation": "image_url"}.get(node.get("type"))
        if key and attrs.get(key) in urls:
            seen.add(attrs[key])
            attrs[key] = urls[attrs[key]]
    return result, seen


# ── plan en disco ────────────────────────────────────────────────────────────


def read_plan(directory: Path) -> list[Item]:
    return [Item(**item) for item in json.loads((directory / _PLAN).read_text(encoding="utf-8"))]


def _write_json(path: Path, data) -> None:
    """Entero o nada: con el nombre definitivo nunca hay un archivo a medias."""
    partial = path.with_name(path.name + ".partial")
    with partial.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.flush()
        os.fsync(file.fileno())
    os.replace(partial, path)


def _write_plan(directory: Path, items: list[Item]) -> None:
    _write_json(directory / _PLAN, [asdict(item) for item in items])


# ── casos de uso ─────────────────────────────────────────────────────────────


async def plan(
    session: AsyncSession,
    catalog: ProductCatalog,
    remover: BackgroundRemover,
    download: Callable[[str], bytes],
    directory: Path,
    *,
    slugs: Collection[str] = (),
    include: Collection[str] = (),
) -> list[Item]:
    """`download(url)` baja lo publicado. `include`: ASIN que se rehacen aunque
    el recorte normal no pierda nada (p. ej. manchas vistas a ojo)."""
    items = read_plan(directory) if (directory / _PLAN).exists() else []
    if any(item.new_url for item in items):
        raise FileExistsError(f"el plan de {directory} ya se ha aplicado: usa otra carpeta")
    # Lo que dio error, o ahora se fuerza con `include`, se repite.
    items = [
        item for item in items if not item.method.startswith("error") and (item.folder or item.asin not in include)
    ]
    done = {(item.post_id, item.old_url) for item in items}
    query = select(BlogPost).where(BlogPost.status.in_(_STATUSES)).order_by(BlogPost.published_at, BlogPost.slug)
    if slugs:
        query = query.where(BlogPost.slug.in_(slugs))
    photos = [
        (post.id, post.slug, *photo)
        for post in (await session.execute(query)).scalars()
        for photo in product_photos(post.content)
        if (post.id, photo[2]) not in done
    ]
    await session.rollback()  # sin transacción abierta durante el recorte, que es lento

    asins = sorted({asin for *_, asin, _url in photos})
    sources = {
        fact.asin: fact.image_url
        for start in range(0, len(asins), _FACTS_BATCH)
        for fact in catalog.facts(asins[start : start + _FACTS_BATCH])
    }
    directory.mkdir(parents=True, exist_ok=True)
    for post_id, slug, name, asin, url in photos:
        item = Item(post_id, slug, name, asin, url, method="")
        try:
            _recut(item, sources.get(asin), catalog, remover, download, directory, asin in include)
        except CutoutUnavailableError:
            raise  # fallarían todas: lo hecho queda en el plan
        except Exception as exc:  # noqa: BLE001 — se informa y se sigue con la siguiente
            item.method = f"error: {type(exc).__name__}: {str(exc)[:150]}"
        items.append(item)
        _write_plan(directory, items)
    return items


def _recut(item: Item, source: str | None, catalog, remover, download, directory: Path, forced: bool) -> None:
    from app.modules.blog_autopublish.infrastructure.cutout import Method, cut_out
    from app.modules.blog_autopublish.infrastructure.image_tools import product_canvas

    photo = catalog.download_image(source) if source else None
    if photo is None:
        item.method = "sin foto en Amazon: revísala a mano"
        return
    cutout = cut_out(photo, remover.mask)
    item.method = cutout.method.value
    if cutout.method is Method.CUTOUT and not forced:
        return
    folder = Path(item.slug) / f"{slugify(item.name)}-{item.asin}"
    current = download(item.old_url)
    new = product_canvas(cutout.image)
    (directory / folder).mkdir(parents=True, exist_ok=True)
    (directory / folder / "original").write_bytes(photo)
    (directory / folder / "actual.webp").write_bytes(current)
    (directory / folder / "nuevo.webp").write_bytes(new)
    item.folder = folder.as_posix()


async def apply(session: AsyncSession, store: ImageStore, directory: Path, skip: Collection[str] = ()) -> list[str]:
    """Aplica el plan revisado, un artículo por transacción. Repetible: lo ya
    aplicado no se vuelve a subir ni a cambiar."""
    items = read_plan(directory)
    report = []
    chosen = [item for item in items if item.folder and item.asin not in skip]
    for post_id in dict.fromkeys(item.post_id for item in chosen):
        group = [item for item in chosen if item.post_id == post_id]
        for item in group:
            if item.new_url is None:
                path = f"autopublish/{item.slug}/{slugify(item.name)}-{uuid.uuid4().hex[:10]}.webp"
                item.new_url = store.upload(path, (directory / item.folder / "nuevo.webp").read_bytes(), "image/webp")
                _write_plan(directory, items)  # antes de tocar el artículo: `undo` lo necesita
        report.append(await _swap(session, post_id, {i.old_url: i.new_url for i in group}, directory))
    return report


async def undo(session: AsyncSession, directory: Path) -> list[str]:
    applied = [item for item in read_plan(directory) if item.new_url]
    return [
        await _swap(session, post_id, {i.new_url: i.old_url for i in applied if i.post_id == post_id}, directory)
        for post_id in dict.fromkeys(item.post_id for item in applied)
    ]


async def _swap(session: AsyncSession, post_id: str, urls: dict[str, str], directory: Path) -> str:
    post = (
        await session.execute(
            select(BlogPost)
            .where(BlogPost.id == post_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if post is None:
        await session.rollback()
        return f"{post_id}: el artículo ya no existe"
    content, seen = swap_urls(post.content, urls)
    slug = post.slug
    if not seen:
        await session.rollback()
        return f"{slug}: nada que cambiar"
    moment = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    copies = directory / "copias"
    copies.mkdir(exist_ok=True)
    _write_json(copies / f"{slug}-{moment}.json", {"id": post.id, "slug": slug, "content": post.content})
    post.content = content
    # Cambiar una foto no es actualizar el artículo (la fecha sale en la web y en el
    # sitemap): se reescribe la misma fecha para que no salte el `onupdate`.
    flag_modified(post, "updated_at")
    await session.commit()
    return f"{slug}: {len(seen)} foto(s) cambiadas"

