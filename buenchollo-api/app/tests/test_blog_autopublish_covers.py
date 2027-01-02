"""Portadas ilustradas: siempre se generan (aunque la carpeta traiga imágenes), en tres
variantes, y si eso falla el artículo se queda en borrador. Sin OpenAI real."""

import asyncio
import base64
import io
import json
import logging
from datetime import datetime, timezone

import pytest
from PIL import Image

from app.modules.blog_autopublish.application.builder import ArticleBuilder
from app.modules.blog_autopublish.application.covers import RecentCover, make_brief
from app.modules.blog_autopublish.domain.cover_style import KINDS, kind_of, scene_request
from app.modules.blog_autopublish.domain.ports import AIUnavailableError, CoverBrief, CoverGenerationError
from app.modules.blog_autopublish.infrastructure import openai_cover_generator
from app.modules.blog_autopublish.infrastructure.cover_canvas import compose_cover
from app.modules.blog_autopublish.infrastructure.cover_job import CoverJob
from app.modules.blog_autopublish.infrastructure.image_tools import ImageProcessingError, preview_jpeg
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
    built, store, downloaded = _build(covers, [RecentCover("uso", "Ilustración de un tren")])

    assert built.complete, built.missing
    assert set(downloaded) == {"md"}, "las portadas de la carpeta ni se descargan"
    assert kind_of(built.fields["cover_image_url"]) == "angulo"
    assert built.fields["cover_image_alt"] == "Ilustración de angulo"
    assert built.fields["og_image_url"] is None, "para compartir se usa la portada"
    # Las otras dos se conservan y el registro dice dónde.
    uploaded = [path for path, _ in store.uploads if "/portada-" in path]
    assert sorted(kind_of(path) for path in uploaded) == sorted(KINDS)
    assert sum("Portada alternativa" in note and ".webp" in note for note in built.notes) == 2
    brief = covers.briefs[0]
    assert "Fellowes Powershred 12Ms" in brief.context, "con los productos definitivos, tras las sustituciones"
    assert len(brief.photos) == 3
    assert (brief.recent_alts, brief.recent_kinds) == (("Ilustración de un tren",), ("uso",))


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
    recent = [RecentCover("angulo", "a"), RecentCover(None, "foto vieja"), RecentCover("uso", "c")]
    brief = make_brief("T", "t", None, ["X"], [], recent)
    assert brief.recent_kinds == ("angulo",), "solo las dos más cercanas"
    assert brief.recent_alts == ("a", "c")


def test_la_variante_se_lee_del_nombre_del_archivo():
    assert kind_of("https://x/blog-images/autopublish/s/portada-persona-ab12.webp") == "persona", "las de estilos anteriores"
    assert kind_of("https://x/blog-images/autopublish/s/portada-ab12cd34.webp") is None
    assert kind_of("https://x/blog-images/autopublish/s/portada-angulo-ab12.webp") == "angulo"
    assert kind_of(None) is None


def test_la_peticion_solo_describe_las_variantes_que_faltan():
    partial = scene_request("T", "", ("uso",), ("Ilustración de un tren",))
    assert "- uso:" in partial and "- angulo:" not in partial and "Ilustración de un tren" in partial


@pytest.mark.parametrize("scene", ["A black NAS on four rubber feet", "A round watch with two thin hands"])
def test_ninguna_variante_pide_personas_aunque_la_pieza_se_llame_igual(monkeypatch, scene):
    api = OpenAI(scenes={kind: {"scene": scene, "alt": "a"} for kind in KINDS})
    _generate(monkeypatch, api)
    for call in api.painted:
        prompt = call["json"]["prompt"]
        assert prompt.endswith(f"Product: {scene}") and "one single product" in prompt and "no ground, table, wall, scenery, people" in prompt
        assert "fingers" not in prompt and "person" not in prompt, "nombrarlas hace que las pinte"


# ── lienzo ────────────────────────────────────────────────────────────────────


def _cut(size=(300, 300), box=(100, 100, 200, 200), colour=(255, 255, 255, 254), veil=None, rest=None, line=5):
    picture = Image.new("RGBA", size, (0, 0, 0, 0))
    if veil:
        picture.paste((200, 220, 255, veil), (0, 0, size[0], size[1]))
    picture.paste((0, 0, 0, colour[3]), box)  # el contorno de tinta
    picture.paste(colour, (box[0] + line, box[1] + line, box[2] - line, box[3] - line))
    if rest:
        picture.paste((255, 255, 255, 254), rest)
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def _cover(image):
    cover = Image.open(io.BytesIO(compose_cover(image)))
    assert cover.size == (1536, 864)
    return cover


def _product_box(cover):
    return cover.convert("L").point(lambda value: 255 if value > 200 or value < 8 else 0).getbbox()


def test_el_fondo_es_el_mismo_azul_pinte_lo_que_pinte_la_ia():
    one, other = _cover(_cut()), _cover(_cut(box=(20, 120, 280, 180), colour=(240, 200, 60, 254)))
    for point in ((5, 5), (1530, 5), (5, 858), (1530, 858), (768, 20)):
        assert one.getpixel(point) == other.getpixel(point)
        red, green, blue = one.getpixel(point)
        assert blue > 140 and blue > green > red


@pytest.mark.parametrize("box", [(100, 100, 200, 200), (10, 20, 60, 70), (20, 130, 280, 170), (130, 20, 170, 280)])
def test_el_producto_sale_centrado_y_con_aire(box):
    left, top, right, bottom = _product_box(_cover(_cut(box=box)))
    assert abs((left + right) / 2 - 768) <= 2 and abs((top + bottom) / 2 - 432) <= 2
    assert right - left <= 1536 * 0.63 and bottom - top <= 864 * 0.79
    assert max((right - left) / 1536, (bottom - top) / 864) > 0.55, "grande"


