"""Portadas de categorías: reglas puras, refresco y edición desde el panel."""

import pytest

from app.modules.categories.application.admin_service import CategoryAdminService
from app.modules.categories.application.cover_service import CategoryCoverService
from app.modules.categories.domain.covers import (
    CoverState,
    effective_cover,
    plan_covers,
    search_keywords,
)
from app.modules.categories.domain.exceptions import CategoryNotFound


def _state(id_, cover=None, source=None, name="Altavoces", parent="Audio", slug=None):
    return CoverState(id_, slug or id_, name, parent, cover, source)


# ── plan_covers ──────────────────────────────────────────────────────────────

def test_con_chollos_activos_la_portada_es_la_del_mejor_chollo():
    plan = plan_covers([_state("a", cover="vieja.jpg", source="deal")], {"a": "nueva.jpg"}, {})
    assert [(u.category_id, u.image_url, u.source) for u in plan.updates] == [("a", "nueva.jpg", "deal")]
    assert plan.missing == []


def test_sin_cambios_no_genera_actualizaciones():
    plan = plan_covers([_state("a", cover="x.jpg", source="deal")], {"a": "x.jpg"}, {})
    assert plan.updates == []


def test_sin_chollos_activos_se_conserva_la_foto_guardada():
    plan = plan_covers([_state("a", cover="guardada.jpg", source="deal")], {}, {"a": "otra.jpg"})
    assert plan.updates == []
    assert plan.missing == []


def test_una_foto_de_amazon_se_sustituye_cuando_llega_un_chollo():
    plan = plan_covers([_state("a", cover="amazon.webp", source="amazon")], {"a": "chollo.jpg"}, {})
    assert plan.updates[0].image_url == "chollo.jpg"


def test_la_manual_no_la_toca_el_refresco():
    plan = plan_covers([_state("a", cover="mia.webp", source="manual")], {"a": "chollo.jpg"}, {})
    assert plan.updates == []


def test_la_manual_gana_al_chollo_activo_y_al_historial_en_el_refresco():
    plan = plan_covers(
        [_state("a", cover="mia.webp", source="manual")],
        {"a": "chollo-activo.jpg"},
        {"a": "historico.jpg"},
    )
    assert plan.updates == []
    assert plan.missing == []


def test_sin_foto_usa_el_ultimo_chollo_y_si_no_hay_queda_pendiente():
    plan = plan_covers([_state("a"), _state("b")], {}, {"a": "historico.jpg"})
    assert [(u.category_id, u.image_url) for u in plan.updates] == [("a", "historico.jpg")]
    assert [c.id for c in plan.missing] == ["b"]


def test_effective_cover():
    assert effective_cover("mia.webp", "manual", "chollo.jpg") == "mia.webp"
    assert effective_cover("vieja.jpg", "deal", "chollo.jpg") == "chollo.jpg"
    assert effective_cover("vieja.jpg", "deal", None) == "vieja.jpg"
    assert effective_cover(None, None, None) is None


def test_search_keywords():
    assert search_keywords("Audio", None) == ["Audio"]
    assert search_keywords("Drones", "Fotografía y Vídeo") == ["Drones", "Drones Fotografía y Vídeo"]
    assert search_keywords("Varios", "Electrodomésticos") == ["Electrodomésticos Varios", "Electrodomésticos"]


# ── CategoryCoverService ─────────────────────────────────────────────────────

class FakeRepo:
    def __init__(self, states, best=None, latest=None):
        self.states = states
        self.best = best or {}
        self.latest = latest or {}
        self.saved: dict[str, tuple[str | None, str | None]] = {}
        # Categorías que el admin fijó a mano después de leer los estados.
        self.manual_meanwhile: set[str] = set()

    async def cover_states(self):
        return self.states

    async def best_active_images(self):
        return self.best

    async def latest_deal_images(self):
        return self.latest

    async def set_cover(self, category_id, image_url, source):
        self.saved[category_id] = (image_url, source)

    async def set_auto_cover(self, category_id, image_url, source):
        if category_id in self.manual_meanwhile:
            return False
        self.saved[category_id] = (image_url, source)
        return True


class FakeFinder:
    def __init__(self, results):
        self.results = results
        self.queries: list[str] = []

    def search_image_url(self, keywords):
        self.queries.append(keywords)
        return self.results.get(keywords)


class FakeStore:
    def store(self, slug, image_url):
        return f"https://storage/categories/{slug}.webp"


@pytest.mark.asyncio
async def test_refresh_aplica_chollos_y_busca_en_amazon_las_que_faltan():
    repo = FakeRepo(
        [_state("a"), _state("b", name="Drones", parent="Foto", slug="drones")],
        best={"a": "chollo.jpg"},
    )
    finder = FakeFinder({"Drones Foto": "https://m.media-amazon.com/images/I/x.jpg"})
    result = await CategoryCoverService(repo, finder, FakeStore(), pause_seconds=0).refresh()

    assert repo.saved == {
        "a": ("chollo.jpg", "deal"),
        "b": ("https://storage/categories/drones.webp", "amazon"),
    }
    assert finder.queries == ["Drones", "Drones Foto"]
    assert (result.from_deals, result.from_amazon, result.still_missing) == (1, 1, [])


