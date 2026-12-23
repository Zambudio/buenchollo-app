"""Buscar en otras tiendas (ADR-032): turno común de Amazon, caché, clics y
`affiliate_feed_products.search_text`, que calcula PostgreSQL al guardar (reescribe la
tabla: unos segundos con 14.000 filas). El código anterior funciona con este esquema.

Revision ID: 20261223150000
Revises: 20261222180000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261223150000"
down_revision = "20261222180000"
branch_labels = None
depends_on = None

# Copia congelada de la expresión del modelo; un test avisa si dejan de coincidir.
SEARCH_TEXT_SQL = (
    r"btrim(regexp_replace(regexp_replace(regexp_replace(regexp_replace(lower(translate(normalize(title ||"
    r" ' ' || coalesce(brand, '') || ' ' || coalesce(category, ''), NFC), 'áàäâãåāéèëêēíìïîīóòöôõøōúùüûūñç"
    r"ýÿÁÀÄÂÃÅĀÉÈËÊĒÍÌÏÎĪÓÒÖÔÕØŌÚÙÜÛŪÑÇÝŸ', 'aaaaaaaeeeeeiiiiiooooooouuuuuncyyaaaaaaaeeeeeiiiiiooooooouuuu"
    r"uncyy')), '([0-9])\.([0-9]{3})(?![0-9])', '\1\2', 'g'), '([0-9]),([0-9])', '\1.\2', 'g'), '([a-z0-9]"
    r")\+(?![a-z0-9])', '\1 plus ', 'g'), '([^a-z0-9.]|\.(?![0-9])|(?<![0-9])\.)+', ' ', 'g'))"
)
_NEW_TABLES = ("amazon_api_state", "store_search_cache", "store_search_clicks")


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        "affiliate_feed_products", sa.Column("search_text", sa.String(), sa.Computed(SEARCH_TEXT_SQL, persisted=True))
    )
    op.create_table(
        "amazon_api_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("next_call_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("search_calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("search_calls_day", sa.Date(), nullable=True),
        sa.Column("search_backoff_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("search_backoff_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("id = 1", name="ck_amazon_api_state_single_row"),
    )
    op.create_table(
        "store_search_cache",
        sa.Column("query", sa.String(120), primary_key=True),
        sa.Column("offers", postgresql.JSONB(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "store_search_clicks",
        sa.Column("click_date", sa.Date(), primary_key=True),
        sa.Column("store", sa.String(40), primary_key=True),
        sa.Column("clicks", sa.Integer(), nullable=False, server_default="1"),
    )
    # Sin políticas: solo la API (conexión directa) las lee.
    op.execute("ALTER TABLE public.amazon_api_state ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.store_search_cache ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.store_search_clicks ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in reversed(_NEW_TABLES):
        op.drop_table(table)
    op.drop_column("affiliate_feed_products", "search_text")
