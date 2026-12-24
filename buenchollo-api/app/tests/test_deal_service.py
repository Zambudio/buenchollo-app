"""Tests unitarios para DealService.

No requieren BD ni red: el repositorio y AlertMatcher se mockean. Verifican
que la lógica de aplicación (autogenerar slug, asignar created_by según el
perfil, disparar notificaciones de alertas) se comporta como esperamos.

Se mockean también los modelos SQLAlchemy con SimpleNamespace para no
inicializar el mapper completo (que requeriría todos los módulos cargados).
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from app.core.discount import DiscountTooLow
from app.modules.deals.application.deal_service import DealService


def _stub_deal(status: str = "active", **overrides):
    base = dict(
        id="11111111-1111-1111-1111-111111111111",
        title="Producto X",
        slug="producto-x",
        current_price=99.99,
        previous_price=None,
        affiliate_url="https://example.com/p",
        status=status,
        created_by=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _build_service(*, has_profile: bool = True, with_matcher: bool = True):
    repo = MagicMock()
    repo.user_has_profile = AsyncMock(return_value=has_profile)
    # Capturamos el dict pasado a create() para inspeccionar lo construido por el servicio.
    # El servicio invoca Deal(**deal_data) — está patcheado a SimpleNamespace —
    # y pasa el resultado a repo.create. Devolvemos el mismo objeto con un id
    # asignado, simulando la persistencia.
    def _assign_id(deal_obj):
        deal_obj.id = "11111111-1111-1111-1111-111111111111"
        return deal_obj
    repo.create = AsyncMock(side_effect=_assign_id)
    repo.get_by_id = AsyncMock(side_effect=lambda _id: _stub_deal())
    repo.reload = AsyncMock(side_effect=lambda _id: _stub_deal())
    repo.update = AsyncMock()
    repo.delete = AsyncMock()
    # Por defecto no hay duplicado de ASIN. Los tests que necesiten simular un
    # choque sobreescriben este AsyncMock devolviendo un stub de deal.
    repo.find_by_external_id = AsyncMock(return_value=None)

    matcher = None
    if with_matcher:
        matcher = MagicMock()
        matcher.notify_matching_alerts = AsyncMock(return_value=0)

    return DealService(repo, matcher), repo, matcher


@pytest.fixture(autouse=True)
def _patch_deal_constructor():
    """Sustituye `Deal(**deal_data)` por un SimpleNamespace equivalente. Así no
    necesitamos que el mapper SQLAlchemy esté completamente inicializado."""
    with patch("app.modules.deals.application.deal_service.Deal", side_effect=lambda **kw: SimpleNamespace(**kw)):
        yield


@pytest.mark.asyncio
async def test_create_deal_autogenera_slug_cuando_falta():
    service, repo, _ = _build_service()

    await service.create_deal({"title": "Mi Chollo Tope", "current_price": 10.0}, "user-1")

    created_deal = repo.create.call_args.args[0]
    assert created_deal.slug, "el slug no se ha generado"
    assert created_deal.slug.startswith("mi-chollo-tope")


@pytest.mark.asyncio
async def test_create_deal_asigna_created_by_cuando_el_perfil_existe():
    service, repo, _ = _build_service(has_profile=True)

    await service.create_deal({"title": "X", "current_price": 1.0}, "user-1")

    created = repo.create.call_args.args[0]
    assert created.created_by == "user-1"


@pytest.mark.asyncio
async def test_create_deal_omite_created_by_cuando_no_hay_perfil():
    service, repo, _ = _build_service(has_profile=False)

    await service.create_deal(
        {"title": "X", "current_price": 1.0, "created_by": "user-1"},
        "user-1",
    )

    created = repo.create.call_args.args[0]
    assert getattr(created, "created_by", None) is None


@pytest.mark.asyncio
async def test_create_deal_dispara_matcher_si_status_active():
    service, repo, matcher = _build_service()
    repo.get_by_id = AsyncMock(side_effect=lambda _id: _stub_deal(status="active"))

    await service.create_deal({"title": "X", "current_price": 1.0}, "user-1")

    matcher.notify_matching_alerts.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_deal_no_dispara_matcher_si_status_no_active():
    service, repo, matcher = _build_service()
    repo.get_by_id = AsyncMock(side_effect=lambda _id: _stub_deal(status="draft"))

    await service.create_deal({"title": "X", "current_price": 1.0}, "user-1")

    matcher.notify_matching_alerts.assert_not_called()


@pytest.mark.asyncio
async def test_update_deal_aplica_cambios_y_dispara_matcher():
    service, repo, matcher = _build_service()
    existing = _stub_deal(status="active", title="Antiguo")
    repo.get_by_id = AsyncMock(return_value=existing)
    repo.reload = AsyncMock(return_value=existing)

    result = await service.update_deal("id-x", {"title": "Nuevo título", "current_price": 79.0})

    assert existing.title == "Nuevo título"
    assert existing.current_price == 79.0
    matcher.notify_matching_alerts.assert_awaited_once()
    assert result is existing


@pytest.mark.asyncio
async def test_cambiar_el_estado_a_mano_desmarca_el_borrador_aparcado():
    service, repo, _ = _build_service()
    parked = _stub_deal(status="draft", parked_reason="price_increase")
    repo.get_by_id = AsyncMock(return_value=parked)

    await service.update_deal("id-x", {"title": "Otro título", "status": "draft"})
    assert parked.parked_reason == "price_increase"  # editar no lo desmarca

    await service.update_deal("id-x", {"status": "scheduled"})
    assert parked.parked_reason is None


@pytest.mark.asyncio
async def test_update_deal_devuelve_none_si_no_existe():
    service, repo, matcher = _build_service()
    repo.get_by_id = AsyncMock(return_value=None)

    result = await service.update_deal("id-x", {"title": "x"})

    assert result is None
    matcher.notify_matching_alerts.assert_not_called()


@pytest.mark.asyncio
async def test_create_deal_funciona_sin_matcher_inyectado():
    service, repo, _ = _build_service(with_matcher=False)

    deal = await service.create_deal({"title": "X", "current_price": 1.0}, "user-1")

    assert deal is not None  # no explota aunque matcher sea None


# ── Deduplicación por external_id (ASIN) ─────────────────────────────────────

from app.modules.deals.domain.exceptions import DuplicateDealError  # noqa: E402


@pytest.mark.asyncio
async def test_create_deal_falla_si_external_id_ya_existe():
    service, repo, _ = _build_service()
    repo.find_by_external_id = AsyncMock(
        return_value=_stub_deal(id="otro-id", slug="producto-x", title="Producto X")
    )

    with pytest.raises(DuplicateDealError) as exc_info:
        await service.create_deal(
            {"title": "Nuevo", "current_price": 9.99, "external_id": "B0DABC1234"},
            "user-1",
        )

    repo.create.assert_not_called()
    assert exc_info.value.http_status == 409
    payload = exc_info.value.payload
    assert payload["code"] == "DUPLICATE_DEAL"
    assert payload["existing_deal"] == {
        "id": "otro-id",
        "slug": "producto-x",
        "title": "Producto X",
    }


@pytest.mark.asyncio
async def test_create_deal_ok_con_external_id_unico():
    service, repo, _ = _build_service()
    # find_by_external_id devuelve None por defecto en _build_service.

    await service.create_deal(
        {"title": "Nuevo", "current_price": 9.99, "external_id": "B0DABC1234"},
        "user-1",
    )

    repo.find_by_external_id.assert_awaited_once_with("B0DABC1234", exclude_id=None)
    repo.create.assert_called_once()


@pytest.mark.asyncio
async def test_update_deal_falla_si_external_id_choca_con_otro():
    service, repo, _ = _build_service()
    repo.get_by_id = AsyncMock(return_value=_stub_deal(id="propio-id"))
    repo.find_by_external_id = AsyncMock(
        return_value=_stub_deal(id="otro-id", slug="producto-x", title="Producto X")
    )

    with pytest.raises(DuplicateDealError):
        await service.update_deal("propio-id", {"external_id": "B0NEW00000"})

    repo.update.assert_not_called()
    repo.find_by_external_id.assert_awaited_once_with(
        "B0NEW00000", exclude_id="propio-id"
    )


@pytest.mark.asyncio
async def test_update_deal_ok_si_external_id_no_viene_en_el_payload():
    """Si el PUT no toca external_id, no se valida nada (evita query inútil)."""
    service, repo, _ = _build_service()
    repo.get_by_id = AsyncMock(return_value=_stub_deal(id="propio-id"))

    await service.update_deal("propio-id", {"title": "Sólo cambio el título"})

    repo.find_by_external_id.assert_not_called()
    repo.update.assert_awaited_once()


# --- Catálogo permanente: dar de alta un producto ya conocido ---


def _expired_existing(**overrides):
    base = dict(
        id="existente-id", slug="producto-existente", title="Viejo", status="expired",
        offer_end_reason="price_increase", current_price=120.0, offer_price=99.0,
        published_at=None, created_by="autor-viejo", listing_id="listing-1", external_id="B0DABC1234",
        votes_up=7, scheduled_for=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.mark.asyncio
async def test_alta_de_asin_expirado_reactiva_mismo_deal():
    service, repo, matcher = _build_service()
    existing = _expired_existing()
    repo.find_by_external_id = AsyncMock(return_value=existing)
    repo.get_by_id = AsyncMock(return_value=existing)
    repo.reload = AsyncMock(return_value=existing)

    deal = await service.create_deal(
        {"title": "Nuevo título", "current_price": 89.0, "external_id": "B0DABC1234",
         "affiliate_url": "https://www.amazon.es/dp/B0DABC1234", "status": "active"},
        "user-1",
    )

    repo.create.assert_not_called()
    assert deal is existing
    assert existing.slug == "producto-existente"
    assert existing.title == "Nuevo título"
    assert existing.status == "active"
    assert existing.offer_end_reason is None
    assert existing.offer_price == 89.0
    assert existing.published_at is not None
    assert existing.created_by == "user-1"
    assert existing.votes_up == 7
    matcher.notify_matching_alerts.assert_awaited_once_with(existing)


@pytest.mark.asyncio
async def test_alta_con_revive_id_reactiva_ese_deal():
    service, repo, _ = _build_service()
    existing = _expired_existing(id="por-url")
    repo.get_by_id = AsyncMock(return_value=existing)
    repo.reload = AsyncMock(return_value=existing)

    deal = await service.create_deal(
        {"title": "X", "current_price": 10.0, "affiliate_url": "https://tienda.es/p"},
        "user-1",
        revive_id="por-url",
    )

    assert deal is existing and existing.status == "active"
    repo.create.assert_not_called()


@pytest.mark.asyncio
async def test_alta_programada_de_asin_expirado_queda_programada():
    service, repo, matcher = _build_service()
    existing = _expired_existing()
    repo.find_by_external_id = AsyncMock(return_value=existing)
    repo.get_by_id = AsyncMock(return_value=existing)
    repo.reload = AsyncMock(return_value=existing)

    await service.create_deal(
        {"title": "X", "current_price": 10.0, "external_id": "B0DABC1234", "status": "scheduled",
         "scheduled_for": "2026-12-01T10:00:00Z"},
        "user-1",
    )

    assert existing.status == "scheduled"
    assert existing.published_at is None
    matcher.notify_matching_alerts.assert_not_awaited()


@pytest.mark.parametrize("status", ["active", "draft", "scheduled"])
@pytest.mark.asyncio
async def test_alta_de_asin_vivo_sigue_dando_duplicado(status):
    service, repo, _ = _build_service()
    repo.find_by_external_id = AsyncMock(return_value=_expired_existing(status=status))

    with pytest.raises(DuplicateDealError):
        await service.create_deal({"title": "X", "current_price": 1.0, "external_id": "B0DABC1234"}, "user-1")


@pytest.mark.asyncio
async def test_alta_nueva_enlaza_catalogo():
    repo_service, repo, _ = _build_service()
    catalog = MagicMock()
    catalog.link_new_deal = AsyncMock()
    service = DealService(repo, None, catalog)

    await service.create_deal({"title": "Nuevo", "current_price": 9.99, "external_id": "B0NEW00001"}, "user-1")

    catalog.link_new_deal.assert_awaited_once()
    linked = catalog.link_new_deal.await_args.args[0]
    assert linked.external_id == "B0NEW00001"


@pytest.mark.asyncio
async def test_reactivar_deal_sin_listing_lo_enlaza():
    _, repo, _ = _build_service()
    existing = _expired_existing(listing_id=None)
    repo.find_by_external_id = AsyncMock(return_value=existing)
    repo.get_by_id = AsyncMock(return_value=existing)
    repo.reload = AsyncMock(return_value=existing)
    catalog = MagicMock()
    catalog.link_new_deal = AsyncMock()
    service = DealService(repo, None, catalog)

    await service.create_deal({"title": "X", "current_price": 5.0, "external_id": "B0DABC1234"}, "user-1")

    catalog.link_new_deal.assert_awaited_once_with(existing)


@pytest.mark.asyncio
async def test_borrar_deal_limpia_su_producto_si_queda_huerfano():
    _, repo, _ = _build_service()
    repo.get_by_id = AsyncMock(return_value=_stub_deal(product_id="product-1"))
    catalog = MagicMock()
    catalog.delete_product_if_orphan = AsyncMock(return_value=True)
    service = DealService(repo, None, catalog)

    assert await service.delete_deal("11111111-1111-1111-1111-111111111111") is True

    repo.delete.assert_awaited_once()
    catalog.delete_product_if_orphan.assert_awaited_once_with("product-1")


@pytest.mark.asyncio
async def test_reactivar_limpia_los_datos_de_la_oferta_anterior():
    """Sin esto, un chollo caducado por fecha revivía con su expires_at pasado y
    mark_expired_deals lo volvía a caducar en < 5 min (tras avisar a las alertas)."""
    service, repo, _ = _build_service()
    existing = _expired_existing(
        offer_end_reason="expired_date", expires_at="2026-10-01T00:00:00Z", coupon_code="VIEJO10",
        previous_price=150.0, discount_percentage=33, savings_amount=50.0, scheduled_for=None,
    )
    repo.find_by_external_id = AsyncMock(return_value=existing)
    repo.get_by_id = AsyncMock(return_value=existing)
    repo.reload = AsyncMock(return_value=existing)

    await service.create_deal({"title": "X", "current_price": 90.0, "external_id": "B0DABC1234"}, "user-1")

    assert existing.expires_at is None
    assert existing.coupon_code is None
    assert existing.previous_price is None
    assert existing.discount_percentage is None
    assert existing.savings_amount is None


@pytest.mark.asyncio
async def test_reactivar_conserva_los_datos_de_oferta_que_vienen_en_el_alta():
    service, repo, _ = _build_service()
    existing = _expired_existing(expires_at="2026-10-01T00:00:00Z", coupon_code="VIEJO10")
    repo.find_by_external_id = AsyncMock(return_value=existing)
    repo.get_by_id = AsyncMock(return_value=existing)
    repo.reload = AsyncMock(return_value=existing)

    await service.create_deal(
        {"title": "X", "current_price": 90.0, "external_id": "B0DABC1234",
         "expires_at": "2026-12-31T23:59:00Z", "coupon_code": "NUEVO5", "previous_price": 120.0},
        "user-1",
    )

    assert existing.expires_at == "2026-12-31T23:59:00Z"
    assert existing.coupon_code == "NUEVO5"
    assert existing.previous_price == 120.0


@pytest.mark.asyncio
async def test_reactivar_deal_con_listing_apunta_el_precio_en_el_historico():
    _, repo, _ = _build_service()
    existing = _expired_existing(listing_id="listing-1")
    repo.find_by_external_id = AsyncMock(return_value=existing)
    repo.reload = AsyncMock(return_value=existing)
    catalog = MagicMock()
    catalog.link_new_deal = AsyncMock()
    catalog.restart_unavailability = AsyncMock()
    catalog.record_deal_price = AsyncMock()
    service = DealService(repo, None, catalog)

    await service.create_deal({"title": "X", "current_price": 5.0, "external_id": "B0DABC1234"}, "user-1")

    catalog.link_new_deal.assert_not_awaited()
    catalog.restart_unavailability.assert_awaited_once_with("listing-1")
    catalog.record_deal_price.assert_awaited_once_with(existing)


@pytest.mark.asyncio
@pytest.mark.parametrize(("payload", "recorded"), [({"current_price": 79.0}, True), ({"title": "Otro"}, False)])
async def test_editar_precio_apunta_en_el_historico(payload, recorded):
    _, repo, _ = _build_service()
    deal = _stub_deal(listing_id="listing-1", product_id="product-1")
    repo.get_by_id = AsyncMock(return_value=deal)
    catalog = MagicMock()
    catalog.record_deal_price = AsyncMock()
    service = DealService(repo, None, catalog)

    await service.update_deal(deal.id, payload)

    assert catalog.record_deal_price.await_count == (1 if recorded else 0)


@pytest.mark.asyncio
async def test_alta_normaliza_el_titulo():
    service, repo, _ = _build_service()
    await service.create_deal({"title": "Altavoz Bluetooth 6.0，Negro™", "current_price": 9.99}, "user-1")
    assert repo.create.await_args.args[0].title == "Altavoz Bluetooth 6.0, Negro"


@pytest.mark.asyncio
async def test_editar_normaliza_el_titulo():
    service, repo, _ = _build_service()
    deal = _stub_deal()
    repo.get_by_id = AsyncMock(return_value=deal)
    await service.update_deal(deal.id, {"title": "CABLE DE CARGA PARA EL MOVIL"})
    assert deal.title == "Cable de Carga para el Movil"


@pytest.mark.asyncio
async def test_reaprovechar_un_publicado_no_adelanta_su_fecha_de_publicacion():
    service, repo, _ = _build_service()
    published_at = object()
    existing = _expired_existing(status="active", published_at=published_at)
    repo.get_by_id = AsyncMock(return_value=existing)
    repo.reload = AsyncMock(return_value=existing)

    await service.create_deal(
        {"title": "TV", "current_price": 15.0, "affiliate_url": "https://amazon.es/dp/B0DABC1234",
         "status": "active"},
        "user-1",
        revive_id="existente-id",
    )

    assert existing.current_price == 15.0
    assert existing.published_at is published_at


@pytest.mark.asyncio
@pytest.mark.parametrize("data, passes", [
    ({"current_price": 619.90, "previous_price": 619.99}, False),  # sin «status» sale activo
    ({"current_price": 95, "previous_price": 100, "status": "active"}, False),
    ({"current_price": 95, "previous_price": 100, "status": "scheduled"}, False),
    ({"current_price": 90.5, "previous_price": 100, "status": "active"}, True),
    ({"current_price": 95, "status": "active"}, True),  # sin precio anterior
    ({"current_price": 95, "previous_price": 100, "status": "draft"}, True),
    # Los automáticos tienen su propio mínimo, que comprueba el publicador.
    ({"current_price": 95, "previous_price": 100, "price_reference_type": "amazon_was_price"}, True),
])
async def test_publicar_solo_en_la_web_exige_el_descuento_minimo(data, passes):
    service, repo, matcher = _build_service()
    if passes:
        await service.create_deal({"title": "X", **data}, "user-1")
        repo.create.assert_awaited_once()
        return
    with pytest.raises(DiscountTooLow):
        await service.create_deal({"title": "X", **data}, "user-1")
    repo.create.assert_not_awaited()
    matcher.notify_matching_alerts.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("status, price, changes, passes", [
    ("draft", 95, {"status": "active"}, False),
    ("expired", 95, {"status": "active"}, False),
    ("draft", 95, {"status": "active", "current_price": 80}, True),
    ("draft", 95, {"title": "Otro"}, True),
    ("active", 80, {"current_price": 95}, False),
    ("active", 80, {"previous_price": 85}, False),
    ("active", 80, {"current_price": 95, "status": "expired"}, True),
    # Ya estaba en la web por debajo del mínimo: se puede corregir y no se retira.
    ("active", 95, {"title": "Otro"}, True),
    ("active", 95, {"current_price": 96}, True),
])
async def test_editar_no_puede_publicar_por_debajo_del_minimo(status, price, changes, passes):
    service, repo, _ = _build_service()
    deal = _stub_deal(status, current_price=price, previous_price=100)
    repo.get_by_id = AsyncMock(return_value=deal)
    if passes:
        await service.update_deal(deal.id, dict(changes))
        repo.update.assert_awaited_once()
        return
    with pytest.raises(DiscountTooLow):
        await service.update_deal(deal.id, dict(changes))
    assert (deal.status, deal.current_price) == (status, price)
    repo.update.assert_not_awaited()
