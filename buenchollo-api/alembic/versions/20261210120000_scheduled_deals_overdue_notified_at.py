"""Aviso de programaciones atrasadas: `scheduled_deals.overdue_notified_at`.

El 2026-12-10 el scheduler se quedó colgado y las programaciones siguieron en
«programado» durante horas sin ningún error. La API avisa ahora al canal admin
de Telegram de las que llevan más de 15 min de retraso. Esta columna guarda
cuándo se avisó, para avisar una sola vez por programación (y otra vez si se
reprograma y vuelve a atrasarse) aunque la API corra con varios workers.

Revision ID: 20261210120000
Revises: 20261207120000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261210120000"
down_revision = "20261207120000"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scheduled_deals",
        sa.Column("overdue_notified_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scheduled_deals", "overdue_notified_at")
