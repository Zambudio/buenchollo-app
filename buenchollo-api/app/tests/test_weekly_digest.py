"""«Los chollos de la semana»: selección, textos, enlaces ocultos y collage. El envío, en `test_weekly_publication`."""

import io
import re
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from PIL import Image

from app.modules.products.application.preview_product_from_url import (
    ProductDataMissingError, ProductProviderBusyError, ProductProviderUnavailableError,
)
from app.modules.telegram.application import weekly_digest as wd
from app.modules.telegram.application.post_generator import (
    AMAZON_LINK_ICON, GENERIC_LINK_ICON, LINK_TEXT, LINK_URL, STORE_LINK_ICONS, TelegramPostGenerator,
)

# Domingo 22 de noviembre de 2026, 22:30 en Madrid.
NOW = datetime(2026, 11, 22, 21, 30, tzinfo=timezone.utc)


def _deal(i: int, **overrides):
    base = dict(
        external_id=f"B00000000{i}" if i < 10 else f"B0000000{i}",
        title=f"Producto {i}",
        slug=f"producto-{i}",
        current_price=Decimal("99.99"),
        previous_price=Decimal("149.99"),
        discount_percentage=33,
        affiliate_url=f"https://www.amazon.es/dp/B00000000{i}?tag=x",
        image_url=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


WINDOW = wd.week_window(NOW)


def test_semana_de_siete_dias_naturales_en_hora_de_madrid():
    assert wd.week_label(WINDOW) == "16–22 de noviembre"
    assert WINDOW.since.isoformat() == "2026-11-16T00:00:00+01:00"
    other = wd.week_window(datetime(2026, 12, 2, 12, tzinfo=timezone.utc))
    assert wd.week_label(other) == "26 de noviembre – 2 de diciembre"


def test_texto_con_cabecera_chollos_numerados_y_enlace_a_la_web():
    text = wd.build_weekly_digest(
        [_deal(1), _deal(2, previous_price=None, discount_percentage=None)], WINDOW, "https://bct.test"
    )
    assert text.startswith("📅 Los chollos de la semana · 16–22 de noviembre\n\n")
    assert "1️⃣ Producto 1\n💶 99,99 € | -33 % | antes: 149,99 €\n🛒 https://www.amazon.es/dp/B000000001?tag=x\n" in text
    assert "2️⃣ Producto 2\n💶 99,99 €\n" in text
    assert "🍄" not in text
    assert text.rstrip().endswith(f"🔗 {LINK_TEXT}")


def test_sin_enlace_de_afiliado_usa_la_ficha_de_la_web():
    text = wd.build_weekly_digest([_deal(1, affiliate_url=None)], WINDOW, "https://bct.test/")
    assert "🛒 https://bct.test/chollo/producto-1" in text


def test_calcula_el_descuento_si_falta():
    text = wd.build_weekly_digest(
        [_deal(1, discount_percentage=None, current_price=75, previous_price=100)], WINDOW, "x"
    )
    assert "💶 75,00 € | -25 % | antes: 100,00 €" in text


def test_sin_chollos_no_hay_resumen():
    assert wd.build_weekly_digest([], WINDOW, "x") is None and wd.build_caption([], WINDOW, "x") is None


def test_version_whatsapp_con_cabecera_en_negrita():
    text = wd.build_weekly_digest([_deal(1)], WINDOW, "x")
    wa = wd.whatsapp_version(text)
    assert wa.startswith("*📅 Los chollos de la semana · 16–22 de noviembre*\n")
    assert "1️⃣ *Producto 1*" in wa
    assert "👉 https://www.amazon.es/dp/B000000001?tag=x" in wa
    assert "🌐 Todos los chollos en nuestra web: https://buenchollotech.com/whatsapp" in wa


class FakeRepo:
    def __init__(self, deals):
        self.deals = deals

    async def get_top_discount_active_since(self, since, limit, offset=0):
        assert since == WINDOW.since
        return self.deals[offset : offset + limit]


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 30, 30)).save(buf, format="PNG")
    return buf.getvalue()


class FakeGuard:
    """Bloquea los chollos cuyo enlace de afiliado esté en `blocked`."""

    def __init__(self, blocked=()):
        self.blocked = set(blocked)

    async def blockers_for(self, data):
        return ["affiliate_program"] if data["affiliate_url"] in self.blocked else []


