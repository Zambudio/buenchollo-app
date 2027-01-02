"""Un artículo del publicador que se programó antes de las portadas ilustradas no sale con
la portada antigua: se retiene, con aviso, hasta que `covers` se la cambie. Los demás salen
igual. Los creados a mano en el panel, o con una portada puesta a mano, no se tocan."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import events
from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.domain.cover_style import is_old_cover
from app.modules.blog_autopublish.domain.models import BlogDriveImport

NOTE = "Retenido: le tocaba salir con la portada antigua"
# El job de publicación pasa cada 5 minutos: un aviso al retenerlo y un recordatorio al día.
REMINDER = timedelta(hours=24)


async def hold_old_covers(session: AsyncSession, due: Sequence[BlogPost]) -> set[str]:
    """Ids de los que no deben publicarse todavía."""
    old = {post.id: (post.slug, post.title) for post in due if is_old_cover(post.cover_image_url)}
    if not old:
        return set()
    records = (
        await session.execute(select(BlogDriveImport).where(BlogDriveImport.post_id.in_(old)))
    ).scalars().all()
    now = datetime.now(timezone.utc)
    alerts = []
    for record in records:
        if NOTE in record.notes and record.updated_at > now - REMINDER:
            continue
        record.notes = [*(note for note in record.notes if note != NOTE), NOTE]
        record.updated_at = now
        slug, title = old[record.post_id]
        alerts.append(
            f"⏸️ Blog: «{title}» no se publica porque aún lleva la portada antigua.\n"
            f"Genera y aplica la nueva con covers --slug {slug} y saldrá solo en los 5 minutos siguientes."
        )
    held = {record.post_id for record in records}
    if alerts:
        await session.commit()  # antes de avisar: como mucho, un aviso
    for text in alerts:
        await events.publish(events.AdminAlert(text=text))
    return held
