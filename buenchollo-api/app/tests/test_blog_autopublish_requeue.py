"""Qué borradores se pueden devolver a la cola del publicador."""

from datetime import datetime, timedelta, timezone

import pytest

from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.application.requeue import skip_reason
from app.modules.blog_autopublish.domain.models import AI_ALERT_KEY, BlogDriveImport
from app.modules.blog_autopublish.domain.pruning import short_name

CREATED = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)


def _post(status="draft", edited_after=timedelta(0)):
    return BlogPost(status=status, created_at=CREATED, updated_at=CREATED + edited_after)


def _record(status="needs_review", post_id="p1", folder="carpeta"):
    return BlogDriveImport(status=status, post_id=post_id, drive_folder_id=folder)


def test_un_borrador_intacto_vuelve_a_la_cola():
    assert skip_reason(_record(), _post(), same_transaction=True) is None
    assert skip_reason(_record("error", post_id=None), None, same_transaction=False) is None


@pytest.mark.parametrize(
    ("record", "post", "same_transaction", "reason"),
    [
        (None, None, False, "registro"),
        (_record("scheduled"), _post("scheduled"), True, "scheduled"),
        (_record("published"), _post("published"), True, "published"),
        (_record(), _post("scheduled"), True, "scheduled"),
        (_record(), _post("published"), True, "published"),
        (_record(), _post(), False, "editado"),
        (_record(), _post(edited_after=timedelta(seconds=1)), True, "editado"),
        (_record(post_id=None), None, False, "ya no existe"),
        (_record("error", post_id=None, folder=AI_ALERT_KEY), None, False, "aviso"),
    ],
)
def test_ante_la_duda_no_se_toca(record, post, same_transaction, reason):
    assert reason in skip_reason(record, post, same_transaction=same_transaction)


def test_un_nombre_recortado_no_acaba_en_una_particula():
    assert short_name("SwitchBot Monitor Calidad del Aire Interior") == "SwitchBot Monitor Calidad"
    assert short_name("Fellowes Powershred 12Ms Destructora de Papel") == "Fellowes Powershred 12Ms Destructora"
    assert short_name("Netatmo Smart Weather Station") == "Netatmo Smart Weather Station"
