"""Consultas del resumen y de las portadas de categorías contra PostgreSQL real
(transacción revertida). Requiere la BD local con la migración `20261206120000`
aplicada (local-env). Excluido del CI con -m "not integration".
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.categories.application.cover_service import CategoryCoverService
from app.modules.categories.application.overview_service import CategoryOverviewService
from app.modules.categories.infrastructure.repository import CategoryRepository

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    conn = await engine.connect()
    trans = await conn.begin()
    try:
        yield AsyncSession(bind=conn, expire_on_commit=False)
    finally:
        await trans.rollback()
        await conn.close()
        await engine.dispose()


async def _category(session, name, parent_id=None):
    category_id = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO categories (id, name, slug, parent_id, is_active, display_order) "
            "VALUES (:id, :name, :slug, :parent, true, 999)"
        ),
        {"id": category_id, "name": name, "slug": f"fixture-{category_id[:8]}", "parent": parent_id},
    )
    return category_id


async def _deal(session, category_id, subcategory_id, *, discount, status="active", image="img", days_ago=0):
    deal_id = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO deals (id, title, slug, current_price, previous_price, discount_percentage, "
            "affiliate_url, status, source, published_at, image_url, images, category_id, subcategory_id, "
            "temperature, votes_up, votes_down, click_count, comment_count, favorite_count, show_keepa_chart) "
            "VALUES (:id, :title, :slug, 10, 20, :discount, 'https://www.amazon.es/dp/B0FIXTURE1', :status, "
            "'manual', :pub, :image, '[]', :cat, :sub, 0, 0, 0, 0, 0, 0, false)"
        ),
        {
            "id": deal_id,
            "title": f"Fixture {deal_id[:6]}",
            "slug": f"fixture-{deal_id}",
            "discount": discount,
            "status": status,
            "pub": datetime.now(timezone.utc) - timedelta(days=days_ago),
            "image": f"https://m.media-amazon.com/images/I/{image}.jpg" if image else None,
            "cat": category_id,
            "sub": subcategory_id,
        },
    )
    return deal_id


async def test_esquema_tras_la_migracion(session):
    assert (await session.execute(text("SELECT to_regclass('public.product_top_votes')"))).scalar() is None
    columns = set(
        (
            await session.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = 'categories'")
            )
        ).scalars()
    )
    assert {"cover_image_url", "cover_source", "cover_updated_at", "description"} <= columns


async def test_resumen_cuenta_en_categoria_y_subcategoria(session):
    parent = await _category(session, "Fixture audio")
    child = await _category(session, "Fixture altavoces", parent)
    empty = await _category(session, "Fixture DJ", parent)
    await _deal(session, parent, child, discount=40, image="a")
    await _deal(session, parent, child, discount=60, image=None)
    await _deal(session, parent, None, discount=10, image="c")
    await _deal(session, parent, child, discount=90, status="expired", image="viejo", days_ago=1)

    overview = {c.id: c for c in await CategoryOverviewService(CategoryRepository(session)).get()}

    assert (overview[parent].active_count, overview[parent].max_discount) == (3, 60)
    assert (overview[child].active_count, overview[child].max_discount) == (2, 60)
    # El catálogo suma las fichas «Sin oferta», que no cuentan como chollo ni para el descuento.
    assert (overview[parent].catalog_count, overview[child].catalog_count, overview[empty].catalog_count) == (4, 3, 0)
    assert [d.discount_percentage for d in overview[parent].top_deals] == [60, 40, 10]
    # Portada en vivo: el mejor chollo activo que tiene foto.
    assert overview[child].cover_image_url.endswith("/a.jpg")
    assert (overview[empty].active_count, overview[empty].top_deals) == (0, [])
    assert overview[child].parent_id == parent


async def test_imagenes_para_las_portadas(session):
    parent = await _category(session, "Fixture redes")
    child = await _category(session, "Fixture PLC", parent)
    await _deal(session, parent, None, discount=20, image="activo")
    await _deal(session, parent, child, discount=50, status="expired", image="viejo", days_ago=3)
    await _deal(session, parent, child, discount=5, status="expired", image="reciente", days_ago=1)
    repo = CategoryRepository(session)

    best = await repo.best_active_images()
    latest = await repo.latest_deal_images()

    assert best[parent].endswith("/activo.jpg")
    assert child not in best
    assert latest[child].endswith("/reciente.jpg")

    await repo.set_cover(child, latest[child], "deal")
    states = {s.id: s for s in await repo.cover_states()}
    assert (states[child].cover_source, states[child].parent_name) == ("deal", "Fixture redes")


async def test_portada_manual_gana_al_chollo_activo_en_refresco_y_resumen(session):
    category = await _category(session, "Fixture manual")
    await _deal(session, category, None, discount=70, image="chollo-activo")
    repo = CategoryRepository(session)
    manual = "https://x.supabase.co/storage/v1/object/public/deal-images/mia.webp"
    await repo.set_cover(category, manual, "manual")

    # Solo esta categoría: el resto de la BD no debe entrar en el refresco.
    class OnlyFixture(CategoryRepository):
        async def cover_states(self):
            return [s for s in await super().cover_states() if s.id == category]

    await CategoryCoverService(OnlyFixture(session), pause_seconds=0).refresh()
    states = {s.id: s for s in await repo.cover_states()}
    assert (states[category].cover_image_url, states[category].cover_source) == (manual, "manual")

    overview = {c.id: c for c in await CategoryOverviewService(repo).get()}
    assert overview[category].cover_image_url == manual
    assert overview[category].cover_is_manual is True
    assert overview[category].top_deals[0].image_url.endswith("/chollo-activo.jpg")

    # «Volver a automática»: el siguiente refresco pone la del chollo activo.
    await repo.set_cover(category, manual, None)
    await CategoryCoverService(OnlyFixture(session), pause_seconds=0).refresh()
    states = {s.id: s for s in await repo.cover_states()}
    assert states[category].cover_source == "deal"
    assert states[category].cover_image_url.endswith("/chollo-activo.jpg")


async def test_refresco_no_pisa_una_manual_fijada_durante_el_refresco(session):
    """Carrera: el refresco lee los estados, el admin fija una manual y el
    refresco intenta guardar la foto del chollo activo."""
    category = await _category(session, "Fixture carrera")
    await _deal(session, category, None, discount=40, image="chollo-carrera")
    manual = "https://x.supabase.co/storage/v1/object/public/deal-images/carrera.webp"

    class AdminActsMidway(CategoryRepository):
        async def cover_states(self):
            return [s for s in await super().cover_states() if s.id == category]

        async def latest_deal_images(self):
            await self.set_cover(category, manual, "manual")
            return await super().latest_deal_images()

    result = await CategoryCoverService(AdminActsMidway(session), pause_seconds=0).refresh()
    states = {s.id: s for s in await CategoryRepository(session).cover_states()}
    assert (states[category].cover_image_url, states[category].cover_source) == (manual, "manual")
    assert result.from_deals == 0
