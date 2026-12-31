import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Computed, String, Integer, Numeric, ForeignKey, DateTime, JSON, Uuid, SmallInteger, UniqueConstraint, Index, select, text
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship
from sqlalchemy.sql import func
from app.core.database import Base
from app.core.text import normalized_sql

# Importar Profile para que SQLAlchemy registre la tabla 'profiles' antes de resolver la FK created_by
import app.modules.users.domain.models  # noqa: F401
# FK product_id / listing_id al catálogo permanente
from app.modules.catalog.domain.models import ProductListing
# FK affiliate_program_id al registro de programas de afiliación
import app.modules.affiliates.domain.models  # noqa: F401

class Deal(Base):
    __tablename__ = "deals"
    __table_args__ = (
        Index("ix_deals_status_published_at", "status", "published_at"),
        Index("ix_deals_status_temperature", "status", "temperature"),
        Index("ix_deals_status_first_published_at", "status", "first_published_at"),
        Index("uq_deals_external_id", "external_id", unique=True, postgresql_where=text("external_id IS NOT NULL")),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4()))
    title: Mapped[str] = mapped_column(String, nullable=False)
    slug: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    short_description: Mapped[str | None] = mapped_column(String, nullable=True)
    
    current_price: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    previous_price: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    discount_percentage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    savings_amount: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    
    image_url: Mapped[str | None] = mapped_column(String, nullable=True)
    images: Mapped[list[str]] = mapped_column(JSON, default=list)
    
    affiliate_url: Mapped[str] = mapped_column(String, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String, nullable=True)
    
    status: Mapped[str] = mapped_column(String, default="active")
    source: Mapped[str] = mapped_column(String, default="manual")
    
    temperature: Mapped[int] = mapped_column(Integer, default=0)
    votes_up: Mapped[int] = mapped_column(Integer, default=0)
    votes_down: Mapped[int] = mapped_column(Integer, default=0)
    click_count: Mapped[int] = mapped_column(Integer, default=0)
    comment_count: Mapped[int] = mapped_column(Integer, default=0)
    favorite_count: Mapped[int] = mapped_column(Integer, default=0)
    
    brand: Mapped[str | None] = mapped_column(String, nullable=True)
    # Título y marca normalizados para el buscador (ADR-030): los calcula PostgreSQL al
    # guardar. `deferred`: solo se usa en el WHERE, no viaja con cada chollo.
    search_text: Mapped[str | None] = mapped_column(
        String,
        Computed(normalized_sql("title || ' ' || coalesce(brand, '')"), persisted=True),
        deferred=True,
    )
    shipping_info: Mapped[str | None] = mapped_column(String, nullable=True)
    external_id: Mapped[str | None] = mapped_column(String, nullable=True)
    duplicate_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    show_keepa_chart: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    coupon_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    canonical_url: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    # Borrador del post de Telegram (se edita en el admin; lo enviado queda en telegram_publications).
    telegram_text: Mapped[str | None] = mapped_column(String, nullable=True)

    # Catálogo permanente: la oferta ya no se borra, cambia de estado. Guarda por
    # qué terminó, el precio con el que se publicó/reactivó por última vez
    # (`offer_price`, referencia de las reglas de oferta) y el antispam del
    # aviso al canal Admin.
    product_id: Mapped[str | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), type_=Uuid(as_uuid=False), nullable=True, index=True)
    listing_id: Mapped[str | None] = mapped_column(ForeignKey("product_listings.id", ondelete="SET NULL"), type_=Uuid(as_uuid=False), nullable=True, index=True)
    offer_end_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    offer_price: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    last_price_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    admin_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    admin_notified_price: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    # Borrador aparcado por el sistema (programación cancelada por precio o
    # stock): la revisión diaria lo vuelve a consultar y lo publica como «Sin
    # oferta» o «Activo». Vocabulario de offer_end_reason. None = no aparcado
    # (los borradores manuales nunca se publican solos).
    parked_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # Terminó por fecha antes de que la revisión devolviera esos chollos a la web: la
    # primera vez que se compruebe en la tienda vuelve, si cumple, sin alertas ni canales.
    # La marca la pone la migración y la quita esa comprobación.
    backlog_return: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    # Volvió a la web después de terminar por fecha. Lo propuesto a la cola de los canales
    # antes de esto ya no vale, y lo que no entró esa noche no se propone después.
    web_only_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Importación desde redes de afiliación (Awin / Tradedoubler). Procedencia y
    # antigüedad del dato, y qué significa el precio "antes" y con qué evidencia:
    # sin evidencia válida el chollo puede guardarse como borrador pero no publicarse.
    affiliate_program_id: Mapped[str | None] = mapped_column(
        ForeignKey("affiliate_programs.id", ondelete="SET NULL"), type_=Uuid(as_uuid=False), nullable=True
    )
    data_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    data_provider_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    data_imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    price_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    price_reference_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    price_reference_evidence: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Valores tal como llegaron en la última importación: al reimportar se
    # compara con ellos para no pisar en silencio lo que se editó a mano.
    import_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Diferida y como subconsulta: cargar aquí el `ProductListing` a medias rompería a
    # quien luego lo pida entero en la misma sesión.
    listing_availability = column_property(
        select(ProductListing.availability).where(ProductListing.id == listing_id).scalar_subquery(), deferred=True
    )

    # Foreign keys
    category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), type_=Uuid(as_uuid=False), nullable=True)
    subcategory_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), type_=Uuid(as_uuid=False), nullable=True)
    store_id: Mapped[str | None] = mapped_column(ForeignKey("stores.id", ondelete="SET NULL"), type_=Uuid(as_uuid=False), nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("profiles.user_id", ondelete="SET NULL"), type_=Uuid(as_uuid=False), nullable=True)
    
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc))
    # Primera vez que el chollo salió publicado. A diferencia de `published_at`
    # (que se renueva al reactivarlo), no cambia nunca: decide qué chollos son
    # «de la semana». La rellena un trigger de la BD (deals_set_first_published_at)
    # al pasar a `active`, cubra el camino que cubra (ORM o API de Supabase).
    first_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), default=lambda: datetime.now(timezone.utc))

    # Relationships
    category = relationship("Category", foreign_keys=[category_id])
    subcategory = relationship("Category", foreign_keys=[subcategory_id])
    store = relationship("Store")
    author = relationship(
        "Profile",
        primaryjoin="Deal.created_by == Profile.user_id",
        foreign_keys="Deal.created_by",
        viewonly=True,
        # Solo se serializa vía `public_author`: si una query futura olvida el
        # selectinload, que falle en los tests en vez de un lazy-load async.
        lazy="raise_on_sql",
    )

    @property
    def availability(self) -> str | None:
        """Si la tienda lo tenía en la última comprobación. None si no se ha cargado."""
        return self.__dict__.get("listing_availability")

    @property
    def public_author(self):
        return self.author if self.source == "community" else None


class DealVote(Base):
    __tablename__ = "deal_votes"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, server_default=func.gen_random_uuid())
    deal_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("deals.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), nullable=False)
    vote: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("deal_id", "user_id"),)


class Favorite(Base):
    __tablename__ = "favorites"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, server_default=func.gen_random_uuid())
    deal_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("deals.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    deal = relationship("Deal")

    __table_args__ = (UniqueConstraint("deal_id", "user_id"),)
