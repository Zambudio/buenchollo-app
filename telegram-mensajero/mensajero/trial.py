"""La prueba: publica un mensaje con iconos animados en el canal privado y lo pasa
de las dos formas. Guarda cada paso para poder seguir donde se quedó."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import Any

from telethon.tl import types

from mensajero.compare import YES, compare
from mensajero.gateway import AccountLimited, Gateway, Rejected, UnknownDelivery, WaitRequired
from mensajero.terminal import UserError

PAUSE_SECONDS = 3
FORWARD, COPY = "reenvio", "copia"

# Iconos de los posts reales (`ICONS` en buenchollo-api, telegram/application/post_generator.py).
_PARTS = (
    ("🍄", 5242687246162731515, " Prueba de iconos animados\n\n"),
    ("💶", 5201873447554145566, " Mensaje de prueba de BuenCholloTech\n\n"),
    ("🔗", 5282843764451195532, " Web"),
)
ICON_IDS = [icon for _, icon, _ in _PARTS]


def _length(text: str) -> int:
    """Telegram cuenta las posiciones en unidades UTF-16."""
    return len(text.encode("utf-16-le")) // 2


def sample() -> tuple[str, list[Any]]:
    text, entities = "", []
    for emoji, icon, rest in _PARTS:
        entities.append(types.MessageEntityCustomEmoji(_length(text), _length(emoji), icon))
        text += emoji + rest
    entities.append(types.MessageEntityTextUrl(_length(text) - 3, 3, "https://buenchollotech.com"))
    entities.append(types.MessageEntityBold(0, _length(text)))
    return text, entities


def finished(state: dict[str, Any]) -> bool:
    results = state.get("results", {})
    return all("report" in results.get(method, {}) for method in (FORWARD, COPY))


async def run_trial(gateway: Gateway, state: dict[str, Any], save: Callable[[], None]) -> None:
    state["premium"] = await gateway.is_premium()
    save()
    if not state["premium"]:
        return
    state["animated"] = await gateway.count_animated(ICON_IDS)
    await _open_channel(gateway, state, save)
    original = await _original(gateway, state, save)
    for method, action in ((FORWARD, lambda: gateway.forward(original.id)), (COPY, lambda: gateway.copy(original))):
        if "report" not in state["results"].get(method, {}):
            await asyncio.sleep(PAUSE_SECONDS)
            await _pass(gateway, state, save, method, action, original)
    if not any("report" in result for result in state["results"].values()):
        raise UserError("Telegram ha rechazado las dos formas de pasar el mensaje: no hay resultado.")


async def _open_channel(gateway: Gateway, state: dict[str, Any], save: Callable[[], None]) -> None:
    known = state.get("channel")
    own_ids = [i for i in (state.get("original"), *(r.get("id") for r in state.get("results", {}).values())) if i]
    if known and await gateway.reopen_channel(*known, own_ids):
        return
    if known:
        state["replaced_channel"] = True
    state.update(channel=None, original=None, results={})
    if state.get("creating"):
        # Se pidió crear y no llegó la respuesta: puede que ya exista.
        state["channel"] = await gateway.find_channel()
        if not state["channel"]:
            state["maybe_extra_channel"] = True
    if not state["channel"]:
        state["creating"] = True
        save()
        try:
            state["channel"] = await gateway.create_channel()
        except UnknownDelivery:
            raise UserError("No se sabe si Telegram ha creado el canal de prueba. Vuelve a hacer doble clic.") from None
        except (Rejected, WaitRequired, AccountLimited) as exc:
            # Dicho por Telegram: no se ha creado.
            state["creating"] = False
            save()
            if not isinstance(exc, Rejected):
                raise
            raise UserError(f"Telegram no ha dejado crear el canal de prueba ({exc}).") from None
    state["creating"] = False
    save()


async def _original(gateway: Gateway, state: dict[str, Any], save: Callable[[], None]) -> types.Message:
    text, entities = sample()
    message = await gateway.read(state["original"]) if state["original"] else None
    if message is None:
        state.update(original=None, results={})
        save()
        try:
            state["original"] = await gateway.publish(text, entities)
        except UnknownDelivery:
            raise UserError("No se sabe si ha llegado el mensaje de prueba. Vuelve a hacer doble clic.") from None
        except Rejected as exc:
            raise UserError(f"Telegram ha rechazado el mensaje de prueba ({exc}).") from None
        save()
        message = await gateway.read(state["original"])
    wanted = types.Message(id=0, peer_id=None, date=None, message=text, entities=entities)
    if message is None or compare(wanted, message).custom_emoji != YES:
        # Se publica otro la próxima vez: con este no se puede comparar nada.
        state["original"] = None
        save()
        raise UserError("El mensaje de prueba ya llegó sin los iconos animados: la prueba no demuestra nada.")
    return message


async def _pass(
    gateway: Gateway, state: dict[str, Any], save: Callable[[], None], method: str,
    action: Callable[[], Awaitable[int]], original: types.Message,
) -> None:
    results = state["results"]
    sent_id = results.get(method, {}).get("id")
    if not sent_id:
        try:
            sent_id = await action()
        except Rejected as exc:
            results[method] = {"rejected": str(exc)}
            save()
            return
        except UnknownDelivery:
            raise UserError("No se sabe si ha llegado uno de los mensajes. Vuelve a hacer doble clic.") from None
        # Enviado: si falla la lectura, la próxima vez solo se comprueba.
        results[method] = {"id": sent_id}
        save()
    result = await gateway.read(sent_id)
    if result is None:
        del results[method]
        save()
        raise UserError("Uno de los mensajes de prueba ya no está en el canal. Vuelve a hacer doble clic.")
    results[method] = {"id": sent_id, "report": asdict(compare(original, result))}
    save()
