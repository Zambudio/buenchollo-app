"""Publicador automático del blog: registro de carpetas de Drive procesadas.

Una fila por carpeta de «Sin publicar» que el publicador ya ha tratado (o está
tratando: la fila `in_progress` es la reserva que impide importarla dos veces),
con el post que creó y su estado. Garantiza que una carpeta nunca se publica dos veces
aunque no se haya podido mover a «Publicados».

Revision ID: 20261207120000
Revises: 20261206120000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261207120000"
down_revision = "20261206120000"
branch_labels = None
depends_on = None

_UUID = sa.UUID(as_uuid=False)


def upgrade() -> None:
    op.create_table(
        "blog_drive_imports",
        sa.Column("id", _UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("drive_folder_id", sa.String(128), nullable=False, unique=True),
        sa.Column("folder_name", sa.String(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("post_id", _UUID, sa.ForeignKey("blog_posts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("missing", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("notes", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column("moved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('in_progress', 'scheduled', 'needs_review', 'duplicate', 'moving', 'published', 'error')",
            name="ck_blog_drive_imports_status",
        ),
    )
    # Reserva: dos pasadas a la vez no pueden ocupar el mismo hueco de publicación.
    op.create_index(
        "ux_blog_drive_imports_slot_in_progress",
        "blog_drive_imports",
        ["scheduled_for"],
        unique=True,
        postgresql_where=sa.text("status = 'in_progress'"),
    )
    # Sin políticas: solo la API (conexión directa) la lee.
    op.execute("ALTER TABLE public.blog_drive_imports ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("blog_drive_imports")
