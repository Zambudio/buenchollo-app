"""De dónde viene cada candidato de la cola automática y cuándo se publicó (ADR-033).

Solo añade columnas, nulas o con valor por defecto: el código anterior funciona con ellas.

Revision ID: 20261224120000
Revises: 20261223180000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261224120000"
down_revision = "20261223180000"
branch_labels = None
depends_on = None

TABLE = "autopilot_candidates"


def upgrade() -> None:
    # Si la tabla está ocupada, mejor fallar pronto que dejar en cola las lecturas.
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.add_column(TABLE, sa.Column("origin", sa.String(12), nullable=False, server_default="search"))
    op.add_column(TABLE, sa.Column("deal_id", sa.Uuid(), nullable=True))
    op.add_column(TABLE, sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(TABLE, sa.Column("last_published_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(TABLE, sa.Column("max_price", sa.Numeric(10, 2), nullable=True))
    op.create_check_constraint(
        "ck_autopilot_candidates_origin", TABLE, "origin IN ('search', 'returned', 'unsent')"
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    # El código anterior no sabría qué hacer con los que vuelven.
    op.execute(f"DELETE FROM {TABLE} WHERE origin <> 'search' AND status <> 'reserved'")
    op.drop_constraint("ck_autopilot_candidates_origin", TABLE, type_="check")
    for column in ("max_price", "last_published_at", "proposed_at", "deal_id", "origin"):
        op.drop_column(TABLE, column)
