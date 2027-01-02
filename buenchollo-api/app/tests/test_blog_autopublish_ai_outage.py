"""La IA caída (modelo retirado, clave, cuota, servicio) no es «el producto no
se confirma»: la pasada se para sin crear borradores ni consumir la cola y llega
un solo aviso con el motivo. Sin OpenAI real."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
import requests

from app.core import events
from app.modules.blog_autopublish.application import job
from app.modules.blog_autopublish.application.builder import ArticleBuilder, Category
from app.modules.blog_autopublish.application.service import AutopublishService, ImportResult
from app.modules.blog_autopublish.domain.ports import AIUnavailableError, CoverBrief, CoverGenerationError, FolderRef
from app.modules.blog_autopublish.infrastructure.cover_job import CoverJob
from app.modules.blog_autopublish.infrastructure import openai_chat, openai_cover_generator
from app.modules.blog_autopublish.infrastructure.openai_assistant import OpenAIEditorialAssistant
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

SECRET = "sk-proj-SECRETO123"
RETIRED = {"error": {"message": "The model `gpt-5-nano` has been deprecated", "code": "model_not_found"}}
QUOTA = {"error": {"message": "You exceeded your current quota", "code": "insufficient_quota"}}
NOW = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)


def _response(status: int, payload: dict | str) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = (payload if isinstance(payload, str) else json.dumps(payload)).encode()
    return response


def _answer(content: str) -> requests.Response:
    return _response(200, {"choices": [{"message": {"content": content}}]})


@pytest.fixture
def openai(monkeypatch):
    """Respuestas de OpenAI en orden (la última se repite) y llamadas hechas."""
    calls, replies = [], []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(openai_chat.requests, "post", post)
    monkeypatch.setattr(openai_chat.time, "sleep", lambda _s: None)
    return calls, replies


# ── qué es una caída y qué no ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("status", "payload", "reason"),
    [
        (404, RETIRED, "has been deprecated"),
        (401, {"error": {"message": "Incorrect API key", "code": "invalid_api_key"}}, "HTTP 401"),
        (403, {"error": {"message": "No access to model"}}, "HTTP 403"),
        (429, QUOTA, "insufficient_quota"),
        (503, "<html>upstream</html>", "HTTP 503"),
    ],
)
def test_un_fallo_general_lanza_ai_unavailable_con_el_motivo_real(openai, status, payload, reason):
    openai[1].append(_response(status, payload))
    with pytest.raises(AIUnavailableError, match=reason) as error:
        OpenAIEditorialAssistant(SECRET, "modelo-x").choose_category("Wearables", "Relojes", ["Audio"])
    assert "modelo-x" in str(error.value)


def test_con_la_clave_rechazada_no_se_repite_el_texto_de_openai(openai):
    openai[1].append(_response(401, {"error": {"message": "Incorrect API key provided: sk-pr***123", "code": "invalid_api_key"}}))
    with pytest.raises(AIUnavailableError, match="HTTP 401 invalid_api_key clave rechazada") as error:
        OpenAIEditorialAssistant(SECRET).substitute_query("t", "s")
    assert "sk-pr" not in str(error.value)


def test_modelo_retirado_y_sin_cuota_no_se_reintentan(openai):
    for payload, status in ((RETIRED, 404), (QUOTA, 429)):
        openai[0].clear()
        openai[1][:] = [_response(status, payload)]
        with pytest.raises(AIUnavailableError):
            OpenAIEditorialAssistant(SECRET).substitute_query("t", "s")
        assert len(openai[0]) == 1


@pytest.mark.parametrize("glitch", [_response(503, "{}"), _response(429, "{}"), requests.Timeout("lento")])
def test_un_fallo_pasajero_se_reintenta(openai, glitch):
    openai[1][:] = [glitch, _answer('{"query": "destructora"}')]
    assert OpenAIEditorialAssistant(SECRET).substitute_query("t", "s") == "destructora"


def test_una_respuesta_ilegible_no_es_una_caida(openai):
    openai[1].append(_answer("no soy JSON"))
    assert OpenAIEditorialAssistant(SECRET).substitute_query("t", "s") is None


def test_un_400_de_un_articulo_no_para_el_publicador_pero_uno_general_si(openai):
    bad = _response(400, {"error": {"message": "contenido no admitido"}})
    # La petición mínima de comprobación responde: el problema es de ese texto.
    openai[1][:] = [bad, _answer('{"ok": true}')]
    assert OpenAIEditorialAssistant(SECRET).substitute_query("t", "s") is None
    # También falla: el modelo no admite nuestros parámetros.
    openai[1][:] = [_response(400, {"error": {"message": "Unrecognized argument: reasoning_effort"}})]
    with pytest.raises(AIUnavailableError, match="reasoning_effort"):
        OpenAIEditorialAssistant(SECRET).substitute_query("t", "s")


def test_la_clave_no_sale_en_el_motivo_ni_en_el_log(openai, caplog):
    openai[1].append(requests.ConnectionError(f"fallo con Bearer {SECRET}"))
    with pytest.raises(AIUnavailableError) as error:
        OpenAIEditorialAssistant(SECRET).substitute_query("t", "s")
    assert SECRET not in str(error.value) and SECRET not in caplog.text


@pytest.mark.parametrize(
    ("status", "payload", "expected"),
    [
        (404, RETIRED, AIUnavailableError),
        (429, QUOTA, AIUnavailableError),
        (400, {"error": {"message": "size not supported", "code": "invalid_value"}}, AIUnavailableError),
        (400, {"error": {"message": "rejected", "code": "moderation_blocked"}}, CoverGenerationError),
    ],
)
def test_la_api_de_imagenes_distingue_su_caida_de_una_portada_rechazada(monkeypatch, status, payload, expected):
    monkeypatch.setattr(OpenAICoverGenerator, "_scenes", lambda self, brief, job, kinds: job.scenes.update({k: ["s", "a", False] for k in kinds}))
    monkeypatch.setattr(openai_cover_generator.requests, "post", lambda url, **kw: _response(status, payload))
    monkeypatch.setattr(openai_chat.time, "sleep", lambda _s: None)
    with pytest.raises(expected):
        OpenAICoverGenerator(SECRET, "imagen", "texto").generate(CoverBrief("Destructoras", "destructoras", ""), CoverJob())


# ── montaje, reserva y pasada ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "step", ["choose_category", "portada", "substitute_query", "write_section", "rewrite_fragments"]
)
def test_la_caida_atraviesa_el_montaje_en_cualquier_paso(step):
    assistant = FakeAssistant()

    def down(*args, **kwargs):
        raise AIUnavailableError("modelo retirado")

    if step != "portada":
        setattr(assistant, step, down)
    covers = FakeCovers(AIUnavailableError("modelo retirado") if step == "portada" else None)
    builder = ArticleBuilder(FakeSource(), FakeCatalog(), FakeRemover(), FakeStore(), assistant, covers)
    categories = [Category("1", "Otra")] if step == "choose_category" else CATEGORIES
    with pytest.raises(AIUnavailableError):
        builder.build(FOLDER, categories)


class FakeImports:
    def __init__(self):
        self.session = self
        self.known, self.released, self.alerted_at = set(), [], None

    async def scheduled_between(self, start, end):
        return False

    async def known_folder_ids(self):
        return self.known

    async def claim(self, folder_id, name, publish_at):
        self.known.add(folder_id)
        return True

    async def release(self, folder_id):
        self.known.discard(folder_id)
        self.released.append(folder_id)

    async def claim_alert(self, what, reason, now, interval):
        # La regla real (persistente y serializada) se prueba con PostgreSQL.
        if self.alerted_at and now - self.alerted_at < interval:
            return False
        self.alerted_at = now
        return True

    async def clear_alert(self):
        self.alerted_at = None

    async def commit(self):
        pass

    async def rollback(self):
        pass


def _folders(count=8):
    return [FolderRef(f"c{i}", f"Carpeta {i}", NOW + timedelta(minutes=i)) for i in range(count)]


class Source:
    def list_pending_folders(self):
        return _folders()


def _service(outcomes):
    """Servicio real (reserva y liberación) con la importación simulada."""
    service = AutopublishService.__new__(AutopublishService)
    service.imports, service._record = FakeImports(), True
    service.tried = []

    async def fake_import(folder, publish_at):
        service.tried.append(folder.id)
        outcome = outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return ImportResult(folder, outcome)

    async def sync_published():
        return 0

    service._import, service.sync_published = fake_import, sync_published
    return service


@pytest.fixture
def alerts(monkeypatch):
    sent = []

    async def publish(event):
        sent.append(event.text)

    monkeypatch.setattr(events, "publish", publish)
    monkeypatch.setattr(job, "publishes_today", lambda day, pending: True)
    return sent


def _run(service, now=NOW):
    return asyncio.run(job.run_cycle(service, Source(), now))


def test_con_la_ia_caida_la_pasada_se_para_sin_consumir_la_cola(alerts):
    service = _service([AIUnavailableError("modelo-x: HTTP 404 model_not_found")])
    summary = _run(service)

    assert service.tried == ["c0"], "no prueba más carpetas"
    assert service.imports.released == ["c0"] and service.imports.known == set()
    assert "IA" in summary
    assert len(alerts) == 1 and "HTTP 404 model_not_found" in alerts[0]


def test_un_solo_aviso_mientras_dura_la_caida(alerts):
    service = _service([AIUnavailableError("caída")])
    for hour in range(5):
        _run(service, NOW + timedelta(hours=hour))
    assert len(alerts) == 1
    _run(service, NOW + timedelta(hours=25))
    assert len(alerts) == 2, "si sigue caída al día siguiente, lo recuerda"


def test_tras_recuperarse_una_caida_nueva_vuelve_a_avisar(alerts):
    down = AIUnavailableError("caída")
    service = _service([down, "scheduled", down])
    for hour in range(3):
        _run(service, NOW + timedelta(hours=hour))
    assert len(alerts) == 2


def test_una_carpeta_que_no_usa_la_ia_no_da_la_caida_por_terminada(alerts):
    down = AIUnavailableError("caída")
    service = _service([down, "error", down])
    _run(service)
    _run(service, NOW + timedelta(hours=1))
    assert len(alerts) == 1


def test_un_borrador_normal_sigue_probando_la_siguiente_carpeta(alerts):
    service = _service(["needs_review", "scheduled"])
    _run(service)
    assert service.tried == ["c0", "c1"] and alerts == []
