"""Casos de la revisión de la #268: lo pagado no se vuelve a pagar aunque falle lo de
después, los intentos suman entre pasadas, una carpeta es de un solo proceso y nada que
venga de la IA o de la base de datos se usa sin comprobar. Sin servicios reales."""

import hashlib
import io
import json
import subprocess
import sys
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
import requests
from PIL import Image
from storage3.utils import StorageException

from app.modules.blog_autopublish.application import cover_refresh
from app.modules.blog_autopublish.application.builder import ArticleBuilder
from app.modules.blog_autopublish.application.covers import cover_path
from app.modules.blog_autopublish.domain.cover_style import KINDS, kind_of, read_review, read_scene
from app.modules.blog_autopublish.domain.ports import (
    AIUnavailableError,
    CoverGenerationError,
    StorageUnavailableError,
)
from app.modules.blog_autopublish.infrastructure import (
    cover_job,
    image_download,
    openai_chat,
    openai_cover_generator,
)
from app.modules.blog_autopublish.infrastructure.cover_job import CoverJob, CoverWorkspaceError, exclusive, safe_name
from app.modules.blog_autopublish.infrastructure.image_download import ImageDownloader, ImageDownloadError
from app.modules.blog_autopublish.infrastructure.storage import BlogImageStore
from app.tests.test_blog_autopublish_builder import (
    CATEGORIES,
    FOLDER,
    FakeAssistant,
    FakeCatalog,
    FakeRemover,
    FakeSource,
)
from app.tests.test_blog_autopublish_covers import NONE_VALID, FakeResponse, OpenAI, _generate
from scripts import blog_autopublish as cli


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(openai_chat.time, "sleep", lambda _s: None)


# ── lo pagado se guarda y se reanuda ──────────────────────────────────────────


class Bucket:
    """Storage de verdad en lo que importa: no deja subir dos veces la misma ruta."""

    def __init__(self, fail_on=None):
        self.files, self.calls, self.fail_on = {}, 0, fail_on

    def from_(self, _bucket):
        return self

    def upload(self, path, data, _options):
        self.calls += 1
        if self.calls == self.fail_on:
            raise StorageException({"statusCode": 503})
        if path in self.files:
            raise StorageException({"statusCode": 400, "error": "Duplicate", "message": "The resource already exists"})
        self.files[path] = data


def _store(bucket):
    return BlogImageStore(lambda: SimpleNamespace(storage=bucket), "https://p.supabase.co")


def test_si_storage_falla_en_la_segunda_portada_otra_pasada_no_paga_nada(monkeypatch, tmp_path):
    from app.modules.blog_autopublish.infrastructure.openai_cover_generator import OpenAICoverGenerator

    api = OpenAI()
    monkeypatch.setattr(openai_cover_generator.requests, "post", api)
    # Las tres fotos de producto van antes: la quinta subida es la segunda portada.
    bucket = Bucket(fail_on=5)

    def build():
        builder = ArticleBuilder(
            FakeSource(), FakeCatalog(), FakeRemover(), _store(bucket), FakeAssistant(),
            OpenAICoverGenerator("sk-test", "imagen", "texto"), tmp_path,
        )
        return builder.build(FOLDER, CATEGORIES)

    with pytest.raises(StorageUnavailableError):
        build()
    built = build()
    again = build()  # como si el commit del artículo hubiera fallado

    assert len(api.painted) == 3 and len(api.scene_calls) == 1 and len(api.review_calls) == 1
    covers = [path for path in bucket.files if "/portada-" in path]
    assert sorted(kind_of(path) for path in covers) == sorted(KINDS), "ni duplicadas ni perdidas"
    assert built.fields["cover_image_url"] == again.fields["cover_image_url"]


def test_si_la_revision_se_cae_otra_pasada_solo_repite_la_revision(monkeypatch, tmp_path):
    api = OpenAI()

    def no_review(url, **kwargs):
        if "Portadas candidatas" in str(kwargs.get("json")):
            raise requests.ConnectionError("caída")
        return api(url, **kwargs)

    with pytest.raises(AIUnavailableError):
        _generate(monkeypatch, no_review, job=CoverJob(tmp_path))
    assert _generate(monkeypatch, api, job=CoverJob(tmp_path)).best.kind == "frontal"
    assert (len(api.painted), len(api.scene_calls), len(api.review_calls)) == (3, 1, 1)


