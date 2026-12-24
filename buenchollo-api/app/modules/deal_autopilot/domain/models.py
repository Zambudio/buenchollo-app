"""Tablas del publicador automático de chollos (ADR-029)."""

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, DateTime, Float, Index, Integer, Numeric, String, Text, Uuid, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.core.database import Base

MODE_OFF, MODE_TEST, MODE_LIVE = "off", "test", "live"

READY, RESERVED, PUBLISHED, DISCARDED = "ready", "reserved", "published", "discarded"

# De dónde viene un candidato: de la búsqueda, de un chollo del dueño que vuelve a
# bajar o de uno que programó y no llegó a salir (ADR-033).
FROM_SEARCH, RETURNED, UNSENT = "search", "returned", "unsent"


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AutopilotState(Base):
    """Una sola fila (id = 1): interruptor, contadores y salud."""

    __tablename__ = "autopilot_state"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_autopilot_state_single_row"),
        CheckConstraint("mode IN ('off', 'test', 'live')", name="ck_autopilot_state_mode"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mode: Mapped[str] = mapped_column(String(8), nullable=False, default=MODE_OFF, server_default=MODE_OFF)
    mode_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mode_changed_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    # Marcas admitidas, editables desde el panel (NULL: la lista de fábrica).
    brands: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    target_cursor: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Ritmo vigente (15, 30 o 60): se recuerda para no oscilar.
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60, server_default="60")
    # Última vez que se cargó la cola (NULL: hay que volver a mirarla) y cuántos quedaban.
    queue_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    queue_left: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    amazon_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    amazon_calls_day: Mapped[date | None] = mapped_column(Date, nullable=True)
    amazon_backoff_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    amazon_backoff_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    test_sent: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_discovery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_failure: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # El fallo abierto es de envío: poder seguir programando no lo arregla.
    failing_to_send: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    incident_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AutopilotCandidate(Base):
    """Cola de chollos encontrados que han pasado los filtros."""

    __tablename__ = "autopilot_candidates"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ready', 'reserved', 'published', 'discarded')", name="ck_autopilot_candidates_status"
        ),
        CheckConstraint("origin IN ('search', 'returned', 'unsent')", name="ck_autopilot_candidates_origin"),
        Index("ix_autopilot_candidates_ready", "score", postgresql_where=text("status = 'ready'")),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4()))
    asin: Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    parent_asin: Mapped[str | None] = mapped_column(String(10), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    raw_title: Mapped[str] = mapped_column(Text, nullable=False)
    title_keys: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'"))
    brand: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Vendedor de la oferta cuando se encontró, gestionada por Amazon.
    seller_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target: Mapped[str] = mapped_column(String(40), nullable=False)
    # Categoría raíz de la web (slug): para no publicar dos seguidos de la misma.
    family: Mapped[str] = mapped_column(String(60), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    previous_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    discount_pct: Mapped[int] = mapped_column(Integer, nullable=False)
    basis_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default=READY, server_default=READY)
    discard_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Textos, categoría y hashtags ya preparados por la IA.
    copy: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    scheduled_deal_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    origin: Mapped[str] = mapped_column(String(12), nullable=False, default=FROM_SEARCH, server_default=FROM_SEARCH)
    # Solo los que vuelven: su ficha, cuándo entraron en la cola, cuándo se publicaron y
    # hasta qué precio pueden salir.
    deal_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    proposed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    max_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    test_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=_now, onupdate=_now
    )


class AutopilotProduct(Base):
    """Lo que se sabe de cada ASIN: su producto padre, el resumen de precios
    vistos (un dato por día, sin guardar cada lectura) y los filtros que no pasó."""

    __tablename__ = "autopilot_products"
    __table_args__ = (Index("ix_autopilot_products_last_seen", "last_seen_on"),)

    asin: Mapped[str] = mapped_column(String(10), primary_key=True)
    # Cadena vacía: consultado y sin padre. NULL: todavía no se sabe.
    parent_asin: Mapped[str | None] = mapped_column(String(10), nullable=True)
    seen_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    min_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    max_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    sum_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    first_seen_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_seen_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    reasons: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=_now, onupdate=_now
    )
