"""Qué borradores se pueden devolver a la cola del publicador."""

from datetime import datetime, timedelta, timezone

import pytest

from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.application.requeue import skip_reason
from app.modules.blog_autopublish.domain.models import BlogDriveImport
from app.modules.blog_autopublish.domain.pruning import short_name

CREATED = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)


def _post(status="draft", edited_after=timedelta(0)):
    return BlogPost(status=status, created_at=CREATED, updated_at=CREATED + edited_after)


@pytest.mark.parametrize("status", ["needs_review", "error"])
def test_un_borrador_intacto_vuelve_a_la_cola(status):
    assert skip_reason(BlogDriveImport(status=status), _post()) is None
    assert skip_reason(BlogDriveImport(status=status), None) is None


@pytest.mark.parametrize(
    ("record", "post", "reason"),
    [
        (None, None, "registro"),
        (BlogDriveImport(status="scheduled"), _post("scheduled"), "scheduled"),
        (BlogDriveImport(status="published"), _post("published"), "published"),
        (BlogDriveImport(status="needs_review"), _post("scheduled"), "scheduled"),
        (BlogDriveImport(status="needs_review"), _post("published"), "published"),
        (BlogDriveImport(status="needs_review"), _post(edited_after=timedelta(minutes=3)), "editado"),
    ],
)
def test_lo_publicado_programado_o_editado_no_se_toca(record, post, reason):
    assert reason in skip_reason(record, post)


def test_un_nombre_recortado_no_acaba_en_una_particula():
    assert short_name("SwitchBot Monitor Calidad del Aire Interior") == "SwitchBot Monitor Calidad"
    assert short_name("Fellowes Powershred 12Ms Destructora de Papel") == "Fellowes Powershred 12Ms Destructora"
    assert short_name("Netatmo Smart Weather Station") == "Netatmo Smart Weather Station"
