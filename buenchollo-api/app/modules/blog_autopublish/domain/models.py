import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

# FK a blog_posts: el modelo destino tiene que estar registrado.
import app.modules.blog.domain.models  # noqa: F401
from app.core.database import Base

# Estados del registro de una carpeta de Drive:
# - in_progress: reservada por una pasada que la está importando (nadie más
#   puede crear su post ni ocupar el mismo hueco de publicación).
# - scheduled: post programado (o publicado y aún sin mover la carpeta).
# - needs_review: post en borrador porque falta algo (ver `missing`).
# - duplicate: ya existía un post con ese slug; no se crea otro.
# - moving: una pasada está moviendo la carpeta (reserva; solo una la mueve).
# - published: publicado y carpeta movida a «Publicados».
# - error: la carpeta no se pudo leer (sin Markdown, formato roto…).
IMPORT_STATUSES = ("in_progress", "scheduled", "needs_review", "duplicate", "moving", "published", "error")

# Fila que no es una carpeta: el aviso de que la IA o el quitafondos no funcionan. `updated_at` es la
# hora del último aviso. Va aquí (con el estado `error`, que ya admite el CHECK
# de la tabla) para que lo compartan todos los procesos y sobreviva a reinicios.
ALERT_KEY = "aviso-ia-caida"


class BlogDriveImport(Base):
    """Una carpeta de «Sin publicar» ya procesada: garantiza que nunca se
    publica dos veces aunque la carpeta no se haya podido mover."""

    __tablename__ = "blog_drive_imports"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({', '.join(repr(status) for status in IMPORT_STATUSES)})", name="ck_blog_drive_imports_status"
        ),
        # Dos pasadas a la vez no pueden reservar el mismo hueco de publicación.
        Index(
            "ux_blog_drive_imports_slot_in_progress",
            "scheduled_for",
            unique=True,
            postgresql_where=text("status = 'in_progress'"),
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4()))
    drive_folder_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    folder_name: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    post_id: Mapped[str | None] = mapped_column(
        ForeignKey("blog_posts.id", ondelete="SET NULL"), type_=Uuid(as_uuid=False), nullable=True
    )
    missing: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    moved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        default=lambda: datetime.now(timezone.utc),
    )
