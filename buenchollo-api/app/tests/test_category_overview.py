"""Resumen de categorías (`GET /v1/categories/overview`) y su composición pura."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import require_admin
from app.main import app
from app.modules.categories.api import router as categories_router
from app.modules.categories.application.cover_service import CategoryCoverService
from app.modules.categories.application.overview_service import CategoryOverviewService
from app.modules.categories.domain.overview import CategoryRow, CategoryStats, OverviewDeal, build_overview


def _row(id_, parent=None, cover=None, source=None, description=None, icon=None):
    return CategoryRow(id_, id_.title(), id_, parent, 0, description, cover, source, icon)


def _deal(cid, slug, image="img.jpg", discount=40):
    return OverviewDeal(cid, f"Chollo {slug}", slug, image, 19.99, 29.99, discount, "Amazon")


def test_build_overview_une_contadores_vitrina_y_portada():
    result = build_overview(
        [_row("audio", cover="guardada.jpg", source="deal", description=" Intro "), _row("altavoces", parent="audio")],
        {"audio": CategoryStats(2, 68)},
        [_deal("audio", "a", image=None, discount=68), _deal("audio", "b", image="b.jpg", discount=40)],
    )
    audio, altavoces = result
    assert (audio.active_count, audio.max_discount, audio.intro) == (2, 68, "Intro")
    assert [d.slug for d in audio.top_deals] == ["a", "b"]
    # La portada es la del mejor chollo activo con foto.
    assert audio.cover_image_url == "b.jpg"
    assert (altavoces.active_count, altavoces.max_discount, altavoces.top_deals) == (0, None, [])
    assert altavoces.parent_id == "audio"
    assert altavoces.intro is None


def test_build_overview_respeta_la_portada_manual_con_chollo_activo():
    [audio] = build_overview(
        [_row("audio", cover="mia.webp", source="manual")],
        {"audio": CategoryStats(1, 50, 1)},
        [_deal("audio", "a", image="chollo.jpg", discount=50)],
    )
    assert audio.cover_image_url == "mia.webp"
    assert audio.cover_is_manual is True
    # La vitrina sigue con sus chollos; la portada manual va aparte.
    assert [d.image_url for d in audio.top_deals] == ["chollo.jpg"]


def test_build_overview_automatica_no_es_manual():
    [audio] = build_overview([_row("audio", cover="vieja.jpg", source="deal")], {}, [_deal("audio", "a")])
    assert (audio.cover_image_url, audio.cover_is_manual) == ("img.jpg", False)


class FakeOverviewRepo:
    def __init__(self):
        self.per_category = None

    async def overview_rows(self):
        return [_row("audio", cover="c.jpg", source="deal", icon="headphones")]

    async def active_stats(self):
        return {"audio": CategoryStats(1, 50, 1)}

    async def top_active_deals(self, per_category):
        self.per_category = per_category
        return [_deal("audio", "a", discount=50)]


@pytest.mark.asyncio
async def test_servicio_pide_tres_chollos_por_categoria():
    repo = FakeOverviewRepo()
    [audio] = await CategoryOverviewService(repo).get()
    assert repo.per_category == 3
    assert audio.max_discount == 50


@pytest.fixture
def client():
    app.dependency_overrides[categories_router.get_overview_service] = lambda: CategoryOverviewService(FakeOverviewRepo())
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def test_endpoint_overview_devuelve_el_contrato_y_cache_publica(client):
    response = client.get("/v1/categories/overview")
    assert response.status_code == 200
    [audio] = response.json()
    assert audio == {
        "id": "audio",
        "name": "Audio",
        "slug": "audio",
        "parent_id": None,
        "display_order": 0,
        "intro": None,
        "cover_image_url": "img.jpg",
        "cover_is_manual": False,
        "icon": "headphones",
        "active_count": 1,
        "catalog_count": 1,
        "max_discount": 50,
        "top_deals": [
            {
                "title": "Chollo a",
                "slug": "a",
                "image_url": "img.jpg",
                "current_price": 19.99,
                "previous_price": 29.99,
                "price_reference_type": None,
                "discount_percentage": 50,
                "store_name": "Amazon",
            }
        ],
    }
    assert response.headers["cache-control"] == "public, max-age=0, s-maxage=30"


def test_refresco_de_portadas_exige_admin(client):
    assert client.post("/v1/categories/admin/covers/refresh").status_code in (401, 403)
    assert client.patch("/v1/categories/admin/x", json={"description": "x"}).status_code in (401, 403)


def test_refresco_de_portadas_como_admin(client):
    class Repo:
        async def cover_states(self):
            return []

        async def best_active_images(self):
            return {}

        async def latest_deal_images(self):
            return {}

    class User:
        id = "u"

    db = MagicMock(commit=AsyncMock())
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_admin] = lambda: User()
    app.dependency_overrides[categories_router.get_cover_service] = lambda: CategoryCoverService(Repo())
    response = client.post("/v1/categories/admin/covers/refresh")
    assert response.status_code == 200
    assert response.json() == {"from_deals": 0, "from_amazon": 0, "still_missing": []}
    db.commit.assert_awaited()


def test_patch_rechaza_portada_no_https(client):
    class User:
        id = "u"

    app.dependency_overrides[require_admin] = lambda: User()
    response = client.patch("/v1/categories/admin/x", json={"cover_image_url": "http://inseguro/x.jpg"})
    assert response.status_code == 422
