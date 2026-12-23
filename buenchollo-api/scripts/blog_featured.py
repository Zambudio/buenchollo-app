"""Limpieza única de los artículos destacados del blog (diciembre de 2026).

El publicador marcaba como destacado lo que decía la ficha de Drive. Este script deja
marcados solo los tres de `KEEP` y desmarca los demás, también borradores y
programados. No cambia `updated_at`: destacar no es editar.

Uso (desde buenchollo-api/, con el .env cargado):

    python scripts/blog_featured.py                              # simulación: solo lee
    python scripts/blog_featured.py --apply --backup <copia>.json
    python scripts/blog_featured.py --undo --backup <copia>.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import or_, select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.jobs import job_session  # noqa: E402
from app.modules.blog.domain.models import BlogPost  # noqa: E402

KEEP = (
    "mejores-sistemas-wifi-mesh-7-2026",
    "destructoras-papel",
    "los-mejores-altavoces-bluetooth-resistentes-al-agua-de-2026",
)


@dataclass(frozen=True)
class Change:
    id: str
    slug: str
    status: str
    to: bool  # cómo queda la marca; antes estaba al revés


async def plan(session: AsyncSession, *, lock: bool = False) -> list[Change]:
    query = (
        select(BlogPost.id, BlogPost.slug, BlogPost.status, BlogPost.is_featured)
        .where(or_(BlogPost.is_featured, BlogPost.slug.in_(KEEP)))
        .order_by(BlogPost.slug)
    )
    rows = (await session.execute(query.with_for_update() if lock else query)).all()
    missing = set(KEEP) - {row.slug for row in rows}
    if missing:
        raise SystemExit(f"No se cambia nada: no existe {', '.join(sorted(missing))}")
    return [
        Change(row.id, row.slug, row.status, row.slug in KEEP) for row in rows if row.is_featured != (row.slug in KEEP)
    ]


async def _mark(session: AsyncSession, post_id: str, featured: bool) -> bool:
    """Cambia la marca si aún está al revés. `updated_at` se reescribe igual para que
    no salte el `onupdate` del modelo."""
    result = await session.execute(
        update(BlogPost)
        .where(BlogPost.id == post_id, BlogPost.is_featured.is_(not featured))
        .values(is_featured=featured, updated_at=BlogPost.updated_at)
    )
    return result.rowcount == 1


async def apply(session: AsyncSession, backup: Path) -> list[Change]:
    changes = await plan(session, lock=True)
    if not changes:
        return []
    backup.parent.mkdir(parents=True, exist_ok=True)
    with backup.open("x", encoding="utf-8") as file:  # «x»: nunca pisa una copia anterior
        json.dump([asdict(change) for change in changes], file, ensure_ascii=False, indent=2)
    for change in changes:
        await _mark(session, change.id, change.to)
    return changes


async def undo(session: AsyncSession, backup: Path) -> list[Change]:
    """Devuelve la marca anterior, salvo si alguien la ha cambiado después."""
    changes = [Change(**row) for row in json.loads(backup.read_text(encoding="utf-8"))]
    return [change for change in changes if await _mark(session, change.id, not change.to)]


async def _run(args: argparse.Namespace) -> None:
    async with job_session(get_settings()) as session:
        if args.undo:
            changes, title = await undo(session, args.backup), "Deshecho"
        elif args.apply:
            changes, title = await apply(session, args.backup), f"Aplicado (copia en {args.backup})"
        else:
            changes, title = await plan(session), "Simulación, no se ha escrito nada"
        await session.commit()
    for change in changes:
        featured = change.to != args.undo
        print(f"{'MARCAR   ' if featured else 'DESMARCAR'} {change.status:9} {change.slug}")
    print(f"{title}: {len(changes)} artículos" if changes else "Nada que cambiar")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Escribe los cambios (sin esto, solo simula)")
    mode.add_argument("--undo", action="store_true", help="Devuelve las marcas de la copia")
    parser.add_argument("--backup", type=Path, help="Copia JSON: la crea --apply y la lee --undo")
    args = parser.parse_args()
    if (args.apply or args.undo) and not args.backup:
        parser.error("--apply y --undo necesitan --backup")
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