def _old_style(directory):
    """Como lo dejó la versión anterior, que no apuntaba el estilo."""
    state = json.loads((directory / "estado.json").read_text(encoding="utf-8"))
    state.pop("style")
    (directory / "estado.json").write_text(json.dumps(state), encoding="utf-8")


def test_lo_guardado_con_otro_estilo_no_se_reutiliza_y_sus_intentos_cuentan(monkeypatch, tmp_path):
    _generate(monkeypatch, OpenAI(), job=CoverJob(tmp_path))  # elegida, sin llegar a publicarse
    _old_style(tmp_path)
    assert set(CoverJob(tmp_path).covers) == set(KINDS), "`apply` sí publica un plan ya revisado"

    api = OpenAI()
    assert _generate(monkeypatch, api, job=CoverJob(tmp_path)).best
    assert (len(api.painted), len(api.scene_calls), len(api.review_calls)) == (3, 1, 1)
    job = CoverJob(tmp_path)
    assert set(job.paints.values()) == {2} and len(list(tmp_path.glob("*-descartada-*.webp"))) == 3
    _generate(monkeypatch, api, job=job)
    assert len(api.painted) == 3, "con el mismo estilo se reutiliza"

    _old_style(tmp_path)  # otro cambio, ya sin intentos
    with pytest.raises(CoverGenerationError, match="otro estilo"):
        _generate(monkeypatch, api, job=CoverJob(tmp_path))
    assert len(api.painted) == 3


def _urban_job(directory, paints, painting=()):
    """`estado.json` como lo escribía la versión desplegada el 2027-01-02, con sus tres variantes."""
    covers = {}
    for kind in ("contexto", "detalle", "persona"):
        (directory / f"{kind}.webp").write_bytes(image := _webp())
        if kind not in painting:
            covers[kind] = {"alt": f"Ciudad, {kind}", "sha256": hashlib.sha256(image).hexdigest()}
    (directory / "estado.json").write_text(json.dumps({
        "paints": paints, "scenes": {kind: ["a rainy city", f"Ciudad, {kind}"] for kind in painting}, "bad_scenes": 0,
        "bad_reviews": 0, "best": None if painting else "detalle", "rejected": {}, "discarded": [], "reasons": [],
        "painting": list(painting), "covers": covers,
    }), encoding="utf-8")


@pytest.mark.parametrize(("paints", "left"), [
    ({"contexto": 2, "detalle": 2, "persona": 2}, 0), ({"contexto": 2, "detalle": 2, "persona": 1}, 1),
    ({"contexto": 2, "detalle": 1}, 3), ({"persona": 1}, 5),
])
def test_los_intentos_de_las_variantes_de_antes_cuentan_en_las_de_ahora(monkeypatch, tmp_path, paints, left):
    _urban_job(tmp_path, paints)
    api = OpenAI()
    monkeypatch.setattr(openai_cover_generator, "read_review", lambda _answer, kinds: (None, dict.fromkeys(kinds, "no vale")))
    api.reviews = [NONE_VALID] * 6
    for _pass in range(3):
        with pytest.raises(CoverGenerationError):
            _generate(monkeypatch, api, job=CoverJob(tmp_path))
    assert len(api.painted) == left, "seis por artículo, sumando las de antes"


def test_las_portadas_de_antes_se_apartan_enteras_aunque_una_quedara_sin_apuntar(monkeypatch, tmp_path):
    _urban_job(tmp_path, {"contexto": 1, "detalle": 1, "persona": 1}, painting=("persona",))
    assert set(CoverJob(tmp_path).covers) == {"contexto", "detalle", "persona"}
    result = _generate(monkeypatch, OpenAI(), job=CoverJob(tmp_path))
    assert {cover.kind for cover in (result.best, *result.others)} == set(KINDS)
    assert {old["kind"] for old in CoverJob(tmp_path).discarded} == {"contexto", "detalle", "persona"}
    assert len(list(tmp_path.glob("*-descartada-*.webp"))) == 3


