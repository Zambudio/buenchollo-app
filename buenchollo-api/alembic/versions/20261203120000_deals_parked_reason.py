"""Borradores aparcados por el sistema: `deals.parked_reason`.

Cuando el worker de programaciones cancela una publicación (subida de precio o
sin stock/oferta) devuelve su chollo a borrador. La revisión diaria vuelve a
consultar esos borradores —y solo esos: nunca uno creado o aparcado a mano— y
los publica como «Sin oferta» o «Activo» según las reglas de oferta.

`parked_reason` guarda por qué se aparcó con el vocabulario de
`offer_end_reason` (`price_increase` / `out_of_stock`). Backfill: borradores
cuya programación (con ficha web completa) se canceló, y los chollos que
quedaron atascados en `scheduled` con la programación ya cancelada (antes de
que el worker los devolviera a borrador).

Revision ID: 20261203120000
Revises: 20261127120000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261203120000"
down_revision = "20261127120000"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deals", sa.Column("parked_reason", sa.String(32), nullable=True))
    op.execute(
        """
        UPDATE deals AS d
        SET status = 'draft',
            scheduled_for = NULL,
            parked_reason = CASE sd.status
                WHEN 'cancelado_precio' THEN 'price_increase'
                ELSE 'out_of_stock'
            END
        FROM scheduled_deals AS sd
        WHERE sd.deal_id = d.id
          AND sd.web_ready
          AND sd.status IN ('cancelado_precio', 'cancelado_stock')
          AND d.status IN ('draft', 'scheduled')
        """
    )


def downgrade() -> None:
    op.drop_column("deals", "parked_reason")
