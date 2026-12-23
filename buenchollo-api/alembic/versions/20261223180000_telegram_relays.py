"""Encargos de publicación en el canal principal con el mensajero (ADR-031).

Tablas nuevas y vacías: no tocan datos y pueden quedarse si se vuelve atrás.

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
        sa.Column("service_base", sa.String(64), nullable=True),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("reason", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "uq_telegram_relays_open", "telegram_relays", ["channel_id", "content"], unique=True,
        postgresql_where=sa.text("state IN ('llamando', 'bot_enviando')"),
    )
    op.create_index("ix_telegram_relays_content", "telegram_relays", ["channel_id", "content", "updated_at"])
    op.create_table(
        "telegram_doubts",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("channel_kind", sa.String(16), nullable=False),
        sa.Column("deal_id", sa.Uuid(), sa.ForeignKey("deals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("relay_key", sa.String(120), nullable=True, unique=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pendiente"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Sin políticas: solo la API (conexión directa) las lee.
    op.execute("ALTER TABLE public.telegram_relays ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.telegram_doubts ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("telegram_doubts")
    op.drop_table("telegram_relays")