def test_una_escena_de_otro_estilo_no_se_pinta(monkeypatch, tmp_path):
    job = CoverJob(tmp_path)
    job.scenes = {kind: ["a rainy city", "alt"] for kind in KINDS}
    job.save()
    api = OpenAI()
    _generate(monkeypatch, api, job=CoverJob(tmp_path))
    assert len(api.scene_calls) == 1 and not any("city" in call["json"]["prompt"] for call in api.painted)


def test_sin_revisiones_disponibles_no_se_paga_otro_estilo(monkeypatch, tmp_path):
    with pytest.raises(CoverGenerationError):
        _generate(monkeypatch, OpenAI([{}, {}]), job=CoverJob(tmp_path))
    _old_style(tmp_path)
    api = OpenAI()
    with pytest.raises(CoverGenerationError, match="otro estilo"):
        _generate(monkeypatch, api, job=CoverJob(tmp_path))
    assert api.painted == api.scene_calls == []


def test_los_intentos_suman_entre_pasadas(monkeypatch, tmp_path):
    api = OpenAI([NONE_VALID] * 10)
    for _pass in range(3):
        with pytest.raises(CoverGenerationError, match="manos mal"):
            _generate(monkeypatch, api, job=CoverJob(tmp_path))
    assert len(api.painted) == 6
    assert len(CoverJob(tmp_path).discarded) == 6, "las rechazadas se conservan con su motivo"
    assert len(list(tmp_path.glob("*-descartada-*.webp"))) == 6

    CoverJob(tmp_path).allow_retry()  # lo que hace `requeue`
    with pytest.raises(CoverGenerationError):
        _generate(monkeypatch, api, job=CoverJob(tmp_path))
    assert len(api.painted) == 12


def _image_api(answer):
    """Solo falla la API de imágenes, con `answer` (excepción o respuesta)."""
    api, sent = OpenAI(), []

    def post(url, **kwargs):
        if not url.endswith("/images/generations"):
            return api(url, **kwargs)
        sent.append(url)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return post, sent


@pytest.mark.parametrize(
    "answer", [requests.ReadTimeout("sin respuesta"), requests.ConnectionError("cortada"), FakeResponse({}, 502),
     FakeResponse({"error": {"message": "The server had an error"}}, 500),
     FakeResponse({"error": {"code": "internal_error", "message": "overloaded"}}, 503)],
    ids=["plazo agotado", "corte", "pasarela", "500 con mensaje", "503 con mensaje"],
)
def test_una_respuesta_dudosa_no_se_reenvia_y_cuenta(monkeypatch, tmp_path, answer):
    post, sent = _image_api(answer)
    for expected in (3, 6):
        with pytest.raises(AIUnavailableError):
            _generate(monkeypatch, post, job=CoverJob(tmp_path))
        assert len(sent) == expected, "un envío por variante y pasada"
    with pytest.raises(CoverGenerationError, match="intentos agotados"):
        _generate(monkeypatch, post, job=CoverJob(tmp_path))
    assert len(sent) == 6


def test_una_caida_que_no_cobra_no_gasta_los_intentos(monkeypatch, tmp_path):
    post, _ = _image_api(FakeResponse({"error": {"code": "insufficient_quota", "message": "sin saldo"}}, 429))
    for _hour in range(5):
        with pytest.raises(AIUnavailableError):
            _generate(monkeypatch, post, job=CoverJob(tmp_path))
    assert _generate(monkeypatch, OpenAI(), job=CoverJob(tmp_path)).best


def test_sin_poder_guardar_no_se_gasta(monkeypatch, tmp_path):
    api = OpenAI()
    with pytest.raises(CoverWorkspaceError):
        _generate(monkeypatch, api, job=CoverJob(tmp_path / "no-existe"))
    assert api.painted == []


@pytest.mark.parametrize("damage", [b"RIFF", b"", None], ids=["a medias", "vacio", "borrado"])
def test_una_portada_danada_no_se_da_por_buena(monkeypatch, tmp_path, damage):
    _generate(monkeypatch, OpenAI(), job=CoverJob(tmp_path))
    file = tmp_path / "frontal.webp"  # la elegida
    file.unlink() if damage is None else file.write_bytes(damage)
    api = OpenAI()
    result = _generate(monkeypatch, api, job=CoverJob(tmp_path))
    assert (len(api.painted), len(api.review_calls)) == (1, 1), "se repone solo esa y se revisa otra vez"
    assert result.best.image == file.read_bytes() != damage


