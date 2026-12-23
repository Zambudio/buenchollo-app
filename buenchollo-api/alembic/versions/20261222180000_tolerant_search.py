"""Buscador tolerante: `deals.search_text` y búsquedas sin resultado (ADR-030).

`search_text` es el título y la marca normalizados; lo calcula PostgreSQL al
guardar, también para las fichas existentes (reescribe la tabla: instantáneo con
unos miles de filas). `search_misses` agrega por texto y día, sin identificadores.

Revision ID: 20261222180000
Revises: 20261210120000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261222180000"
down_revision = "20261210120000"
branch_labels = None
depends_on = None

# Copia congelada de `app.core.text.normalized_sql`; un test avisa si la regla
# cambia sin una migración nueva que recalcule la columna.
SEARCH_TEXT_SQL = (
    r"btrim(regexp_replace(regexp_replace(regexp_replace(regexp_replace(lower(translate(normalize(title ||"
    r" ' ' || coalesce(brand, ''), NFC), 'áàäâãåāéèëêēíìïîīóòöôõøōúùüûūñçýÿÁÀÄÂÃÅĀÉÈËÊĒÍÌÏÎĪÓÒÖÔÕØŌÚÙÜÛŪÑÇ"
    r"ÝŸ', 'aaaaaaaeeeeeiiiiiooooooouuuuuncyyaaaaaaaeeeeeiiiiiooooooouuuuuncyy')), '([0-9])\.([0-9]{3})(?!"
    r"[0-9])', '\1\2', 'g'), '([0-9]),([0-9])', '\1.\2', 'g'), '([a-z0-9])\+(?![a-z0-9])', '\1 plus ', 'g'"
    r"), '([^a-z0-9.]|\.(?![0-9])|(?<![0-9])\.)+', ' ', 'g'))"
)


def upgrade() -> None:
    # Mejor fallar y repetir que dejar las lecturas de `deals` esperando el bloqueo.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column("deals", sa.Column("search_text", sa.String(), sa.Computed(SEARCH_TEXT_SQL, persisted=True)))
    op.create_table(
        "search_misses",
        sa.Column("search_date", sa.Date(), primary_key=True),
        sa.Column("query", sa.String(80), primary_key=True),
        sa.Column("times", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    # Sin políticas: solo la API (conexión directa) la lee.
    op.execute("ALTER TABLE public.search_misses ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("search_misses")
    op.drop_column("deals", "search_text")
