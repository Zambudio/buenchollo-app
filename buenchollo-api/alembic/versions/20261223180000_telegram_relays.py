"""Encargos de publicación en el canal principal con el mensajero (ADR-031).

Tabla nueva y vacía: no toca datos. Antes de volver al código anterior hay que deshacerla con
`alembic downgrade 20261223150000`: ese código no conoce la revisión y Alembic falla al arrancar.

Revision ID: 20261223180000
Revises: 20261223150000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261223180000"
down_revision = "20261223150000"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telegram_relays",
        sa.Column("key", sa.String(120), primary_key=True),
        sa.Column("channel_id", sa.String(100), nullable=False),
        sa.Column("content", sa.String(80), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("reason", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_telegram_relays_open", "telegram_relays", ["channel_id", "content"], unique=True,
        postgresql_where=sa.text("state IN ('llamando', 'bot_enviando', 'dudoso')"),
    )
    op.create_index("ix_telegram_relays_content", "telegram_relays", ["channel_id", "content", "closed_at"])
    # Sin políticas: solo la API (conexión directa) la lee.
    op.execute("ALTER TABLE public.telegram_relays ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("telegram_relays")