def _cut_before_state(monkeypatch, tmp_path, image_written):
    """El proceso muere al guardar «uso», su segundo y último intento."""
    job = CoverJob(tmp_path)
    job.spend("uso")
    write = CoverJob._write

    def dies(self, name, data):
        if name == "uso.webp":
            if image_written is not None:
                (self._directory / name).write_bytes(image_written or data)
            raise KeyboardInterrupt
        write(self, name, data)

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(CoverJob, "_write", dies)
        _generate(patch, OpenAI(), job=job)


def test_un_corte_tras_guardar_la_imagen_y_antes_de_apuntarla_no_la_pierde(monkeypatch, tmp_path):
    _cut_before_state(monkeypatch, tmp_path, b"")
    api = OpenAI()
    result = _generate(monkeypatch, api, job=CoverJob(tmp_path))
    assert api.painted == api.scene_calls == []
    assert {cover.kind: cover.alt for cover in (result.best, *result.others)}["uso"] == "Ilustración de uso"
    assert set(CoverJob(tmp_path).covers) == set(KINDS), "queda apuntada"


@pytest.mark.parametrize("left", [b"RIFF", None], ids=["a medias", "ninguna"])
def test_tras_un_corte_no_se_recupera_una_imagen_ilegible_ni_la_de_otro_intento(monkeypatch, tmp_path, left):
    (tmp_path / "uso.webp").write_bytes(_webp())  # de un intento anterior
    _cut_before_state(monkeypatch, tmp_path, left)
    assert set(CoverJob(tmp_path).covers) == {"frontal", "angulo"}


def test_una_vuelta_que_no_avanza_termina(monkeypatch):
    api = OpenAI()
    monkeypatch.setattr(openai_cover_generator, "paint_prompt", lambda *_args: 1 / 0)
    monkeypatch.setattr(CoverJob, "spend", lambda self, kind, amount=1: 1 / 0)
    with pytest.raises(CoverGenerationError, match="ZeroDivisionError"):
        _generate(monkeypatch, api)
    assert len(api.scene_calls) == 1


def test_las_descartadas_de_antes_de_requeue_no_se_pisan(monkeypatch, tmp_path):
    api = OpenAI([NONE_VALID] * 4)
    for _try in range(2):
        with pytest.raises(CoverGenerationError):
            _generate(monkeypatch, api, job=CoverJob(tmp_path))
        CoverJob(tmp_path).allow_retry()
    assert len({old["file"] for old in CoverJob(tmp_path).discarded}) == 12
    assert len(list(tmp_path.glob("*-descartada-*.webp"))) == 12


# ── un solo proceso por carpeta ───────────────────────────────────────────────


def test_otro_proceso_no_puede_usar_la_carpeta(tmp_path):
    code = (
        "import sys; from pathlib import Path\n"
        "from app.modules.blog_autopublish.infrastructure.cover_job import exclusive\n"
        "with exclusive(Path(sys.argv[1])):\n    print('dentro', flush=True); sys.stdin.read()"
    )
    other = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    try:
        assert other.stdout.readline().strip() == "dentro"
        with pytest.raises(CoverWorkspaceError, match="otro proceso"), exclusive(tmp_path):
            pass
    finally:
        other.kill()
        other.communicate()
    with exclusive(tmp_path):  # muerto el otro, queda libre
        pass


async def _busy(tmp_path, action):
    with exclusive(tmp_path), pytest.raises(CoverWorkspaceError):
        await action


@pytest.mark.asyncio
async def test_los_tres_modos_ocupan_la_carpeta(tmp_path):
    (tmp_path / "plan.json").write_text("[]", encoding="utf-8")
    await _busy(tmp_path, cover_refresh.plan(None, None, None, tmp_path))
    await _busy(tmp_path, cover_refresh.apply(None, None, tmp_path))
    await _busy(tmp_path, cover_refresh.undo(None, tmp_path))


