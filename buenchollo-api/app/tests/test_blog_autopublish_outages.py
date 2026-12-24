"""Amazon, Drive o Storage caídos paran la pasada sin consumir la cola; una carpeta
que falla por sí misma no bloquea a las demás. Sin servicios reales."""

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import pytest
import requests

from app.modules.blog_autopublish.application import job
from app.modules.blog_autopublish.application.builder import ArticleBuilder, ArticleBuildError
from app.modules.blog_autopublish.application.service import AutopublishService, ImportResult
from app.modules.blog_autopublish.domain.ports import (
    CatalogUnavailableError,
    CutoutUnavailableError,
    GeneratedCover,
    SourceUnavailableError,
    StorageUnavailableError,
)
from app.modules.blog_autopublish.infrastructure import amazon_catalog, factory, google_drive
from app.modules.blog_autopublish.infrastructure.amazon_catalog import AmazonCatalog
from app.modules.blog_autopublish.infrastructure.google_drive import GoogleDriveSource
from app.modules.blog_autopublish.infrastructure.storage import BlogImageStore
from app.modules.products.application.preview_product_from_url import ProductProviderBusyError
from app.tests.test_blog_autopublish_ai_outage import NOW, Source, _run, _service, alerts  # noqa: F401
from app.tests.test_blog_autopublish_builder import (
    CATEGORIES,
    FOLDER,
    FakeAssistant,
    FakeCatalog,
    FakeRemover,
    FakeSource,
    FakeStore,
    _png,
)
from app.tests.test_blog_autopublish_covers import FakeCovers, FolderSource
from scripts import blog_autopublish as cli


def _response(status: int, payload: dict | None = None) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(payload or {}).encode()
    return response


# ── Amazon ───────────────────────────────────────────────────────────────────


@pytest.fixture
def amazon(monkeypatch):
    """Catálogo real con la respuesta de Amazon que se le ponga."""
    reply = {}

    def send(*args, **kwargs):
        if isinstance(reply["with"], Exception):
            raise reply["with"]
        return reply["with"]

    monkeypatch.setattr(amazon_catalog.requests, "post", send)
    monkeypatch.setattr(amazon_catalog.requests, "get", send)
    monkeypatch.setattr(amazon_catalog, "_MIN_INTERVAL", 0)
    catalog = AmazonCatalog.__new__(AmazonCatalog)
    catalog._settings = SimpleNamespace(amazon_affiliate_tag="test-21", amazon_pace_enabled=False)
    catalog._client = SimpleNamespace(_get_token=lambda: "test")
    catalog._last_call = 0.0
    return catalog, reply


@pytest.mark.parametrize("failure", [401, 403, 429, 503, requests.Timeout("lento")])
def test_un_fallo_general_de_la_busqueda_es_una_caida(amazon, failure):
    catalog, reply = amazon
    reply["with"] = _response(failure) if isinstance(failure, int) else failure
    with pytest.raises(CatalogUnavailableError):
        catalog.search("DWARF 3")


def test_sin_token_es_una_caida(amazon):
    catalog, _ = amazon

    def rejected():
        raise ProductProviderBusyError("Error de autenticación Amazon (500)")

    catalog._client = SimpleNamespace(_get_token=rejected)
    with pytest.raises(CatalogUnavailableError, match="autenticación"):
        catalog.search("DWARF 3")


def test_una_busqueda_sin_resultados_no_es_una_caida(amazon):
    """Amazon responde 404 cuando no encuentra nada."""
    catalog, reply = amazon
    reply["with"] = _response(404)
    assert catalog.search("Modelo inexistente") == []


def test_un_400_es_de_esa_busqueda_salvo_en_la_comprobacion(amazon):
    catalog, reply = amazon
    reply["with"] = _response(400)
    with pytest.raises(requests.HTTPError):
        catalog.search("consulta rara")
    with pytest.raises(CatalogUnavailableError):
        catalog.check()


def test_la_ficha_y_la_foto_tambien_distinguen_la_caida(amazon):
    catalog, reply = amazon

    def down(asins):
        raise ProductProviderBusyError("Amazon rechazó la petición (429)", rate_limited=True)

    catalog._client = SimpleNamespace(get_product_previews=down)
    for call in (catalog.in_stock, catalog.facts):
        with pytest.raises(CatalogUnavailableError):
            call(["B0"])

    url = "https://m.media-amazon.com/images/I/x._SL500_.jpg"
    for failure in (_response(503), requests.ConnectionError("corte")):
        reply["with"] = failure
        with pytest.raises(CatalogUnavailableError):
            catalog.download_image(url)
    reply["with"] = _response(404)
    assert catalog.download_image(url) is None, "esa foto no existe: es cosa del artículo"


@pytest.mark.parametrize("method", ["search", "in_stock", "facts", "download_image"])
def test_la_caida_de_amazon_atraviesa_el_montaje(method):
    catalog = FakeCatalog()

    def down(*args):
        raise CatalogUnavailableError("HTTP 503")

    setattr(catalog, method, down)
    with pytest.raises(CatalogUnavailableError):
        ArticleBuilder(FakeSource(), catalog, FakeRemover(), FakeStore(), FakeAssistant()).build(FOLDER, CATEGORIES)


