"""Publicaciones enviadas a Telegram: el texto exacto, la imagen, el canal y los
precios del chollo en ese momento. Sirven para reenviar la publicación con el
precio corregido cuando el chollo vuelve a estar en oferta (catálogo permanente)."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.core.database import Base

# FK a deals y profiles: registrar sus tablas antes de resolver las relaciones.
import app.modules.deals.domain.models  # noqa: F401
import app.modules.users.domain.models  # noqa: F401


class TelegramPublication(Base):
    __tablename__ = "telegram_publications"
    __table_args__ = (Index("ix_telegram_publications_deal_sent", "deal_id", "sent_at"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4()))
    deal_id: Mapped[str | None] = mapped_column(
        ForeignKey("deals.id", ondelete="CASCADE"), type_=Uuid(as_uuid=False), nullable=True
    )
    channel_id: Mapped[str] = mapped_column(String(100), nullable=False)
    channel_kind: Mapped[str] = mapped_column(String(16), nullable=False)  # main | admin | other
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # panel | scheduled | weekly
    text: Mapped[str] = mapped_column(Text, nullable=False)
    image_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    price: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    previous_price: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    discount_percentage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sent_by: Mapped[str | None] = mapped_column(
        ForeignKey("profiles.user_id", ondelete="SET NULL"), type_=Uuid(as_uuid=False), nullable=True
    )
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )


# Un envío al canal principal: solo publica quien consigue el paso. Mientras está abierto
# (también si es dudoso y se busca en el canal) nadie más puede publicar lo mismo.
RELAY_CALLING, RELAY_BOT, RELAY_DOUBTFUL = "llamando", "bot_enviando", "dudoso"
RELAY_OPEN = (RELAY_CALLING, RELAY_BOT, RELAY_DOUBTFUL)
# Finales. «fallido»: no salió y quien lo pidió ya lo sabe. «no_salio» y «sin_confirmar»
# se enseñan en el panel y se avisan.
RELAY_SENT, RELAY_FAILED = "enviado", "fallido"
RELAY_NOT_SENT, RELAY_UNKNOWN = "no_salio", "sin_confirmar"
# Así empieza el `content` del resumen semanal; sigue el domingo.
WEEKLY_CONTENT = "resumen:"


class TelegramRelay(Base):
    __tablename__ = "telegram_relays"
    __table_args__ = (
        # Dos claves no pueden estar publicando lo mismo a la vez.
        Index(
            "uq_telegram_relays_open", "channel_id", "content", unique=True,
            postgresql_where=text("state IN ('llamando', 'bot_enviando', 'dudoso')"),
        ),
        Index("ix_telegram_relays_content", "channel_id", "content", "closed_at"),
    )

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(100), nullable=False)
    content: Mapped[str] = mapped_column(String(80), nullable=False)  # producto, chollo o huella del texto
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # panel | scheduled | auto
    message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Siempre con el reloj de la base de datos. `closed_at`: cuándo se supo cómo acabó.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