def test_la_ruta_de_storage_depende_solo_de_la_imagen():
    assert cover_path("a", "uso", b"1") == cover_path("a", "uso", b"1") != cover_path("a", "uso", b"2")
    assert ".." not in cover_path("../../otro", "uso", b"1")


def test_storage_solo_da_por_subida_la_que_ya_existe():
    bucket = Bucket()
    url = _store(bucket).upload("a.webp", b"1", "image/webp")
    assert _store(bucket).upload("a.webp", b"1", "image/webp") == url
    with pytest.raises(StorageUnavailableError):
        _store(Bucket(fail_on=1)).upload("a.webp", b"1", "image/webp")


# ── la respuesta de la IA ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "answer",
    [
        {"best": True, "rejected": {}}, {"best": 1.0, "rejected": {}}, {"best": "1", "rejected": {}},
        {"best": 4, "rejected": {}}, {"best": -1, "rejected": {}}, {"best": 1}, {"best": 1, "rejected": ["2"]},
        {"best": 1, "rejected": {"1": "texto"}}, {"best": 1, "rejected": {"9": "texto"}},
        {"best": 1, "rejected": {"2": ""}}, {"best": 1, "rejected": {"2": 3}}, {"best": 0, "rejected": {"1": "texto"}},
    ],
)
def test_una_revision_mal_hecha_o_contradictoria_no_elige(answer):
    assert read_review(answer, KINDS) is None


def test_una_revision_valida_conserva_los_rechazos():
    assert read_review({"best": 2, "rejected": {"1": " un\nlogo "}}, KINDS) == ("angulo", {"frontal": "un logo"})
    assert read_review(NONE_VALID, KINDS)[0] is None


def test_una_revision_contradictoria_se_pide_otra_vez_sin_repintar(monkeypatch):
    api = OpenAI([{"best": 1, "rejected": {"1": "texto"}}, {"best": 2, "rejected": {"1": "texto"}}])
    result = _generate(monkeypatch, api)
    assert (result.best.kind, result.rejected) == ("angulo", {"frontal": "texto"})
    assert len(api.painted) == 3


@pytest.mark.parametrize(
    "item", [None, [], {"scene": "s"}, {"scene": " ", "alt": "a"}, {"scene": "s", "alt": "a" * 301},
             {"scene": "s" * 3001, "alt": "a"}, {"scene": 1, "alt": "a"}],
)
def test_una_escena_o_un_alt_fuera_de_medida_no_valen(item):
    assert read_scene(item) is None


# ── descargas, rutas y HTML ───────────────────────────────────────────────────


def _webp(size=(4, 4)):
    out = io.BytesIO()
    Image.new("RGB", size).save(out, "WEBP")
    return out.getvalue()


class Web:
    def __init__(self, monkeypatch, pages):
        self.pages, self.asked = pages, []
        monkeypatch.setattr(image_download.requests, "get", self)

    def __call__(self, url, **kwargs):
        assert kwargs["allow_redirects"] is False and kwargs["stream"] and kwargs["timeout"]
        self.asked.append(url)
        page = self.pages[url]
        redirect = page if isinstance(page, str) else None
        return nullcontext(SimpleNamespace(
            is_redirect=redirect is not None, headers={"location": redirect}, raise_for_status=lambda: None,
            iter_content=lambda size: (page[i:i + size] for i in range(0, len(page), size)),
        ))


OURS = "https://p.supabase.co/storage/v1/object/public/blog-images/a.webp"
AMAZON = "https://m.media-amazon.com/images/I/a.jpg"
download = ImageDownloader("https://p.supabase.co")


def test_baja_de_storage_y_de_amazon_tambien_con_redireccion(monkeypatch):
    Web(monkeypatch, {OURS: _webp(), AMAZON: OURS})
    assert download(OURS) == download(AMAZON) == _webp()


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8000/x", "http://192.168.1.3/x.webp", "https://ejemplo.com/x.webp", "file:///etc/passwd",
    "http://m.media-amazon.com/x.jpg", "https://m.media-amazon.com@10.0.0.1/x.jpg",
    "https://m.media-amazon.com:8443/x.jpg", "https://p.supabase.co/rest/v1/profiles",
])
def test_otro_origen_ni_se_pide_ni_siquiera_por_redireccion(monkeypatch, url):
    web = Web(monkeypatch, {AMAZON: url})
    for start in (url, AMAZON):
        with pytest.raises(ImageDownloadError, match="no aprobado"):
            download(start)
    assert web.asked == [AMAZON]