def test_una_caida_al_buscar_sustituto_no_quita_el_producto():
    """Los productos del artículo se encuentran; Amazon cae al mirar el tipo o el sustituto."""

    class Falls(FakeCatalog):
        def search(self, keywords):
            if keywords == self.down_at:
                raise CatalogUnavailableError("HTTP 503")
            return super().search(keywords)

    for Falls.down_at in ("destructoras de papel", "destructora minicorte"):
        with pytest.raises(CatalogUnavailableError):
            ArticleBuilder(FakeSource(), Falls(), FakeRemover(), FakeStore(), FakeAssistant()).build(FOLDER, CATEGORIES)


def test_con_amazon_caido_no_se_gasta_ia_ni_se_suben_imagenes():
    class Down(FakeCatalog):
        def check(self):
            raise CatalogUnavailableError("HTTP 403")

    store, covers = FakeStore(), FakeCovers(GeneratedCover(_png(), "alt"))
    with pytest.raises(CatalogUnavailableError):
        ArticleBuilder(FolderSource({}), Down(), FakeRemover(), store, FakeAssistant(), covers).build(FOLDER, CATEGORIES)
    assert store.uploads == [] and covers.calls == []


# ── Drive y Storage ──────────────────────────────────────────────────────────


@pytest.fixture
def drive(monkeypatch):
    source = GoogleDriveSource("id", "secret", "refresh", "pending", "published")
    reply = {"token": _response(200, {"access_token": "t"}), "get": _response(200, {"files": []})}

    def send(key):
        if isinstance(reply[key], Exception):
            raise reply[key]
        return reply[key]

    monkeypatch.setattr(google_drive.requests, "post", lambda *a, **k: send("token"))
    monkeypatch.setattr(google_drive.requests, "get", lambda *a, **k: send("get"))
    return source, reply


def test_permiso_de_drive_revocado_es_una_caida_con_su_motivo(drive):
    source, reply = drive
    reply["token"] = _response(400, {"error": "invalid_grant"})
    with pytest.raises(SourceUnavailableError, match="invalid_grant"):
        source.list_pending_folders()


_RATE = {"error": {"errors": [{"reason": "userRateLimitExceeded"}]}}
_FORBIDDEN = {"error": {"errors": [{"reason": "cannotDownloadFile"}]}}


@pytest.mark.parametrize("failure", [_response(500), _response(429), _response(403, _RATE), requests.Timeout("lento")])
def test_un_corte_de_drive_es_una_caida(drive, failure):
    source, reply = drive
    reply["get"] = failure
    for call in (source.list_pending_folders, lambda: source.list_files("c"), lambda: source.download("f")):
        with pytest.raises(SourceUnavailableError):
            call()


@pytest.mark.parametrize("failure", [_response(404), _response(403, _FORBIDDEN)])
def test_un_archivo_que_drive_no_deja_bajar_es_cosa_de_esa_carpeta(drive, failure):
    source, reply = drive
    reply["get"] = failure
    with pytest.raises(requests.HTTPError):
        source.download("f")
    with pytest.raises(SourceUnavailableError):
        source.list_pending_folders()


def test_un_fallo_al_subir_una_imagen_es_una_caida():
    def client():
        raise ConnectionError("corte")

    with pytest.raises(StorageUnavailableError, match="ConnectionError"):
        BlogImageStore(client, "https://test.supabase.co").upload("a.webp", b"x", "image/webp")


# ── portadas dañadas ─────────────────────────────────────────────────────────


def _build(covers, generator=None):
    source, store = FolderSource(covers), FakeStore()

    class First(FakeAssistant):
        def choose_cover(self, title, images):
            assert len(images) == 1
            return 0

    return ArticleBuilder(source, FakeCatalog(), FakeRemover(), store, First(), generator).build(FOLDER, CATEGORIES)


def test_una_portada_danada_se_descarta_si_hay_otra_buena():
    built = _build({"portada-1.jpg": b"HEIC con otro nombre", "portada-2.png": _png()})
    assert built.complete, built.missing
    assert any("portada-1.jpg" in note for note in built.notes)
    assert any("Portada elegida con IA: portada-2.png" in note for note in built.notes)


def test_si_todas_las_portadas_estan_danadas_la_carpeta_no_es_legible():
    covers = FakeCovers(GeneratedCover(_png(), "alt"))
    with pytest.raises(ArticleBuildError, match="portada-1.jpg"):
        _build({"portada-1.jpg": b"no es una foto", "portada-2.png": _png()[:60]}, covers)
    assert covers.calls == [], "no se genera otra sin avisar"


