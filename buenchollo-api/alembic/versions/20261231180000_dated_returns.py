"""Vuelta a la web de los chollos que terminaron por fecha (ADR-036).

Marca como atrasados los que ya habían terminado con la fecha pasada: la primera
revisión que los compruebe los devuelve a la web, si cumplen, sin alertas ni canales.
El código anterior funciona con las dos columnas.

Revision ID: 20261231180000
Revises: 20261224210000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261231180000"
down_revision = "20261224210000"
branch_labels = None
depends_on = None

TABLE = "deals"


def upgrade() -> None:
    # Si la tabla está ocupada, mejor fallar pronto que dejar en cola las lecturas.
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.add_column(TABLE, sa.Column("backlog_return", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column(TABLE, sa.Column("web_only_since", sa.DateTime(timezone=True), nullable=True))
    op.execute(f"UPDATE {TABLE} SET backlog_return = true WHERE status = 'expired' AND expires_at <= now()")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    # El código anterior no conoce esta transición y el historial del panel daría un 500.
    op.execute(
        "UPDATE scheduled_task_run_items SET transition = 'reactivated' WHERE transition = 'returned_to_web'"
    )
    op.drop_column(TABLE, "web_only_since")
    op.drop_column(TABLE, "backlog_return")
