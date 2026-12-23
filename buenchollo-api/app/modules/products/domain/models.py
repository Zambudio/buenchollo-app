"""Estado compartido de la cuota de Amazon (ADR-032)."""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AmazonApiState(Base):
    """Una sola fila (id = 1): el turno común de todas las llamadas a la Creators
    API y el tope propio del buscador en otras tiendas."""

    __tablename__ = "amazon_api_state"
    __table_args__ = (CheckConstraint("id = 1", name="ck_amazon_api_state_single_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Cuándo puede salir la siguiente llamada, de cualquier proceso.
    next_call_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    search_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    search_calls_day: Mapped[date | None] = mapped_column(Date, nullable=True)
    search_backoff_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    search_backoff_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