# ── la pasada ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("error", "name"),
    [
        (CatalogUnavailableError("HTTP 503"), "Amazon"),
        (SourceUnavailableError("HTTP 500"), "Google Drive"),
        (StorageUnavailableError("ConnectError"), "Supabase Storage"),
    ],
)
def test_una_caida_para_la_pasada_sin_consumir_la_cola_y_avisa_una_vez(alerts, error, name):  # noqa: F811
    service = _service([error])
    for hour in range(3):
        assert f"parado: {name}" in _run(service, NOW + timedelta(hours=hour))
    assert service.tried == ["c0"] * 3, "no prueba más carpetas"
    assert service.imports.known == set()
    assert len(alerts) == 1 and f"{name} no funciona" in alerts[0] and "carpeta «Carpeta 0»" in alerts[0]


def test_si_drive_no_deja_ver_la_cola_se_avisa(alerts):  # noqa: F811
    class Revoked:
        def list_pending_folders(self):
            raise SourceUnavailableError("HTTP 400 invalid_grant")

    service = _service(["scheduled"])
    summaries = [asyncio.run(job.run_cycle(service, Revoked(), NOW + timedelta(hours=h))) for h in range(2)]
    assert all("Google Drive no funciona" in s for s in summaries)
    assert len(alerts) == 1 and "invalid_grant" in alerts[0]


def test_una_carpeta_que_falla_no_bloquea_a_las_demas_ni_se_descarta(alerts):  # noqa: F811
    service = _service([RuntimeError("detalle interno"), "scheduled"])
    summary = _run(service)
    assert service.tried == ["c0", "c1"] and "programado «Carpeta 1»" in summary
    assert "c0" not in service.imports.known, "sigue en la cola"
    assert len(alerts) == 1 and "«Carpeta 0»: RuntimeError" in alerts[0]
    assert "detalle interno" not in alerts[0]


def test_varias_carpetas_que_fallan_dan_un_solo_aviso_al_dia(alerts):  # noqa: F811
    service = _service([ValueError("x")])
    for hour in range(3):
        _run(service, NOW + timedelta(hours=hour))
    assert service.tried == ["c0", "c1", "c2"] * 3
    assert len(alerts) == 1 and all(f"«Carpeta {n}»: ValueError" in alerts[0] for n in range(3))


def test_un_fallo_inesperado_del_job_tambien_avisa(alerts, monkeypatch):  # noqa: F811
    service = _service(["scheduled"])

    async def broken():
        raise KeyError("dato interno")

    service.sync_published = broken

    @asynccontextmanager
    async def session(_settings):
        yield service.imports

    monkeypatch.setattr(job, "job_session", session)
    monkeypatch.setattr(job, "AutopublishService", lambda *args: service)
    monkeypatch.setattr(factory, "drive_configured", lambda settings: True)
    monkeypatch.setattr(factory, "build_drive_source", lambda settings: Source())
    monkeypatch.setattr(factory, "build_builder", lambda settings, source: None)
    settings = SimpleNamespace(blog_autopublish_enabled=True, blog_autopublish_author_id="a")
    for _ in range(2):
        job.run_blog_autopublisher(settings)
    assert len(alerts) == 1 and "KeyError" in alerts[0] and "dato interno" not in alerts[0]


# ── importación de una carpeta ───────────────────────────────────────────────


def test_una_carpeta_sin_portada_legible_se_aparta_como_error_con_aviso(alerts):  # noqa: F811
    async def nothing(*args):
        return None

    async def categories():
        return CATEGORIES

    service = AutopublishService.__new__(AutopublishService)
    service._record = False
    service._builder = ArticleBuilder(
        FolderSource({"portada-1.jpg": b"no es una foto"}), FakeCatalog(), FakeRemover(), FakeStore(), FakeAssistant()
    )
    service._posts_repo = SimpleNamespace(get_by_slug=nothing)
    service._active_categories = categories
    result = asyncio.run(service.import_folder(FOLDER, NOW))
    assert (result.status, result.post_id) == ("error", None)
    assert len(alerts) == 1 and "portada-1.jpg" in alerts[0] and "borrador" not in alerts[0]


def test_una_carpeta_duplicada_avisa(alerts):  # noqa: F811
    service = AutopublishService.__new__(AutopublishService)
    service._record = False
    note = "Ya existe el artículo «Destructoras» con ese slug: no se crea otro"
    asyncio.run(service._finish(ImportResult(FOLDER, "duplicate", post_id="p1", notes=[note])))
    assert len(alerts) == 1 and note in alerts[0] and "«Destructoras»" in alerts[0]
    assert "borrador" not in alerts[0]


def test_run_job_conecta_los_avisos(monkeypatch):
    connected = []

    async def run_job():
        assert connected, "antes de la pasada"

    monkeypatch.setattr(cli, "register_subscribers", lambda: connected.append(True))
    monkeypatch.setattr(cli, "_run_job", run_job)
    monkeypatch.setattr(sys, "argv", ["blog_autopublish.py", "run-job"])
    cli.main()
    assert connected == [True]


def test_el_quitafondos_sigue_diciendo_que_carpeta_era(alerts):  # noqa: F811
    _run(_service([CutoutUnavailableError("u2net: HTTP 500")]))
    assert "el quitafondos no funciona" in alerts[0] and "carpeta «Carpeta 0»" in alerts[0]