def test_ni_bucles_ni_archivos_enormes_ni_otra_cosa_que_una_imagen(monkeypatch):
    big = io.BytesIO()
    Image.effect_noise((64, 64), 50).convert("RGB").save(big, "JPEG")
    Web(monkeypatch, {AMAZON: big.getvalue()[:-400]})
    with pytest.raises(ImageDownloadError, match="no es una imagen"):
        download(AMAZON)
    Web(monkeypatch, {AMAZON: AMAZON, OURS: b"<html>"})
    with pytest.raises(ImageDownloadError, match="redirecciones"):
        download(AMAZON)
    with pytest.raises(ImageDownloadError, match="no es una imagen"):
        download(OURS)
    monkeypatch.setattr(image_download, "MAX_BYTES", 10)
    Web(monkeypatch, {OURS: _webp()})
    with pytest.raises(ImageDownloadError, match="pesa demasiado"):
        download(OURS)


def test_un_slug_raro_no_sale_de_la_carpeta_ni_mete_html(tmp_path):
    slug = '../../<img src=x onerror="alert(1)">'
    assert safe_name(slug) != slug and "/" not in safe_name(slug)
    assert safe_name("..") != ".." and safe_name("mejores-nas") == "mejores-nas"
    item = cover_refresh.Item(
        "1", slug, "<b>t</b>", None, None, None, kind="angulo", alts={"angulo": "<i>", "uso": "p"},
        rejected={"uso": "<u>logo"},
        discarded=[{"kind": "frontal", "alt": "", "reason": "<s>texto", "file": "frontal-descartada-1.webp"}],
    )
    cover_refresh._write_sheet(tmp_path, [item])
    sheet = (tmp_path / "revision.html").read_text(encoding="utf-8")
    assert not any(raw in sheet for raw in ("<b>", "<i>", "<u>", "<s>", "<img src=x", 'src="..'))
    assert "RECHAZADA: &lt;u&gt;logo" in sheet and "frontal-descartada-1.webp" in sheet


# ── argumentos de `covers` que no harían nada ─────────────────────────────────


@pytest.mark.parametrize("extra", [
    ["--slug", "a"], ["--limit", "1"], ["--dry-run", "--skip", "a"], ["--dry-run", "--choose", "a=uso"],
    ["--dry-run", "--limit", "0"], ["--undo", "--limit", "1"], ["--undo", "--skip", "a"],
    ["--again"], ["--undo", "--again"], ["--dry-run", "--again", "--slug", "a"],
])
def test_covers_rechaza_los_argumentos_sin_efecto_antes_de_empezar(monkeypatch, capsys, extra):
    monkeypatch.setattr(cli, "_covers", lambda args: pytest.fail("no debía empezar"))
    monkeypatch.setattr(sys, "argv", ["blog_autopublish.py", "covers", "--dir", "x", *extra])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert stop.value.code == 2 and "--" in capsys.readouterr().err


@pytest.mark.asyncio
async def test_aplicar_con_un_slug_que_no_esta_en_el_plan_no_hace_nada(tmp_path):
    (tmp_path / "plan.json").write_text(json.dumps([]), encoding="utf-8")
    with pytest.raises(ValueError, match="no están en el plan: mal-escrito"):
        await cover_refresh.apply(None, None, tmp_path, skip=["mal-escrito"])


def test_requeue_devuelve_los_intentos_y_conserva_lo_pagado(tmp_path):
    with cover_job.open_cover_job(tmp_path, "carpeta", "articulo") as job:
        job.spend("uso", 2)
        job.bad_scenes = 2
        job.save()
    cover_job.allow_retry(tmp_path, "carpeta")
    with cover_job.open_cover_job(tmp_path, "carpeta", "articulo") as job:
        assert job.missing() == KINDS