@pytest.mark.asyncio
async def test_refresh_no_toca_la_manual_aunque_haya_chollo_activo():
    repo = FakeRepo([_state("a", cover="mia.webp", source="manual", slug="a")], best={"a": "chollo.jpg"})
    finder = FakeFinder({})
    result = await CategoryCoverService(repo, finder, FakeStore(), pause_seconds=0).refresh()
    assert repo.saved == {}
    assert finder.queries == []
    assert (result.from_deals, result.from_amazon, result.still_missing) == (0, 0, [])


@pytest.mark.asyncio
async def test_refresh_no_pisa_una_manual_fijada_mientras_se_ejecutaba():
    repo = FakeRepo(
        [_state("a", slug="a"), _state("b", slug="b")],
        best={"a": "chollo.jpg"},
    )
    repo.manual_meanwhile = {"a", "b"}
    finder = FakeFinder({"Altavoces": "https://m.media-amazon.com/images/I/x.jpg"})
    result = await CategoryCoverService(repo, finder, FakeStore(), pause_seconds=0).refresh()
    assert repo.saved == {}
    assert (result.from_deals, result.from_amazon, result.still_missing) == (0, 0, [])


@pytest.mark.asyncio
async def test_refresh_sin_amazon_informa_de_las_que_siguen_sin_foto():
    repo = FakeRepo([_state("b", slug="drones")])
    result = await CategoryCoverService(repo).refresh()
    assert result.still_missing == ["drones"]
    assert repo.saved == {}


@pytest.mark.asyncio
async def test_un_fallo_de_amazon_no_rompe_el_refresco():
    class Broken:
        def search_image_url(self, keywords):
            raise RuntimeError("caído")

    repo = FakeRepo([_state("a", slug="a"), _state("b", slug="b")], latest={"a": "h.jpg"})
    result = await CategoryCoverService(repo, Broken(), FakeStore(), pause_seconds=0).refresh()
    assert repo.saved == {"a": ("h.jpg", "deal")}
    assert result.still_missing == ["b"]


@pytest.mark.asyncio
async def test_refresh_guarda_antes_de_cada_espera_a_amazon():
    """Con la transacción abierta, las categorías ya cambiadas quedarían bloqueadas
    (y la conexión ocupada) mientras se buscan las demás."""
    events: list[str] = []

    class Repo(FakeRepo):
        async def set_auto_cover(self, category_id, image_url, source):
            events.append(f"escribe {category_id}")
            return await super().set_auto_cover(category_id, image_url, source)

    class Finder:
        def search_image_url(self, keywords):
            events.append("amazon")
            return "https://m.media-amazon.com/images/I/x.jpg"

    async def save():
        events.append("guarda")

    repo = Repo([_state("a"), _state("b"), _state("c")], best={"a": "chollo.jpg"})
    await CategoryCoverService(repo, Finder(), FakeStore(), pause_seconds=0).refresh(save)

    assert events == [
        "escribe a", "guarda", "amazon", "escribe b", "guarda", "amazon", "escribe c", "guarda",
    ]


# ── CategoryAdminService ─────────────────────────────────────────────────────

class FakeCategory:
    def __init__(self):
        self.id = "a"
        self.description = None
        self.cover_image_url = "vieja.jpg"
        self.cover_source = "deal"


class AdminRepo(FakeRepo):
    def __init__(self, category):
        super().__init__([])
        self.category = category

    async def get_by_id(self, category_id):
        return self.category if category_id == "a" else None


@pytest.mark.asyncio
async def test_admin_fija_portada_manual_e_intro():
    category = FakeCategory()
    repo = AdminRepo(category)
    service = CategoryAdminService(repo, CategoryCoverService(repo))
    await service.update(
        "a", description="  Intro nueva ", cover_image_url="https://x/mia.webp",
        fields={"description", "cover_image_url"},
    )
    assert category.description == "Intro nueva"
    assert repo.saved["a"] == ("https://x/mia.webp", "manual")


@pytest.mark.asyncio
async def test_admin_vuelve_a_automatica_y_refresca():
    category = FakeCategory()
    repo = AdminRepo(category)
    repo.best = {"a": "chollo.jpg"}
    repo.states = [_state("a", cover="vieja.jpg", source=None)]
    await CategoryAdminService(repo, CategoryCoverService(repo)).update("a", cover_mode="auto", fields={"cover_mode"})
    assert repo.saved["a"] == ("chollo.jpg", "deal")


@pytest.mark.asyncio
async def test_admin_categoria_inexistente():
    repo = AdminRepo(FakeCategory())
    with pytest.raises(CategoryNotFound):
        await CategoryAdminService(repo, CategoryCoverService(repo)).update("zz", fields=set())


@pytest.mark.asyncio
async def test_admin_intro_vacia_se_guarda_como_nula():
    category = FakeCategory()
    category.description = "algo"
    repo = AdminRepo(category)
    await CategoryAdminService(repo, CategoryCoverService(repo)).update("a", description="  ", fields={"description"})
    assert category.description is None
