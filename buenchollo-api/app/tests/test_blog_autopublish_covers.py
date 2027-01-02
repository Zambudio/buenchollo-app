"""Portadas ilustradas: siempre se generan (aunque la carpeta traiga imágenes), en tres
variantes, y si eso falla el artículo se queda en borrador. Sin OpenAI real."""

import asyncio
import base64
import io
import json
import logging
import re
from datetime import datetime, timezone

import pytest
from PIL import Image

from app.modules.blog_autopublish.application.builder import ArticleBuilder
from app.modules.blog_autopublish.application.covers import RecentCover, make_brief
from app.modules.blog_autopublish.domain.cover_style import KINDS, kind_of, paint_prompt, review_request, scene_request
from app.modules.blog_autopublish.domain.ports import AIUnavailableError, CoverBrief, CoverGenerationError
from app.modules.blog_autopublish.infrastructure import openai_cover_generator
from app.modules.blog_autopublish.infrastructure.cover_job import CoverJob
from app.modules.blog_autopublish.infrastructure.image_tools import crop_to_cover, preview_jpeg
from app.modules.blog_autopublish.infrastructure.openai_cover_generator import OpenAICoverGenerator
from app.tests.test_blog_autopublish_builder import (
    CATEGORIES,
    FOLDER,
    FakeAssistant,
    FakeCatalog,
    FakeCovers,
    FakeRemover,
    FakeSource,
    FakeStore,
)

NONE_VALID = {"best": 0, "rejected": {"1": "manos mal", "2": "manos mal", "3": "texto"}}
BRIEF = CoverBrief("Destructoras", "destructoras", "Productos que compara: A, B")


def _build(covers, recent=()):
    source, store, downloaded = FakeSource(), FakeStore(), []
    original = source.download
    source.download = lambda file_id: downloaded.append(file_id) or original(file_id)
    builder = ArticleBuilder(source, FakeCatalog(), FakeRemover(), store, FakeAssistant(), covers)
    return builder.build(FOLDER, CATEGORIES, recent), store, downloaded


def test_la_portada_se_genera_aunque_la_carpeta_traiga_fotos():
    covers = FakeCovers()
    built, store, downloaded = _build(covers, [RecentCover("persona", "Ilustración de un tren")])

    assert built.complete, built.missing
    assert set(downloaded) == {"md"}, "las portadas de la carpeta ni se descargan"
    assert kind_of(built.fields["cover_image_url"]) == "detalle"
    assert built.fields["cover_image_alt"] == "Ilustración de detalle"
    assert built.fields["og_image_url"] is None, "para compartir se usa la portada"
    # Las otras dos se conservan y el registro dice dónde.
    uploaded = [path for path, _ in store.uploads if "/portada-" in path]
    assert sorted(kind_of(path) for path in uploaded) == sorted(KINDS)
    assert sum("Portada alternativa" in note and ".webp" in note for note in built.notes) == 2
    brief = covers.briefs[0]
    assert "Fellowes Powershred 12Ms" in brief.context, "con los productos definitivos, tras las sustituciones"
    assert len(brief.photos) == 3
    assert (brief.recent_alts, brief.recent_kinds) == (("Ilustración de un tren",), ("persona",))


@pytest.mark.parametrize(
    ("covers", "reason"),
    [(FakeCovers(CoverGenerationError("rechazada")), "No se pudo generar la portada: rechazada"), (None, "OPENAI_API_KEY")],
    ids=["falla la generacion", "sin generador"],
)
def test_sin_portada_generada_queda_en_borrador_con_el_motivo(covers, reason):
    built, store, _ = _build(covers)

    assert not built.complete
    assert built.fields["cover_image_url"] is None, "nunca la foto de la carpeta"
    # El motivo va en `missing`, que es lo que manda el AdminAlert del servicio.
    assert any(reason in m for m in built.missing), built.missing
    assert not any("portada" in path for path, _ in store.uploads)


# ── estilo y variedad ─────────────────────────────────────────────────────────


def test_el_encargo_solo_cuenta_las_portadas_ilustradas_de_al_lado():
    recent = [RecentCover("detalle", "a"), RecentCover(None, "foto vieja"), RecentCover("persona", "c")]
    brief = make_brief("T", "t", None, ["X"], [], recent)
    assert brief.recent_kinds == ("detalle",), "solo las dos más cercanas"
    assert brief.recent_alts == ("a", "c")


def test_la_variante_se_lee_del_nombre_del_archivo():
    assert kind_of("https://x/blog-images/autopublish/s/portada-persona-ab12.webp") == "persona"
    assert kind_of("https://x/blog-images/autopublish/s/portada-ab12cd34.webp") is None
    assert kind_of(None) is None


