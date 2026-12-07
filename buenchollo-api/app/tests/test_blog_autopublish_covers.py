"""Portadas del publicador: solo fotos; sin foto en la carpeta se genera una con
IA y, si eso falla, el artículo se queda en borrador. Sin OpenAI real."""

import asyncio
import base64
import io
import json
import logging
from datetime import datetime, timezone

import pytest
from PIL import Image

from app.modules.blog_autopublish.application.builder import ArticleBuilder, cover_files
from app.modules.blog_autopublish.domain.ports import NO_PHOTO, CoverGenerationError, FileRef, GeneratedCover
from app.modules.blog_autopublish.infrastructure import openai_cover_generator
from app.modules.blog_autopublish.infrastructure.image_tools import crop_to_cover
from app.modules.blog_autopublish.infrastructure.openai_assistant import OpenAIEditorialAssistant
from app.modules.blog_autopublish.infrastructure.openai_cover_generator import OpenAICoverGenerator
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

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="9"/>'


class FolderSource(FakeSource):
    """La carpeta del artículo con las portadas que se le pasen."""

    def __init__(self, covers: dict[str, bytes]):
        super().__init__()
        self.covers = covers
        self.files.update({name: data for name, data in covers.items()})
        self.downloaded = []

    def list_files(self, folder_id):
        files = [FileRef("md", "[ChatGPT] - Destructoras.md", "text/markdown")]
        return files + [FileRef(name, name, "image/svg+xml" if name.endswith(".svg") else "image/png") for name in self.covers]

    def download(self, file_id):
        self.downloaded.append(file_id)
        return super().download(file_id)


class FakeCovers:
    def __init__(self, result: GeneratedCover | None):
        self.result = result
        self.calls = []

    def generate(self, title, context):
        self.calls.append((title, context))
        if self.result is None:
            raise CoverGenerationError("la API de imágenes no la generó (HTTPError: 400)")
        return self.result


class IllustrationsAssistant(FakeAssistant):
    def choose_cover(self, title, images):
        return NO_PHOTO


def _build(source, assistant, covers):
    store = FakeStore()
    builder = ArticleBuilder(source, FakeCatalog(), FakeRemover(), store, assistant, covers)
    return builder.build(FOLDER, CATEGORIES), store


def test_las_svg_nunca_son_candidatas_a_portada():
    files = [FileRef("a", "portada-opcion-1.svg", "image/svg+xml"), FileRef("b", "portada-2.png", "image/png")]
    assert [f.name for f in cover_files(files)] == ["portada-2.png"]


def test_con_fotos_se_elige_una_y_no_se_genera_nada():
    covers = FakeCovers(GeneratedCover(_png(), "no debería usarse"))
    built, store = _build(FolderSource({"portada-1.png": _png(), "portada-2.png": _png()}), FakeAssistant(), covers)

    assert built.complete, built.missing
    assert covers.calls == []
    assert built.fields["cover_image_alt"] == "Una destructora"
    assert any("Portada elegida con IA: portada-2.png" in n for n in built.notes)


def test_carpeta_solo_con_svg_genera_la_portada_con_su_alt():
    source = FolderSource({"portada-opcion-1.svg": SVG, "portada-opcion-2.svg": SVG})
    covers = FakeCovers(GeneratedCover(_png(), "Tres destructoras sobre un escritorio oscuro con luz azul"))
    built, store = _build(source, FakeAssistant(), covers)

    assert built.complete, built.missing
    assert not any(name.endswith(".svg") for name in source.downloaded), "las SVG ni se descargan"
    title, context = covers.calls[0]
    assert title == "Mejores destructoras de papel de 2026"
    assert "Fellowes LX85" in context
    assert built.fields["cover_image_url"].endswith(".webp")
    assert built.fields["cover_image_alt"] == "Tres destructoras sobre un escritorio oscuro con luz azul"
    assert any("Portada generada con IA" in n for n in built.notes)
    assert any(path.endswith(".webp") and kind == "image/webp" for path, kind in store.uploads)


def test_si_la_ia_ve_que_todas_son_ilustraciones_se_genera_una_foto():
    covers = FakeCovers(GeneratedCover(_png(), "Foto generada"))
    built, _ = _build(FolderSource({"portada-1.png": _png()}), IllustrationsAssistant(), covers)

    assert built.complete, built.missing
    assert len(covers.calls) == 1
    assert built.fields["cover_image_alt"] == "Foto generada"
    assert any("son ilustraciones" in n for n in built.notes)


@pytest.mark.parametrize(
    ("covers", "reason"),
    [(FakeCovers(None), "no se pudo generar una: la API de imágenes no la generó"), (None, "no hay generador")],
    ids=["falla la generacion", "sin generador"],
)
def test_sin_foto_y_sin_portada_generada_queda_en_borrador_con_el_motivo(covers, reason):
    built, store = _build(FolderSource({"portada-opcion-1.svg": SVG}), FakeAssistant(), covers)

    assert not built.complete
    assert built.fields["cover_image_url"] is None
    # El motivo va en `missing`, que es lo que manda el AdminAlert del servicio.
    assert any(reason in m for m in built.missing), built.missing
    assert not any("portada" in path for path, _ in store.uploads)


@pytest.mark.parametrize("size", [(1536, 1024), (1024, 1536), (1600, 900)])
def test_la_portada_generada_se_recorta_a_16_9(size):
    image = Image.new("RGB", size, (10, 20, 30))
    out = io.BytesIO()
    image.save(out, "PNG")
    width, height = Image.open(io.BytesIO(crop_to_cover(out.getvalue()))).size
    assert abs(width / height - 16 / 9) < 0.01


