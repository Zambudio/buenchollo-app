from datetime import datetime

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.telegram.domain.models import TelegramPublication


class TelegramPublicationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, publication: TelegramPublication) -> TelegramPublication:
        self.session.add(publication)
        await self.session.flush()
        return publication

    async def list_for_deal(self, deal_id: str, limit: int = 20) -> list[TelegramPublication]:
        result = await self.session.execute(
            select(TelegramPublication)
            .where(TelegramPublication.deal_id == deal_id)
            .order_by(TelegramPublication.sent_at.desc())
            .limit(limit)
        )
        return list(result.scalars())

    async def latest_in_channel(self, deal_id: str, channel_id: str) -> TelegramPublication | None:
        result = await self.session.execute(
            select(TelegramPublication)
            .where(TelegramPublication.deal_id == deal_id, TelegramPublication.channel_id == channel_id)
            .order_by(TelegramPublication.sent_at.desc())
            .limit(1)
        )
        return result.scalars().first()

    async def exists_since(self, channel_id: str, source: str, since: datetime) -> bool:
        return bool(await self.session.scalar(select(exists().where(
            TelegramPublication.channel_id == channel_id, TelegramPublication.source == source,
            TelegramPublication.sent_at >= since,
        ))))
