"""Tamaño máximo de las peticiones y errores 422 sin la entrada recibida."""
import pytest
from fastapi.testclient import TestClient

from app.core.body_limit import DEFAULT_MAX_BYTES
from app.main import app
from app.modules.blog.domain.content import MAX_DOCUMENT_CHARS

BIG = str(DEFAULT_MAX_BYTES + 1)


@pytest.fixture
def client():
    return TestClient(app)


@pytest.mark.parametrize("path", ["/v1/analytics/events", "/v1/store-search", "/v1/blog/admin/posts", "/v1/submissions"])
@pytest.mark.parametrize("method", ["POST", "PUT"])
def test_un_cuerpo_enorme_da_413(client, path, method):
    r = client.request(method, path, content=b"{}", headers={"content-type": "application/json", "content-length": BIG})
    assert r.status_code == 413
    assert "1 MB" in r.json()["detail"]
    assert "imagen" not in r.json()["detail"]


def test_un_cuerpo_enorme_sin_content_length_da_413(client):
    def chunks():
        yield b'{"path": "'
        for _ in range(3):
            yield b"x" * (DEFAULT_MAX_BYTES // 2)
        yield b'"}'

    r = client.post("/v1/analytics/events", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413
    assert "1 MB" in r.json()["detail"]


def test_el_limite_deja_sitio_al_documento_mas_grande_del_blog():
    assert DEFAULT_MAX_BYTES >= 3 * MAX_DOCUMENT_CHARS


def test_las_imagenes_conservan_su_limite_propio(client):
    r = client.post(
        "/v1/submissions/images",
        content=b"x",
        headers={"content-type": "multipart/form-data; boundary=b", "content-length": str(2 * DEFAULT_MAX_BYTES)},
    )
    assert r.status_code != 413


def test_el_422_no_devuelve_la_entrada(client):
    marker = "texto-del-usuario"
    r = client.post("/v1/analytics/events", json={"campo": marker * 1000})
    assert r.status_code == 422
    assert marker not in r.text
    detail = r.json()["detail"]
    assert detail
    for error in detail:
        assert set(error) == {"loc", "msg", "type"}
        assert error["loc"][0] == "body"


def test_el_422_de_un_json_roto_tampoco(client):
    r = client.post("/v1/analytics/events", content=b'{"a": texto-roto', headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert "texto-roto" not in r.text
    assert set(r.json()["detail"][0]) == {"loc", "msg", "type"}
