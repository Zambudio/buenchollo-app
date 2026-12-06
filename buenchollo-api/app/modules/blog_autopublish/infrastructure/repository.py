from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.blog_autopublish.domain.models import BlogDriveImport


class DriveImportRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def known_folder_ids(self) -> set[str]:
        result = await self.session.execute(select(BlogDriveImport.drive_folder_id))
        return set(result.scalars().all())

    async def get_by_folder(self, folder_id: str) -> BlogDriveImport | None:
        result = await self.session.execute(
            select(BlogDriveImport).where(BlogDriveImport.drive_folder_id == folder_id)
        )
        return result.scalars().first()

    async def list_by_status(self, statuses: tuple[str, ...]) -> list[BlogDriveImport]:
        result = await self.session.execute(
            select(BlogDriveImport).where(BlogDriveImport.status.in_(statuses)).order_by(BlogDriveImport.created_at)
        )
        return list(result.scalars().all())

    async def list_recent(self, limit: int = 50) -> list[BlogDriveImport]:
        result = await self.session.execute(
            select(BlogDriveImport).order_by(BlogDriveImport.updated_at.desc()).limit(limit)
        )
        return list(result.scalars().all())

    async def scheduled_between(self, start: datetime, end: datetime) -> bool:
        result = await self.session.execute(
            select(BlogDriveImport.id).where(
                BlogDriveImport.scheduled_for >= start, BlogDriveImport.scheduled_for < end
            )
        )
        return result.first() is not None

    async def save(self, record: BlogDriveImport) -> BlogDriveImport:
        self.session.add(record)
        await self.session.flush()
        return record