class FakeAmazon:
    """Amazon con el precio de la ficha, salvo lo que se cambie en `changes`."""

    def __init__(self, changes=None):
        self.changes, self.asked = changes or {}, []

    def get_product_previews(self, asins):
        assert len(asins) <= 10
        self.asked += asins
        same = SimpleNamespace(in_stock=True, current_price=99.99)
        found = {a: self.changes.get(a, same) for a in asins if self.changes.get(a, same) != "sin dato"}
        if not found:  # como el cliente real
            raise ProductDataMissingError("sin datos")
        return found


def _service(deals, amazon=None, guard=None):
    generator = TelegramPostGenerator(ai_service=object())
    return wd.WeeklyDigestService(
        FakeRepo(deals), amazon or FakeAmazon(), generator.build_entities, lambda url: _png(), "https://bct.test", guard,
    )


def _links(text, entities):
    """Texto → URL de cada enlace oculto, leído como lo hace Telegram (UTF-16)."""
    raw = text.encode("utf-16-le")
    return [
        (raw[e["offset"] * 2 : (e["offset"] + e["length"]) * 2].decode("utf-16-le"), e["url"])
        for e in sorted(entities, key=lambda e: e["offset"]) if e["type"] == "text_link"
    ]


# ── Pie de foto con los enlaces ocultos ──────────────────────────────────────

def test_pie_completo_con_el_enlace_detras_del_texto():
    caption = wd.build_caption([_deal(1), _deal(2)], WINDOW, "x")
    assert "1️⃣ Producto 1\n💶 99,99 € | -33 % | antes: 149,99 €\n🛒 Ver en Amazon\n\n2️⃣" in caption
    assert "http" not in caption and caption.endswith(f"🔗 {LINK_TEXT}")


@pytest.mark.parametrize("price, previous", [("99.99", "149.99"), ("12999.00", "22999.95")])
def test_diez_titulos_y_url_larguisimos_caben_sin_quitar_ninguno(price, previous):
    url = "https://www.amazon.es/dp/B00000000{}?tag=x&" + "p=x&" * 480
    deals = [
        _deal(i, title=f"Nº{i} 😀 auriculares inalámbricos con cancelación de ruido " * 8, affiliate_url=url.format(i),
              current_price=Decimal(price), previous_price=Decimal(previous))
        for i in range(10)
    ]
    caption = wd.build_caption(deals, WINDOW, "x")
    assert len(caption.encode("utf-16-le")) // 2 <= wd.CAPTION_LIMIT
    for i, deal in enumerate(deals, 1):
        assert f"{wd.number_emoji(i)} Nº{i - 1}" in caption
    assert caption.count("💶") == 10 and caption.count("-33 %") == 10
    entities = wd.digest_entities(TelegramPostGenerator(ai_service=object()).build_entities, deals, "x")(caption)
    assert _links(caption, entities)[:10] == [("Ver en Amazon", d.affiliate_url) for d in deals]


def test_los_titulos_solo_se_acortan_lo_necesario():
    titles = ["Corto"] * 5 + ["Auriculares inalámbricos con cancelación de ruido y estuche de carga rápida"] * 5
    caption = wd.build_caption([_deal(i, title=t) for i, t in enumerate(titles)], WINDOW, "x")
    used = len(caption.encode("utf-16-le")) // 2
    assert wd.CAPTION_LIMIT - 60 <= used <= wd.CAPTION_LIMIT
    assert caption.count("antes: 149,99 €") == 10 and caption.count("Corto\n") == 5


def test_el_titulo_se_corta_por_una_palabra_entera():
    assert wd._shorten("Amazon Echo Dot Max (última generación)", 36) == "Amazon Echo Dot Max (última…"
    assert wd._shorten("Auriculares-inalámbricos-sin-espacios", 20) == "Auriculares-inalámb…"


