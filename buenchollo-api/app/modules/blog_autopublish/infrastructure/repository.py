import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.application.covers import RECENT_COVERS, RecentCover, recent_cover
from app.modules.blog_autopublish.domain.models import ALERT_KEY, BlogDriveImport


# Una reserva sin terminar y sin renovar desde hace más de esto es de una pasada que
# murió: otra puede quedarse la carpeta. No depende de lo que dure la importación (en el
# peor caso, horas), porque mientras se monta el artículo se renueva cada `CLAIM_RENEWAL`.
CLAIM_TTL = timedelta(minutes=30)
CLAIM_RENEWAL = timedelta(minutes=5)

# La tabla guarda también la fila técnica del aviso de que un servicio no funciona: no es
# una carpeta y ninguna consulta general debe verla.
_IS_FOLDER = BlogDriveImport.drive_folder_id != ALERT_KEY


class DriveImportRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def known_folder_ids(self) -> set[str]:
        stale = datetime.now(timezone.utc) - CLAIM_TTL
        result = await self.session.execute(
            select(BlogDriveImport.drive_folder_id).where(
                _IS_FOLDER,
                or_(BlogDriveImport.status != "in_progress", BlogDriveImport.updated_at >= stale),
            )
        )
        return set(result.scalars().all())

    async def claim(self, folder_id: str, folder_name: str, scheduled_for: datetime | None) -> bool:
        """Reserva la carpeta (y su hueco de publicación) antes de crear nada.
        Se confirma enseguida para que otra pasada la vea: solo una gana el
        UNIQUE de `drive_folder_id` y el índice parcial de `scheduled_for`."""
        stale = datetime.now(timezone.utc) - CLAIM_TTL
        stmt = (
            pg_insert(BlogDriveImport)
            .values(
                id=str(uuid.uuid4()), drive_folder_id=folder_id, folder_name=folder_name,
                status="in_progress", scheduled_for=scheduled_for, missing=[], notes=[],
            )
            .on_conflict_do_update(
                index_elements=[BlogDriveImport.drive_folder_id],
                set_={"status": "in_progress", "scheduled_for": scheduled_for, "updated_at": func.now()},
                where=and_(BlogDriveImport.status == "in_progress", BlogDriveImport.updated_at < stale),
            )
            .returning(BlogDriveImport.id)
        )
        try:
            claimed = (await self.session.execute(stmt)).first() is not None
            await self.session.commit()
        except IntegrityError:
            # Otra pasada ya tiene reservado ese hueco de publicación.
            await self.session.rollback()
            return False
        return claimed

    async def renew_claim(self, folder_id: str) -> None:
        await self.session.execute(
            update(BlogDriveImport)
            .where(BlogDriveImport.drive_folder_id == folder_id, BlogDriveImport.status == "in_progress")
            .values(updated_at=func.now())
            .execution_options(synchronize_session=False)
        )
        await self.session.commit()

    async def release(self, folder_id: str) -> None:
        """Deshace lo que no se confirmó y libera la reserva para reintentarla."""
        await self.session.rollback()
        await self.session.execute(
            delete(BlogDriveImport).where(
                BlogDriveImport.drive_folder_id == folder_id, BlogDriveImport.status == "in_progress"
            )
        )
        await self.session.commit()

    async def claim_alert(self, what: str, reason: str, now: datetime, interval: timedelta) -> bool:
        """¿Toca avisar de que `what` (la IA, Amazon, Drive…) no funciona? Solo una
        pasada lo consigue cada `interval`, salvo que ahora falle otra cosa, aunque haya reinicios o varios procesos a la vez: lo
        decide el UPSERT. Se confirma antes de avisar (como mucho, un aviso)."""
        name = f"(aviso: {what} no funciona)"
        stmt = (
            pg_insert(BlogDriveImport)
            .values(
                id=str(uuid.uuid4()), drive_folder_id=ALERT_KEY, folder_name=name,
                status="error", missing=[reason], notes=[], updated_at=now,
            )
            .on_conflict_do_update(
                index_elements=[BlogDriveImport.drive_folder_id],
                set_={"folder_name": name, "missing": [reason], "updated_at": now},
                where=or_(BlogDriveImport.updated_at <= now - interval, BlogDriveImport.folder_name != name),
            )
            .returning(BlogDriveImport.id)
        )
        claimed = (await self.session.execute(stmt)).first() is not None
        await self.session.commit()
        return claimed

    async def clear_alert(self) -> None:
        """Todo ha vuelto: la próxima caída avisa enseguida."""
        await self.session.execute(delete(BlogDriveImport).where(BlogDriveImport.drive_folder_id == ALERT_KEY))
        await self.session.commit()

    async def claim_move(self, record_id: str, status: str) -> bool:
        """Reserva el movimiento a «Publicados» de una fila que sigue en el
        estado leído (o cuya reserva caducó): solo la pasada que la obtiene
        mueve la carpeta. Una reserva `moving` vigente nunca se quita: solo se
        reclama pasado `CLAIM_TTL` (con el reloj de la BD, dentro del UPDATE).
        Se confirma enseguida para que la otra pasada lo vea."""
        expired_move = and_(
            BlogDriveImport.status == "moving", BlogDriveImport.updated_at < func.now() - CLAIM_TTL
        )
        stmt = (
            update(BlogDriveImport)
            .where(
                BlogDriveImport.id == record_id,
                expired_move if status == "moving" else or_(BlogDriveImport.status == status, expired_move),
            )
            .values(status="moving", updated_at=func.now())
            .returning(BlogDriveImport.id)
            .execution_options(synchronize_session=False)
        )
        claimed = (await self.session.execute(stmt)).first() is not None
        await self.session.commit()
        return claimed

    async def finish_move(self, record_id: str, status: str, moved_at: datetime | None = None) -> None:
        """Cierra la reserva: `published` si se movió o el estado anterior para
        reintentarlo en la siguiente pasada."""
        values = {"status": status, "updated_at": func.now()}
        if moved_at is not None:
            values["moved_at"] = moved_at
        await self.session.execute(
            update(BlogDriveImport)
            .where(BlogDriveImport.id == record_id, BlogDriveImport.status == "moving")
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        await self.session.commit()

    async def get_by_folder(self, folder_id: str) -> BlogDriveImport | None:
        result = await self.session.execute(
            select(BlogDriveImport).where(BlogDriveImport.drive_folder_id == folder_id)
        )
        return result.scalars().first()

    async def list_by_status(self, statuses: tuple[str, ...]) -> list[BlogDriveImport]:
        result = await self.session.execute(
            select(BlogDriveImport)
            .where(_IS_FOLDER, BlogDriveImport.status.in_(statuses))
            .order_by(BlogDriveImport.created_at)
        )
        return list(result.scalars().all())

    async def list_recent(self, limit: int = 50) -> list[BlogDriveImport]:
        result = await self.session.execute(
            select(BlogDriveImport).where(_IS_FOLDER).order_by(BlogDriveImport.updated_at.desc()).limit(limit)
        )
        return list(result.scalars().all())

    async def scheduled_between(self, start: datetime, end: datetime) -> bool:
        """Hay un artículo del blog programado o publicado ese día, sea del
        publicador o puesto a mano en el panel."""
        result = await self.session.execute(
            select(BlogPost.id).where(
                or_(
                    and_(BlogPost.status == "scheduled", BlogPost.scheduled_for >= start, BlogPost.scheduled_for < end),
                    and_(BlogPost.status == "published", BlogPost.published_at >= start, BlogPost.published_at < end),
                )
            ).limit(1)
        )
        return result.first() is not None

    async def recent_covers(self) -> list[RecentCover]:
        """Portadas de los últimos artículos, del más reciente al más antiguo."""
        rows = await self.session.execute(
            select(BlogPost.cover_image_url, BlogPost.cover_image_alt)
            .where(BlogPost.status.in_(("published", "scheduled")))
            .order_by(func.coalesce(BlogPost.published_at, BlogPost.scheduled_for).desc())
            .limit(RECENT_COVERS)
        )
        return [recent_cover(url, alt) for url, alt in rows]

    async def save(self, record: BlogDriveImport) -> BlogDriveImport:
        self.session.add(record)
        await self.session.flush()
        return record