# ── adaptadores de OpenAI con `requests` simulado ─────────────────────────────


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(f"HTTP {self.status}")

    def json(self):
        return self.payload


def _chat(answer: dict) -> FakeResponse:
    return FakeResponse({"choices": [{"message": {"content": json.dumps(answer)}}]})


def _image_png(size=(1536, 1024)) -> str:
    out = io.BytesIO()
    Image.new("RGB", size, (0, 0, 40)).save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode()


def test_generador_describe_la_escena_y_pinta_con_referencias(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if url.endswith("/chat/completions"):
            return _chat({"subject": "three shredders on a dark desk", "alt": "Tres destructoras en un escritorio"})
        return FakeResponse({"data": [{"b64_json": _image_png()}]})

    monkeypatch.setattr(openai_cover_generator.requests, "post", fake_post)
    cover = OpenAICoverGenerator("sk-test", "gpt-image-2.5-flare", "gpt-5-nano").generate("Destructoras", "")

    assert cover is not None
    assert cover.alt == "Tres destructoras en un escritorio"
    width, height = Image.open(io.BytesIO(cover.image)).size
    assert abs(width / height - 16 / 9) < 0.01
    url, kwargs = calls[1]
    assert url.endswith("/images/edits")
    assert kwargs["data"]["model"] == "gpt-image-2.5-flare"
    assert "three shredders on a dark desk" in kwargs["data"]["prompt"]
    assert "No text" in kwargs["data"]["prompt"]
    assert len(kwargs["files"]) == 2, "dos portadas del blog como referencia de estilo"


@pytest.mark.parametrize(
    ("failing", "step"),
    [("chat", "la IA no describió la escena"), ("empty", "la IA no describió la escena"),
     ("image", "la API de imágenes no la generó")],
)
def test_generador_lanza_el_motivo_si_algo_falla(monkeypatch, failing, step):
    def fake_post(url, **kwargs):
        if url.endswith("/chat/completions"):
            if failing == "chat":
                return FakeResponse({}, 500)
            return _chat({"subject": "", "alt": ""} if failing == "empty" else {"subject": "s", "alt": "a"})
        return FakeResponse({}, 400)

    monkeypatch.setattr(openai_cover_generator.requests, "post", fake_post)
    with pytest.raises(CoverGenerationError, match=step):
        OpenAICoverGenerator("sk-test", "m", "t").generate("Destructoras", "")


SECRET = "sk-proj-SECRETO123"


class LeakyError(Exception):
    """Una excepción HTTP cuyo texto arrastra la petición (cabecera con la clave)."""


def test_la_clave_nunca_aparece_en_logs_ni_en_el_motivo(monkeypatch, caplog):
    def fake_post(url, **kwargs):
        raise LeakyError(f"fallo enviando Authorization: {kwargs['headers']['Authorization']}")

    monkeypatch.setattr(openai_cover_generator.requests, "post", fake_post)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(CoverGenerationError) as error:
        OpenAICoverGenerator(SECRET, "m", "t").generate("Destructoras", "")

    assert SECRET not in str(error.value)
    assert "LeakyError" in str(error.value)
    assert caplog.records, "el fallo se registra"
    for record in caplog.records:
        assert SECRET not in record.getMessage()
        assert record.exc_info is None, "sin traza completa en el log"
    assert error.value.__cause__ is None and error.value.__suppress_context__


# ── la carpeta que se quedó en borrador no se vuelve a importar ───────────────


class FakeImports:
    def __init__(self, known):
        self.known = set(known)
        self.session = self

    async def scheduled_between(self, start, end):
        return False

    async def known_folder_ids(self):
        return self.known

    async def commit(self):
        pass


class FakeService:
    def __init__(self, known):
        self.imports = FakeImports(known)
        self.imported = []

    async def sync_published(self):
        return 0

    async def import_folder(self, folder, publish_at):
        from app.modules.blog_autopublish.application.service import ImportResult

        self.imported.append(folder.id)
        return ImportResult(folder, "scheduled")


def test_un_borrador_por_fallo_de_portada_no_se_reintenta_en_la_siguiente_pasada(monkeypatch):
    """La carpeta queda registrada (`needs_review`) y el job la salta: no se
    generan más portadas por ella; se corrige a mano en el panel (guía)."""
    from app.modules.blog_autopublish.application import job
    from app.modules.blog_autopublish.domain.ports import FolderRef

    monkeypatch.setattr(job, "publishes_today", lambda day, pending: True)
    failed = FolderRef("sin-portada", "Claude - Cámaras", datetime(2026, 12, 1, tzinfo=timezone.utc))
    other = FolderRef("otra", "[ChatGPT] - Ratones", datetime(2026, 12, 2, tzinfo=timezone.utc))

    class Source:
        def list_pending_folders(self):
            return [failed, other]

    service = FakeService(known={"sin-portada"})
    asyncio.run(job.run_cycle(service, Source(), datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)))

    assert service.imported == ["otra"]


def test_elegir_portada_devuelve_no_photo_si_la_ia_responde_0(monkeypatch):
    from app.modules.blog_autopublish.infrastructure import openai_assistant

    monkeypatch.setattr(openai_assistant.requests, "post", lambda url, **kw: _chat({"index": 0, "reason": "vectores"}))
    assert OpenAIEditorialAssistant("sk-test").choose_cover("Destructoras", [_png()]) == NO_PHOTO
    monkeypatch.setattr(openai_assistant.requests, "post", lambda url, **kw: _chat({"index": 1, "reason": "foto"}))
    assert OpenAIEditorialAssistant("sk-test").choose_cover("Destructoras", [_png()]) == 0