def test_enlaces_e_iconos_de_cada_tienda():
    deals = [
        _deal(1), _deal(2, affiliate_url="https://tidd.ly/abc", store=SimpleNamespace(name="Coolmod")),
        _deal(3, affiliate_url="https://s.click.aliexpress.com/e/_x", store=SimpleNamespace(name="AliExpress")),
        _deal(4, affiliate_url=None, title="Un 🛒 en\nel título"), _deal(5, affiliate_url="https://link.amazon/B0x"),
    ]
    caption = wd.build_caption(deals, WINDOW, "https://bct.test")
    entities = wd.digest_entities(TelegramPostGenerator(ai_service=object()).build_entities, deals, "https://bct.test")(caption)
    assert _links(caption, entities) == [
        ("Ver en Amazon", deals[0].affiliate_url), ("Ver en Coolmod", "https://tidd.ly/abc"),
        ("Ver en AliExpress", deals[2].affiliate_url), ("Ver en la web", "https://bct.test/chollo/producto-4"),
        ("Ver en Amazon", "https://link.amazon/B0x"), (LINK_TEXT, LINK_URL),
    ]
    icons = {e["offset"]: e["custom_emoji_id"] for e in entities if e["type"] == "custom_emoji"}
    raw = caption.encode("utf-16-le")
    lines = [len(caption[: m.start()].encode("utf-16-le")) // 2 for m in re.finditer("^🛒 ", caption, re.M)]
    assert [icons[at] for at in lines] == [
        AMAZON_LINK_ICON, GENERIC_LINK_ICON, STORE_LINK_ICONS["aliexpress"], GENERIC_LINK_ICON, AMAZON_LINK_ICON,
    ]
    assert {"type": "bold", "offset": 0, "length": len(raw) // 2} in entities


def test_whatsapp_lleva_los_10_aunque_las_url_sean_larguisimas():
    url = "https://www.awin1.com/cread.php?" + "p=x&" * 400
    deals = [_deal(i, title="Título muy largo " * 20, affiliate_url=url + str(i)) for i in range(10)]
    full = wd.build_weekly_digest(deals, WINDOW, "https://bct.test")
    whatsapp = wd.whatsapp_version(full)
    assert len(whatsapp) <= 4000  # el tope de la cola de WhatsApp
    assert all(f"https://bct.test/chollo/producto-{i}\n" in whatsapp for i in range(10))
    assert whatsapp.count("🏷️") == 10 and "🌐" in whatsapp


# ── Selección ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_siempre_10_aunque_haya_mas_de_25_que_no_cumplen():
    awin = "https://www.awin1.com/cread.php?awinmid=1"
    blocked = [_deal(i, affiliate_url=awin, data_source="awin") for i in range(30)]
    digest = await _service([*blocked, *(_deal(i) for i in range(12))], guard=FakeGuard({awin})).preview(NOW)
    assert digest.count == 10
    assert digest.telegram_text.count("💶") == digest.whatsapp_text.count("🏷️") == len(digest.deals) == 10


@pytest.mark.asyncio
async def test_agotado_o_sin_rebaja_deja_su_sitio_al_siguiente():
    deals = [_deal(i, external_id=f"B0000000{i:02d}") for i in range(20)]
    amazon = FakeAmazon({
        "B000000000": None, "B000000001": "sin dato", "B000000002": SimpleNamespace(in_stock=False, current_price=99.99),
        "B000000003": SimpleNamespace(in_stock=True, current_price=None),
        "B000000004": SimpleNamespace(in_stock=True, current_price=149.0),  # ya no llega al descuento mínimo
    })
    digest = await _service(deals, amazon).preview(NOW)
    assert [d.title for d in digest.deals] == [f"Producto {i}" for i in range(5, 15)]


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", [["B000000010"], ["B000000010", "B000000011"]])
async def test_un_lote_sin_datos_solo_pierde_esos_productos(missing):
    """El último lote puede traer un solo producto: que falte no para el resumen."""
    deals = [_deal(i, external_id=f"B0000000{i:02d}") for i in range(10 + len(missing))]
    amazon = FakeAmazon({"B000000000": None} | dict.fromkeys(missing, "sin dato"))
    digest = await _service(deals, amazon).preview(NOW)
    assert [d.title for d in digest.deals] == [f"Producto {i}" for i in range(1, 10)]


@pytest.mark.asyncio
async def test_un_lote_vacio_se_pregunta_uno_a_uno():
    """Un lote entero vacío puede ser un tropiezo de Amazon: no se tiran 10 chollos por eso."""
    class Clumsy(FakeAmazon):
        def get_product_previews(self, asins):
            if len(asins) > 1:
                raise ProductDataMissingError("sin datos")
            return super().get_product_previews(asins)

    digest = await _service([_deal(i, external_id=f"B0000000{i:02d}") for i in range(10)], Clumsy()).preview(NOW)
    assert digest.count == 10


@pytest.mark.asyncio
async def test_amazon_sin_datos_de_nada_es_un_fallo_de_amazon():
    deals = [_deal(i, external_id=f"B0000000{i:02d}") for i in range(40)]
    amazon = FakeAmazon({d.external_id: "sin dato" for d in deals})
    with pytest.raises(ProductProviderUnavailableError):
        await _service(deals, amazon).preview(NOW)
    assert len(amazon.asked) == 20  # el primer lote y uno a uno; no insiste con los demás


@pytest.mark.asyncio
async def test_sale_con_el_precio_de_ahora_sin_tocar_la_ficha():
    deals = [_deal(i, external_id=f"B0000000{i:02d}") for i in range(10)]
    amazon = FakeAmazon({"B000000009": SimpleNamespace(in_stock=True, current_price=75.0)})
    digest = await _service(deals, amazon).preview(NOW)
    assert digest.deals[0].title == "Producto 9"
    assert "1️⃣ Producto 9\n💶 75,00 € | -50 % | antes: 149,99 €" in digest.telegram_text
    assert (deals[9].current_price, deals[9].discount_percentage) == (Decimal("99.99"), 33)


@pytest.mark.asyncio
async def test_el_que_ha_subido_de_precio_no_quita_el_sitio_a_uno_mejor():
    deals = [_deal(i, external_id=f"B0000000{i:02d}") for i in range(12)]
    amazon = FakeAmazon({"B000000000": SimpleNamespace(in_stock=True, current_price=130.0)})  # -13 %
    digest = await _service(deals, amazon).preview(NOW)
    assert [d.title for d in digest.deals] == [f"Producto {i}" for i in range(1, 11)]


@pytest.mark.asyncio
async def test_si_amazon_no_responde_no_se_inventa_el_precio():
    class Down:
        def get_product_previews(self, asins):
            raise ProductProviderBusyError("429")

    with pytest.raises(ProductProviderBusyError):
        await _service([_deal(1, external_id="B000000001")], Down()).preview(NOW)


@pytest.mark.asyncio
async def test_un_enlace_de_amazon_sin_producto_conocido_no_entra():
    digest = await _service([_deal(1, external_id=None), _deal(2)]).preview(NOW)
    assert [d.title for d in digest.deals] == ["Producto 2"]


@pytest.mark.asyncio
async def test_con_menos_de_10_salen_los_que_hay_y_queda_en_el_registro(caplog):
    digest = await _service([_deal(i) for i in range(4)]).preview(NOW)
    assert digest.count == 4
    assert "solo hay 4 chollos" in caplog.text


@pytest.mark.asyncio
async def test_sin_chollos_la_vista_previa_va_vacia():
    digest = await _service([]).preview(NOW)
    assert (digest.count, digest.telegram_text, digest.whatsapp_text) == (0, None, None)


def test_palabras_mas_anchas_que_la_tarjeta_se_cortan():
    from PIL import ImageDraw

    from app.modules.telegram.application.weekly_collage import _font, _wrap

    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    lines = _wrap(draw, "Xiaomi-Redmi-Note-13-Pro+-5G-256GB-Negro-Medianoche", _font(21, "Medium"), 200, 3)
    assert all(draw.textlength(line, font=_font(21, "Medium")) <= 200 for line in lines)
    assert lines[0].endswith("…")


def test_numero_del_top_en_emoji():
    assert [wd.number_emoji(i) for i in (1, 9, 10, 11)] == ["1️⃣", "9️⃣", "🔟", "11."]


def test_las_fotos_lentas_dejan_hueco_sin_retrasar_el_resumen(monkeypatch):
    import time

    monkeypatch.setattr(wd, "COLLAGE_DOWNLOAD_SECONDS", 0.3)

    def download(url):
        if "lenta" in url:
            time.sleep(2)
        return url.encode()

    start = time.monotonic()
    images = wd._download_all(["https://a/1.jpg", "https://lenta/2.jpg", None], download)
    assert time.monotonic() - start < 1.5
    assert images == [b"https://a/1.jpg", None, None]


def test_precios_largos_caben_en_la_tarjeta():
    from app.modules.telegram.application.weekly_collage import CollageItem, build_collage

    items = [CollageItem(i, None, "12.999,00 €", 42, "Televisor OLED de 77 pulgadas " * 3) for i in range(1, 11)]
    with Image.open(io.BytesIO(build_collage(items, "T", "S"))) as img:
        assert img.size == (1200, 800)


def test_imagenes_gigantes_se_omiten():
    from app.modules.telegram.application import weekly_collage as wc

    buf = io.BytesIO()
    Image.new("RGB", (6000, 5000), (255, 255, 255)).save(buf, format="PNG")
    assert wc._product_image(buf.getvalue(), (200, 200)) is None


def test_collage_con_fuente_de_la_web_y_huecos_sin_imagen():
    from app.modules.telegram.application.weekly_collage import CollageItem, _font, build_collage

    assert "Space Grotesk" in " ".join(_font(30).getname())
    items = [CollageItem(i, _png() if i % 2 else None, "1.299,00 €", 42 if i % 3 else None) for i in range(1, 8)]
    with Image.open(io.BytesIO(build_collage(items, "LOS CHOLLOS DE LA SEMANA", "16–22 de noviembre"))) as img:
        assert img.size == (1200, 800)