def test_un_velo_alrededor_no_llega_a_la_portada():
    clean, veiled = _cover(_cut()), _cover(_cut(veil=90))
    left, top, right, bottom = _product_box(clean)
    for area in ((0, 0, 1536, top - 10), (0, 0, left - 10, 864), (right + 35, 0, 1536, 864), (0, bottom + 35, 1536, 864)):
        assert veiled.crop(area).tobytes() == clean.crop(area).tobytes()


@pytest.mark.parametrize("rest", [(0, 0, 1, 1), (290, 10, 296, 16)])
def test_un_resto_suelto_ni_descentra_el_producto_ni_sale(rest):
    assert _cover(_cut(rest=rest)).tobytes() == _cover(_cut()).tobytes()


def test_una_segunda_pieza_del_producto_se_conserva():
    assert _cover(_cut(rest=(220, 130, 250, 160))).tobytes() != _cover(_cut()).tobytes()


@pytest.mark.parametrize("scale", [1, 0.5, 0.3, 0.2])
def test_el_mismo_producto_vale_a_cualquier_tamano(scale):
    """La IA lo dibuja más grande o más pequeño; el lienzo lo iguala."""
    size = round(700 * scale)
    start = (1024 - size) // 2
    cover = _cover(_cut((1024, 1024), (start, start, start + size, start + size), line=round(10 * scale)))
    expected = _product_box(_cover(_cut((1024, 1024), (162, 162, 862, 862), line=10)))
    assert all(abs(a - b) <= 2 for a, b in zip(_product_box(cover), expected))


def test_un_trazo_fino_llega_a_la_revision_sin_gastar_otro_intento(monkeypatch):
    image = base64.b64encode(_cut((1024, 1024), (200, 300, 800, 700), colour=(120, 130, 140, 254), line=2)).decode()
    api = OpenAI()

    def thin(url, **kwargs):
        answer = api(url, **kwargs)
        return FakeResponse({"data": [{"b64_json": image}]}) if url.endswith("/images/generations") else answer

    assert _generate(monkeypatch, thin).best
    assert (len(api.painted), len(api.review_calls)) == (3, 1)


@pytest.mark.parametrize("image", [
    _cut(box=(0, 0, 300, 300)), _cut(box=(100, 100, 111, 111)), _cut(colour=(255, 255, 255, 60)),
    _cut(box=(0, 100, 120, 200)), _cut(box=(100, 180, 200, 300)),
], ids=["con fondo", "casi vacia", "borrada", "cortado a la izquierda", "cortado por abajo"])
def test_sin_producto_recortado_no_hay_portada(image):
    with pytest.raises(ImageProcessingError):
        compose_cover(image)


def test_si_el_lienzo_cambia_lo_guardado_es_de_otro_estilo():
    import importlib

    from app.modules.blog_autopublish.domain import cover_style

    source = importlib.util.find_spec(cover_style.__name__).loader.get_source(cover_style.__name__)
    changed = {"__name__": "otro"}
    exec(source.replace("#1E66DC", "#1E66DD"), changed)  # noqa: S102 — el propio módulo, con otro azul
    assert changed["STYLE_VERSION"] != cover_style.STYLE_VERSION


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
            return FakeResponse({"data": [{"b64_json": base64.b64encode(_cut()).decode()}]})
        content = kwargs["json"]["messages"][0]["content"]
        if "Portadas candidatas" in content[0]["text"]:
            self.review_calls.append(content)
            return self._chat(self.reviews.pop(0))
        self.scene_calls.append(content)
        answer = {kind: {"scene": f"scene {kind}", "alt": f"Ilustración de {kind}"} for kind in KINDS}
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
    result = _generate(monkeypatch, api, CoverBrief("D", "d", "", photos=(photo.getvalue(),), recent_kinds=("angulo",)))

    assert (result.best.kind, result.best.alt) == ("uso", "Ilustración de uso")
    assert [cover.kind for cover in result.others] == ["frontal", "angulo"]
    assert len(api.painted) == 3
    for call in api.painted:
        assert (call["json"]["background"], call["json"]["output_format"]) == ("transparent", "png")
        # Sin imágenes: con las fotos copiaba los logotipos.
        assert "files" not in call
    assert len(api.scene_calls[0]) == 2, "la foto del producto la ve quien describe la escena"
    assert len(api.review_calls[0]) == 4
    assert "«angulo»: a igualdad, elige otro tipo" in api.review_calls[0][0]["text"]


def test_la_variante_rechazada_por_openai_se_repite_sola(monkeypatch):
    api = OpenAI(blocked=["scene uso"])
    result = _generate(monkeypatch, api)

    assert len(api.painted) == 4, "las otras dos no se pagan otra vez"
    assert {cover.kind for cover in (result.best, *result.others)} == set(KINDS)


def test_con_una_variante_imposible_se_publica_entre_las_otras(monkeypatch):
    result = _generate(monkeypatch, OpenAI([{"best": 2, "rejected": {}}], blocked=["scene uso"] * 2))
    assert result.best.kind == "angulo" and len(result.others) == 1


def test_si_ninguna_pasa_la_revision_se_repiten_todas(monkeypatch):
    api = OpenAI(reviews=[NONE_VALID, {"best": 2, "rejected": {}}])
    assert _generate(monkeypatch, api).best.kind == "angulo"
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
