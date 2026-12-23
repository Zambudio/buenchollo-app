"""Tablas del buscador en otras tiendas (ADR-032)."""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class StoreSearchCache(Base):
    """Respuesta de Amazon ya filtrada. Su licencia deja guardarla 24 h como mucho
    (precios, 1 h) y no las imágenes: aquí solo va el enlace a la foto."""

    __tablename__ = "store_search_cache"

    query: Mapped[str] = mapped_column(String(120), primary_key=True)
    offers: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StoreSearchClick(Base):
    """Clics por tienda y día: sin IP, usuario, sesión, hora ni producto."""

    __tablename__ = "store_search_clicks"

    click_date: Mapped[date] = mapped_column(Date, primary_key=True)
    store: Mapped[str] = mapped_column(String(40), primary_key=True)
    clicks: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
