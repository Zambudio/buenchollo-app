"""Avisos de alertas agrupados: `notifications.group_id` (ADR-035).

Solo añade una columna nula y su índice: el código anterior funciona con ella.

Revision ID: 20261224210000
Revises: 20261224120000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261224210000"
down_revision = "20261224120000"
branch_labels = None
depends_on = None

TABLE = "notifications"


def upgrade() -> None:
    # Si la tabla está ocupada, mejor fallar pronto que dejar en cola las lecturas.
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.add_column(TABLE, sa.Column("group_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_notifications_group_id", TABLE, TABLE, ["group_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_notifications_group_id", TABLE, ["group_id"], postgresql_where=sa.text("group_id IS NOT NULL"))


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    # Los chollos de cada agrupado se quedan como avisos ya leídos, con su enlace: así el
    # código anterior sabe que ya se avisó de ellos. El agrupado enlaza a la lista.
    op.execute(f"UPDATE {TABLE} SET link_url = '/notificaciones' WHERE type = 'alert_group'")
    op.drop_index("ix_notifications_group_id", TABLE)
    op.drop_constraint("fk_notifications_group_id", TABLE, type_="foreignkey")
    op.drop_column(TABLE, "group_id")
