"""Publicación automática de chollos (ADR-029).

Solo añade: tres tablas del módulo `deal_autopilot` y columnas nuevas (nulas o
con valor por defecto), así que el código anterior sigue funcionando con este
esquema y se puede volver atrás sin tocar la base de datos.

- `scheduled_deals.origin`: `manual` (todo lo existente) o `auto`.
- `scheduled_deals.claimed_at`: reserva confirmada justo antes de enviar. Tras
  una caída a mitad, la programación se da por publicada y no se reenvía.
- `scheduled_deals.auto_data`: lo que una automática cambiará en un chollo ya
  existente cuando salga, y su programación anterior por si no sale.
- `*_posts.sending_at`: la misma reserva en las colas de redes.

Revision ID: 20261222120000
Revises: 20261210120000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261222120000"
down_revision = "20261210120000"
branch_labels = None
depends_on = None

_UUID = sa.UUID(as_uuid=False)
_TS = sa.DateTime(timezone=True)
_NETWORK_QUEUES = ("facebook_posts", "instagram_posts", "whatsapp_posts")


def _json(name: str, default: str | None = "[]") -> sa.Column:
    if default is None:
        return sa.Column(name, postgresql.JSONB(), nullable=True)
    return sa.Column(name, postgresql.JSONB(), nullable=False, server_default=sa.text(f"'{default}'::jsonb"))


# Si otra transacción tiene ocupada una tabla, mejor fallar que esperar: la espera
# dejaría en cola todas las lecturas. Todo se deshace y se repite al reiniciar.
_LOCK_TIMEOUT = "SET LOCAL lock_timeout = '3s'"


def upgrade() -> None:
    op.execute(_LOCK_TIMEOUT)
    op.add_column("scheduled_deals", sa.Column("origin", sa.String(8), nullable=False, server_default="manual"))
    op.add_column("scheduled_deals", sa.Column("claimed_at", _TS, nullable=True))
    op.add_column("scheduled_deals", _json("auto_data", None))
    for table in _NETWORK_QUEUES:
        op.add_column(table, sa.Column("sending_at", _TS, nullable=True))

    op.create_table(
        "autopilot_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mode", sa.String(8), nullable=False, server_default="off"),
        sa.Column("mode_changed_at", _TS, nullable=True),
        sa.Column("mode_changed_by", _UUID, nullable=True),
        # Marcas admitidas, editables desde el panel (NULL: la lista de fábrica).
        _json("brands", None),
        sa.Column("target_cursor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("interval_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("queue_checked_at", _TS, nullable=True),
        sa.Column("queue_left", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("amazon_calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("amazon_calls_day", sa.Date(), nullable=True),
        sa.Column("amazon_backoff_until", _TS, nullable=True),
        sa.Column("amazon_backoff_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("test_sent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_test_at", _TS, nullable=True),
        sa.Column("heartbeat_at", _TS, nullable=True),
        sa.Column("last_discovery_at", _TS, nullable=True),
        sa.Column("last_failure", sa.Text(), nullable=True),
        sa.Column("last_failure_at", _TS, nullable=True),
        sa.Column("failing_since", _TS, nullable=True),
        sa.Column("failing_to_send", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("incident_alerted_at", _TS, nullable=True),
        sa.CheckConstraint("id = 1", name="ck_autopilot_state_single_row"),
        sa.CheckConstraint("mode IN ('off', 'test', 'live')", name="ck_autopilot_state_mode"),
    )
    op.execute("INSERT INTO autopilot_state (id, mode) VALUES (1, 'off')")

    op.create_table(
        "autopilot_candidates",
        sa.Column("id", _UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("asin", sa.String(10), nullable=False, unique=True),
        sa.Column("parent_asin", sa.String(10), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("raw_title", sa.Text(), nullable=False),
        _json("title_keys"),
        sa.Column("brand", sa.String(100), nullable=True),
        sa.Column("seller_id", sa.String(40), nullable=True),
        sa.Column("target", sa.String(40), nullable=False),
        sa.Column("family", sa.String(60), nullable=False),
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
        sa.Column("previous_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("discount_pct", sa.Integer(), nullable=False),
        sa.Column("basis_type", sa.String(40), nullable=True),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="ready"),
        sa.Column("discard_reason", sa.String(60), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        _json("copy", None),
        sa.Column("scheduled_deal_id", _UUID, nullable=True),
        sa.Column("tested_at", _TS, nullable=True),
        sa.Column("test_message_id", sa.BigInteger(), nullable=True),
        sa.Column("not_before", _TS, nullable=True),
        sa.Column("last_seen_at", _TS, nullable=False),
        sa.Column("created_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('ready', 'reserved', 'published', 'discarded')", name="ck_autopilot_candidates_status"
        ),
    )
    op.create_index(
        "ix_autopilot_candidates_ready", "autopilot_candidates", ["score"],
        postgresql_where=sa.text("status = 'ready'"),
    )

    op.create_table(
        "autopilot_products",
        sa.Column("asin", sa.String(10), primary_key=True),
        sa.Column("parent_asin", sa.String(10), nullable=True),
        sa.Column("seen_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("min_price", sa.Numeric(10, 2), nullable=True),
        sa.Column("max_price", sa.Numeric(10, 2), nullable=True),
        sa.Column("sum_price", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("first_seen_on", sa.Date(), nullable=True),
        sa.Column("last_seen_on", sa.Date(), nullable=True),
        # Filtros que no pasó la última vez que se vio (vacío: los pasó todos).
        _json("reasons"),
        sa.Column("updated_at", _TS, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_autopilot_products_last_seen", "autopilot_products", ["last_seen_on"])

    # Sin políticas: solo la API (conexión directa) las lee.
    op.execute("ALTER TABLE public.autopilot_state ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.autopilot_candidates ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.autopilot_products ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute(_LOCK_TIMEOUT)
    op.drop_table("autopilot_products")
    op.drop_table("autopilot_candidates")
    op.drop_table("autopilot_state")
    for table in _NETWORK_QUEUES:
        op.drop_column(table, "sending_at")
    op.drop_column("scheduled_deals", "auto_data")
    op.drop_column("scheduled_deals", "claimed_at")
    op.drop_column("scheduled_deals", "origin")
