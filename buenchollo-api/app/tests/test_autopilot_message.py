"""El mensaje final de un chollo automático: enlace escondido tras «Ver en
Amazon» (como en Chollorreria), siempre con nuestro tag."""

import io
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image

from app.core.config import Settings
from app.modules.deal_autopilot.application.prepare import telegram_text
from app.modules.deal_autopilot.domain.links import affiliate_link
from app.modules.deal_autopilot.domain.rules import Offer
from app.modules.facebook.domain.text import to_facebook_text
from app.modules.instagram.domain.caption import to_instagram_caption
from app.modules.telegram.application import deal_photo
from app.modules.telegram.application.photo_trim import trim_white_margin
from app.modules.telegram.application.post_generator import TelegramPostGenerator
from app.modules.telegram.application.post_sender import send_post
from app.modules.telegram.application.whatsapp_formatter import to_whatsapp_text

TAG = Settings.model_fields["amazon_affiliate_tag"].default or "nuestro-21"
ASIN = "B0ABCDE123"
URL = affiliate_link(ASIN, TAG, f"https://www.amazon.es/dp/{ASIN}?tag=otro-21&linkCode=osi&th=1&psc=1")


class Bot:
    last_error = None
    last_delivery_unknown = False
    last_message_id = 77

    def __init__(self, photo_ok=True, image=b"foto"):
        self.sent, self.photo_ok, self.image = [], photo_ok, image

    def download_image(self, url, deadline=None):
        return self.image

    def send_photo_bytes(self, content, chat_id=None, caption="", entities=None, deadline=None):
        self.sent.append(("tarjeta", chat_id, caption, entities))
        return self.photo_ok

    def send_preformatted(self, text, entities, image_url=None, chat_id=None):
        self.sent.append(("foto", chat_id, text, entities))
        return True


@pytest.fixture(autouse=True)
def _card(monkeypatch):
    monkeypatch.setattr(deal_photo, "build_deal_card", lambda data, image: b"TARJETA")


def offer(title='LG <27"> & "Ultra" *Gear*_x_ 🎮'):
    return Offer(asin=ASIN, raw_title=title, brand="LG", price=99.0, previous_price=149.0, affiliate_url=URL)


def copy(title='LG <27"> & "Ultra" *Gear*_x_ 🎮'):
    return {"title": title, "telegram": "Panel rápido & nítido <para jugar>.", "tags": ["#Monitores", "#Gaming"]}


async def _send(bot, automatic=True):
    generator = TelegramPostGenerator(ai_service=object())
    return await send_post(
        bot, generator, text=telegram_text(offer(), copy(), generator), image_url="https://m.media-amazon.com/x.jpg",
        current_price=99.0, previous_price=149.0, discount=34, store="Amazon", chat_id="-100", automatic=automatic,
    )


def _visible(caption, entity):
    raw = caption.encode("utf-16-le")
    return raw[entity["offset"] * 2:(entity["offset"] + entity["length"]) * 2].decode("utf-16-le")


@pytest.mark.asyncio
async def test_mensaje_final_texto_enlace_asin_y_tag():
    bot = Bot()
    sent = await _send(bot)
    [(kind, chat, caption, entities)] = bot.sent
    assert (kind, chat) == ("tarjeta", "-100")
    # A la vista: el texto del enlace, nunca la URL larga.
    assert "🛒 Ver en Amazon" in caption and "amazon.es" not in caption and "👉" not in caption
    link = next(e for e in entities if e["type"] == "text_link" and "amazon" in e["url"])
    assert _visible(caption, link) == "Ver en Amazon"
    parts = urlsplit(link["url"])
    assert (parts.scheme, parts.hostname, parts.path) == ("https", "www.amazon.es", f"/dp/{ASIN}")
    assert parse_qs(parts.query)["tag"] == [TAG]
    assert "otro-21" not in link["url"]
    # Los caracteres especiales salen tal cual: el mensaje va con entidades, no con HTML ni Markdown.
    assert '🍄 LG <27"> & "Ultra" *Gear*_x_ 🎮' in caption
    assert "Panel rápido & nítido <para jugar>." in caption
    assert caption.rstrip().endswith("#Monitores\n#Gaming")
    # El otro enlace del post (nuestra web) sigue bien colocado.
    web = next(e for e in entities if e["type"] == "text_link" and "buenchollotech" in e["url"])
    assert _visible(caption, web) == "Todos los chollos en nuestra web"
    assert sent.card == b"TARJETA"


@pytest.mark.asyncio
async def test_lo_registrado_y_las_redes_llevan_la_url_con_nuestro_tag():
    sent = await _send(Bot())
    assert f"🛒 {URL}" in sent.text and "Ver en Amazon" not in sent.text
    assert URL in to_whatsapp_text(sent.text)
    assert URL in to_facebook_text(sent.text)
    assert "http" not in to_instagram_caption(sent.text)  # Instagram no admite enlaces: remite a la bio


@pytest.mark.asyncio
async def test_lo_manual_sale_como_siempre():
    bot = Bot()
    await _send(bot, automatic=False)
    [(_, _, caption, entities)] = bot.sent
    assert f"🛒 {URL}" in caption and "Ver en Amazon" not in caption
    assert not [e for e in entities if e["type"] == "text_link" and "amazon" in e["url"]]


@pytest.mark.asyncio
async def test_lo_automatico_no_recurre_a_la_foto_original():
    bot = Bot(photo_ok=False)
    assert await _send(bot) is None
    assert [kind for kind, *_ in bot.sent] == ["tarjeta"]
    bot = Bot(image=None)
    assert await _send(bot) is None
    assert bot.sent == []


@pytest.mark.asyncio
async def test_entrega_dudosa_se_da_por_enviada():
    bot = Bot(photo_ok=False)
    bot.last_delivery_unknown = True
    assert await _send(bot) is not None
    assert len(bot.sent) == 1


@pytest.mark.parametrize("detail", [
    "", "http://www.amazon.es/dp/B0ABCDE123?tag=otro-21", "https://amazon.evil.com/dp/B0ABCDE123",
    "https://www.amazon.es/dp/B0OTRO0000?tag=x", "https://www.amazon.es/dp/B0ABCDE123?TAG=otro-21&ascsubtag=x",
])
def test_el_enlace_se_construye_siempre_con_nuestro_tag(detail):
    url = affiliate_link(ASIN, TAG, detail)
    assert urlsplit(url).path == f"/dp/{ASIN}"
    assert parse_qs(urlsplit(url).query) == {"tag": [TAG]}


def test_sin_tag_no_hay_enlace():
    with pytest.raises(ValueError):
        affiliate_link(ASIN, "")


def _photo(box=None, size=(1000, 1000), color=(20, 20, 20)):
    img = Image.new("RGB", size, (255, 255, 255))
    if box:
        img.paste(color, box)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def test_recorta_solo_el_borde_blanco():
    trimmed = Image.open(io.BytesIO(trim_white_margin(_photo((400, 300, 600, 700)))))
    assert (trimmed.width, trimmed.height) == (200 + 24, 400 + 24)
    pale = Image.open(io.BytesIO(trim_white_margin(_photo((400, 300, 600, 700), color=(238, 238, 238)))))
    assert pale.width < 300  # un producto casi blanco también se detecta


@pytest.mark.parametrize("raw", [_photo(), _photo((0, 0, 1000, 1000)), _photo((500, 500, 503, 503)), b"no es una imagen"])
def test_si_no_hay_nada_que_recortar_queda_igual(raw):
    assert trim_white_margin(raw) == raw
