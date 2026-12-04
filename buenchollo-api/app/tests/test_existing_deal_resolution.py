"""Autorrelleno con un ASIN que ya tiene chollo: programado, publicado o reaprovechable."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.modules.deals.domain.duplicates import classify_existing_deal
from app.modules.deals.domain.exceptions import DuplicateDealError
from app.modules.products.application.existing_deal import resolve_existing_deal

PUBLISHED_AT = datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc)
SCHEDULED_AT = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("status", "pending", "expected"),
    [
        ("scheduled", False, "scheduled"),
        ("draft", True, "scheduled"),  # programación solo de Telegram
        ("active", True, "scheduled"),  # publicado y ya reprogramado
        ("active", False, "published"),
        ("draft", False, "reusable"),
        ("expired", False, "reusable"),  # «Sin oferta»
    ],
)
def test_classify_existing_deal(status, pending, expected):
    assert classify_existing_deal(status, pending) == expected


def _deal(status, **overrides):
    base = dict(
        id="deal-1", slug="tv", title="TV", status=status,
        published_at=PUBLISHED_AT, scheduled_for=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _lookups(deal, schedule=None):
    deals = SimpleNamespace(find_by_external_id=AsyncMock(return_value=deal))
    schedules = SimpleNamespace(get_by_deal_id=AsyncMock(return_value=schedule))
    return deals, schedules


@pytest.mark.asyncio
async def test_sin_chollo_previo_no_hay_nada_que_reaprovechar():
    assert await resolve_existing_deal("B0D9WH9WLD", *_lookups(None)) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["draft", "expired"])
async def test_borrador_y_sin_oferta_se_reaprovechan_sin_avisar(status):
    assert await resolve_existing_deal("B0D9WH9WLD", *_lookups(_deal(status))) == "deal-1"


@pytest.mark.asyncio
async def test_publicado_avisa_con_su_fecha_de_publicacion():
    with pytest.raises(DuplicateDealError) as exc:
        await resolve_existing_deal("B0D9WH9WLD", *_lookups(_deal("active")))
    existing = exc.value.payload["existing_deal"]
    assert existing["state"] == "published"
    assert existing["published_at"] == PUBLISHED_AT.isoformat()


@pytest.mark.asyncio
async def test_publicado_se_reaprovecha_al_programar_de_nuevo():
    deal = _deal("active")
    published = SimpleNamespace(status="publicado", scheduled_at=PUBLISHED_AT)
    result = await resolve_existing_deal(
        "B0D9WH9WLD", *_lookups(deal, published), reuse_published=True
    )
    assert result == "deal-1"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["scheduled", "draft", "active"])
async def test_programado_bloquea_aunque_se_pida_reprogramar(status):
    pending = SimpleNamespace(status="programado", scheduled_at=SCHEDULED_AT)
    with pytest.raises(DuplicateDealError) as exc:
        await resolve_existing_deal(
            "B0D9WH9WLD", *_lookups(_deal(status), pending), reuse_published=True
        )
    existing = exc.value.payload["existing_deal"]
    assert existing["state"] == "scheduled"
    assert existing["scheduled_at"] == SCHEDULED_AT.isoformat()
