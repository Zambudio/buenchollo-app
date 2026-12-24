"""Borradores aparcados por el sistema (programación cancelada por precio o
stock): reglas puras de `catalog.domain.parked_drafts`."""

from decimal import Decimal
from types import SimpleNamespace

from app.modules.catalog.domain.offer_rules import Observation, RulesConfig
from app.modules.catalog.domain.parked_drafts import decide_parked, is_eligible, missing_fields

CFG = RulesConfig(tolerance_percent=Decimal("10"))


def _obs(price="100", *, found=True, in_stock=True, discount=None, reference=None):
    return Observation(
        found=found, in_stock=in_stock, price=Decimal(price) if price else None,
        reference_price=Decimal(reference) if reference else None, discount_percentage=discount,
    )


def _draft(**overrides):
    base = dict(
        status="draft", parked_reason="price_increase", title="X", slug="x",
        affiliate_url="https://amazon.es/dp/B0D9WH9WLD", category_id="cat", external_id="B0D9WH9WLD",
        image_url="https://img/x.jpg", images=[],
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_solo_son_elegibles_los_borradores_aparcados_por_el_sistema_y_completos():
    assert is_eligible(_draft())
    assert is_eligible(_draft(parked_reason="out_of_stock"))
    assert not is_eligible(_draft(parked_reason=None))  # borrador manual
    assert not is_eligible(_draft(status="active"))
    assert not is_eligible(_draft(category_id=None))
    assert not is_eligible(_draft(image_url=None, images=[]))
    assert is_eligible(_draft(image_url=None, images=["https://img/1.jpg"]))
    assert missing_fields(_draft(title="  ", affiliate_url=None)) == ["title", "affiliate_url"]


def test_sigue_en_borrador_mientras_no_haya_stock_o_precio():
    for obs in (_obs(in_stock=False), _obs(found=False, in_stock=False), _obs(price=None)):
        assert decide_parked("out_of_stock", Decimal("100"), None, obs, CFG) == ("none", None)


def test_aparcado_por_precio_solo_se_activa_al_volver_a_su_precio():
    assert decide_parked("price_increase", Decimal("100"), None, _obs("100"), CFG) == ("activate", "deal_again")
    assert decide_parked("price_increase", Decimal("100"), None, _obs("105"), CFG) == ("no_offer", "price_increase")
    assert decide_parked("price_increase", Decimal("100"), None, _obs("150"), CFG) == ("no_offer", "price_increase")


def test_aparcado_por_stock_se_activa_si_vuelve_dentro_de_la_tolerancia():
    assert decide_parked("out_of_stock", Decimal("100"), None, _obs("108"), CFG) == ("activate", "deal_again")
    assert decide_parked("out_of_stock", Decimal("100"), None, _obs("120"), CFG) == ("no_offer", "price_increase")
    assert decide_parked("out_of_stock", Decimal("100"), None, _obs("100", discount=0), CFG) == (
        "no_offer", "no_longer_deal",
    )


def test_por_debajo_del_descuento_minimo_queda_sin_oferta():
    result = decide_parked("out_of_stock", Decimal("95"), Decimal("100"), _obs("95", discount=5, reference="100"), CFG)
    assert result == ("no_offer", "out_of_stock")


def test_aparcado_por_descuento_bajo_vuelve_solo_si_llega_al_minimo():
    """Nunca pasa por la web como «Sin oferta»: espera en borrador (ADR-033)."""
    assert is_eligible(_draft(parked_reason="low_discount"))
    for price, expected in (("95", ("none", None)), ("120", ("none", None)), ("90", ("activate", "deal_again"))):
        obs = _obs(price, discount=5, reference="100")
        assert decide_parked("low_discount", Decimal("92"), Decimal("100"), obs, CFG) == expected