def test_la_peticion_de_escenas_varia_con_el_articulo_y_es_estable():
    requests = {scene_request("T", slug, "", KINDS, ()) for slug in ("a", "b", "c", "d", "e", "f")}
    assert len(requests) > 3
    assert scene_request("T", "a", "", KINDS, ()) == scene_request("T", "a", "", KINDS, ())
    partial = scene_request("T", "a", "", ("persona",), ("Ilustración de un tren",))
    assert "- persona:" in partial and "- detalle:" not in partial and "Ilustración de un tren" in partial


def test_el_estilo_pide_comic_minimalista_sin_texto_ni_ciudad():
    prompt = paint_prompt("a robot", False)
    for rule in ("comic book", "minimalist", "NOT a 3D render", "no text", "single focal point", "no scenery"):
        assert rule in prompt
    assert "city" not in prompt and "skyline" not in prompt, "nombrarla hace que la pinte"
    assert prompt.endswith("Scene: a robot")


@pytest.mark.parametrize("scene", ["A black NAS on four rubber feet", "A round watch with two thin hands"])
@pytest.mark.parametrize("someone", [True, False])
def test_solo_la_variante_persona_lleva_a_alguien_y_si_lo_dice_la_ia(monkeypatch, scene, someone):
    """Las patas de un NAS o las agujas de un reloj no son una persona."""
    scenes = {kind: {"scene": f"{scene} {kind}", "alt": "a", "person": someone} for kind in KINDS}
    api = OpenAI(scenes=scenes)
    _generate(monkeypatch, api)
    prompts = {call["json"]["prompt"].split()[-1]: call["json"]["prompt"] for call in api.painted}
    for kind in KINDS:
        expected = someone and kind == "persona"
        assert ("five fingers" in prompts[kind]) is ("Exactly one person" in prompts[kind]) is expected
        assert ("nobody in the picture" in prompts[kind]) is not expected


def _colours(request):
    return re.findall(r"Color: «fondo ([^»]+)»", request)


def test_cada_variante_lleva_un_color_y_no_el_de_las_portadas_de_al_lado():
    first = _colours(scene_request("T", "a", "", KINDS, ()))
    assert len(set(first)) == 3
    recent = tuple(f"Ilustración de una cámara sobre fondo {colour}." for colour in first)
    assert not set(first) & set(_colours(scene_request("T", "a", "", KINDS, recent)))


def test_la_revision_rechaza_las_recargadas_y_las_que_llevan_ciudad():
    request = review_request("T", KINDS, ())
    assert "está recargada" in request and "ve una ciudad" in request


@pytest.mark.parametrize("size", [(1536, 1024), (1024, 1536), (1536, 864)])
def test_la_portada_generada_sale_en_16_9(size):
    out = io.BytesIO()
    Image.new("RGB", size, (10, 20, 30)).save(out, "PNG")
    width, height = Image.open(io.BytesIO(crop_to_cover(out.getvalue()))).size
    assert abs(width / height - 16 / 9) < 0.01


def test_una_foto_transparente_se_ensena_sobre_blanco():
    out = io.BytesIO()
    Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(out, "WEBP", lossless=True)
    assert Image.open(io.BytesIO(preview_jpeg(out.getvalue()))).getpixel((25, 25)) == (255, 255, 255)


# ── adaptador de OpenAI con `requests` simulado ───────────────────────────────


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status_code = status
        self.ok = status < 400

    def json(self):
        return self.payload


class OpenAI:
    """Responde a las tres llamadas: escenas, imagen y revisión."""

    def __init__(self, reviews=({"best": 1, "rejected": {}},), blocked=(), scenes=None):
        self.reviews = list(reviews)
        self.blocked = list(blocked)  # escenas que OpenAI rechaza, una vez cada una
        self.scenes = scenes
        self.scene_calls, self.painted, self.review_calls = [], [], []

    def __call__(self, url, **kwargs):
        if url.endswith("/images/generations"):
            prompt = kwargs["json"]["prompt"]
            self.painted.append(kwargs)
            for scene in self.blocked:
                if prompt.endswith(scene):
                    self.blocked.remove(scene)
                    return FakeResponse({"error": {"code": "moderation_blocked"}}, 400)
            out = io.BytesIO()
            Image.new("RGB", (1536, 864), (0, 0, 40)).save(out, "PNG")
            return FakeResponse({"data": [{"b64_json": base64.b64encode(out.getvalue()).decode()}]})
        content = kwargs["json"]["messages"][0]["content"]
        if "Portadas candidatas" in content[0]["text"]:
            self.review_calls.append(content)
            return self._chat(self.reviews.pop(0))
        self.scene_calls.append(content)
        answer = {kind: {"scene": f"scene {kind}", "alt": f"Ilustración de {kind}", "person": True} for kind in KINDS}
        return self._chat(answer if self.scenes is None else self.scenes)

    @staticmethod
    def _chat(answer):
        return FakeResponse({"choices": [{"message": {"content": json.dumps(answer)}}]})


