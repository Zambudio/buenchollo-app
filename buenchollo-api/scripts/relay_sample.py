"""La petición que la API mandaría al mensajero para un chollo real, sin mandarla.

Toma de la web pública el último chollo de Amazon con rebaja, monta la tarjeta y el
texto con el código de la aplicación y escribe el JSON por la salida estándar, para la
comprobación previa del mensajero (docs/guides/MENSAJERO-SERVICIO.md). No usa la base de
datos, ni el `.env` del NAS, ni Telegram.

Desde buenchollo-api/: python scripts/relay_sample.py > peticion.json
"""

import asyncio
import json
import sys
from functools import partial
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.modules.telegram.application.main_channel import MainChannelPublisher  # noqa: E402
from app.modules.telegram.application.post_generator import TelegramPostGenerator  # noqa: E402
from app.modules.telegram.application.post_sender import deliver_post, prepare_post  # noqa: E402
from app.modules.telegram.infrastructure.relay_client import RelayClient  # noqa: E402
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot  # noqa: E402

DEALS = "https://api.buenchollotech.com/v1/deals"
CHANNEL = "@buenchollotech"


class Recorder:
    """Hace de red para `RelayClient`: contesta como el servicio y guarda lo que recibiría."""

    def __init__(self) -> None:
        self.body: dict | None = None

    def request(self, method, url, *, json, **_):
        if url.endswith("/relays"):
            self.body = json
            answer = {"estado": "enviado", "base": "prueba", "message_id": 1}
        else:
            answer = {"lista": True, "base": "prueba"}
        return SimpleNamespace(status_code=200, json=lambda: answer)


class NoRelays:
    """Sin base de datos: no hay encargo que apuntar."""

    async def open(self, key, **_):
        return key

    async def move(self, *_, **__):
        return True


async def relay_body(deal: dict, download) -> dict:
    # Sin nada que pueda enviar: si el camino no fuera el del mensajero, falla aquí.
    bot = SimpleNamespace(download_image=download, record_delivery=lambda *_, **__: None)
    generator = TelegramPostGenerator(ai_service=SimpleNamespace())
    text = generator.generate_text(
        title=deal["title"], current_price=deal["current_price"], previous_price=deal["previous_price"],
        discount_pct=deal["discount_percentage"], description=deal["short_description"],
        affiliate_url=deal["affiliate_url"],
    )
    post = await prepare_post(
        bot, generator, text=text, image_url=deal["image_url"], current_price=deal["current_price"],
        previous_price=deal["previous_price"], discount=deal["discount_percentage"], store=deal["store"]["name"],
    )
    if post.card is None:
        raise RuntimeError("No se ha podido montar la tarjeta")
    network = Recorder()
    publisher = MainChannelPublisher(
        Settings(telegram_relay_enabled=True, telegram_main_channel_id=CHANNEL), NoRelays(),
        RelayClient("http://prueba", "", http=network),
    )
    await deliver_post(bot, post, CHANNEL, partial(
        publisher.publish, key="comprobacion-previa", content=str(deal["id"]), title=deal["title"], source="prueba",
    ))
    return network.body


def main() -> None:
    deals = requests.get(DEALS, params={"limit": 50}, timeout=20).json()
    deal = next(
        d for d in deals
        if d["store"]["name"] == "Amazon" and d["short_description"] and (d["previous_price"] or 0) > d["current_price"]
    )
    print(json.dumps(asyncio.run(relay_body(deal, TelegramBot("").download_image))))


if __name__ == "__main__":
    main()