def _generate(monkeypatch, api, brief=BRIEF, job=None):
    monkeypatch.setattr(openai_cover_generator.requests, "post", api)
    return OpenAICoverGenerator("sk-test", "gpt-image-2.5-flare", "gpt-6-luna").generate(brief, job or CoverJob())


def test_genera_tres_variantes_solo_con_texto_y_elige_una(monkeypatch):
    api = OpenAI(reviews=[{"best": 3, "rejected": {"1": "logo"}}])
    photo = io.BytesIO()
    Image.new("RGB", (20, 20)).save(photo, "PNG")
    result = _generate(monkeypatch, api, CoverBrief("D", "d", "", photos=(photo.getvalue(),), recent_kinds=("detalle",)))

    assert (result.best.kind, result.best.alt) == ("persona", "Ilustración de persona")
    assert [cover.kind for cover in result.others] == ["contexto", "detalle"]
    assert len(api.painted) == 3
    for call in api.painted:
        assert call["json"]["size"] == "1536x864"
        # Sin imágenes: con las fotos copiaba los logotipos y con la cabecera, la ciudad.
        assert "files" not in call
    assert len(api.scene_calls[0]) == 2, "la foto del producto la ve quien describe la escena"
    assert len(api.review_calls[0]) == 4
    assert "«detalle»: a igualdad, elige otro tipo" in api.review_calls[0][0]["text"]


def test_la_variante_rechazada_por_openai_se_repite_sola(monkeypatch):
    api = OpenAI(blocked=["scene persona"])
    result = _generate(monkeypatch, api)

    assert len(api.painted) == 4, "las otras dos no se pagan otra vez"
    assert {cover.kind for cover in (result.best, *result.others)} == set(KINDS)


def test_con_una_variante_imposible_se_publica_entre_las_otras(monkeypatch):
    result = _generate(monkeypatch, OpenAI([{"best": 2, "rejected": {}}], blocked=["scene persona"] * 2))
    assert result.best.kind == "detalle" and len(result.others) == 1


def test_si_ninguna_pasa_la_revision_se_repiten_todas(monkeypatch):
    api = OpenAI(reviews=[NONE_VALID, {"best": 2, "rejected": {}}])
    assert _generate(monkeypatch, api).best.kind == "detalle"
    assert len(api.painted) == 6


@pytest.mark.parametrize(
    ("api", "step"),
    [
        (lambda: OpenAI(scenes={}), "la IA no describió la escena"),
        (lambda: OpenAI(blocked=[f"scene {kind}" for kind in KINDS] * 2), "la API de imágenes no la generó"),
        (lambda: OpenAI([NONE_VALID] * 2), "ninguna superó la revisión .manos mal"),
        (lambda: OpenAI([{}, {}]), "no dio una revisión válida"),
    ],
    ids=["sin escena", "rechazadas", "no pasan la revision", "revision ilegible"],
)
def test_lanza_el_motivo_si_no_sale_ninguna(monkeypatch, api, step):
    with pytest.raises(CoverGenerationError, match=step):
        _generate(monkeypatch, api())


def test_si_la_ia_se_cae_no_se_da_por_rechazada(monkeypatch):
    def down(url, **kwargs):
        if url.endswith("/images/generations"):
            return FakeResponse({"error": {"code": "model_not_found"}}, 404)
        return OpenAI()(url, **kwargs)

    with pytest.raises(AIUnavailableError):
        _generate(monkeypatch, down)


SECRET = "sk-proj-SECRETO123"


class LeakyError(Exception):
    """Una excepción HTTP cuyo texto arrastra la petición (cabecera con la clave)."""


def test_la_clave_nunca_aparece_en_logs_ni_en_el_motivo(monkeypatch, caplog):
    def fake_post(url, **kwargs):
        raise LeakyError(f"fallo enviando Authorization: {kwargs['headers']['Authorization']}")

    monkeypatch.setattr(openai_cover_generator.requests, "post", fake_post)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(CoverGenerationError) as error:
        OpenAICoverGenerator(SECRET, "m", "t").generate(BRIEF, CoverJob())

    assert SECRET not in str(error.value)
    assert "LeakyError" in str(error.value)
    assert caplog.records, "el fallo se registra"
    for record in caplog.records:
        assert SECRET not in record.getMessage()
        assert record.exc_info is None, "sin traza completa en el log"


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

    async def clear_alert(self):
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
