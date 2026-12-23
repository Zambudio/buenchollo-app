"""Inicio de sesión con código QR: basta con escanearlo desde el móvil."""

import asyncio
import datetime
import os
from collections.abc import Callable
from typing import Any

import segno
from telethon import errors
from telethon.tl import types
from telethon.tl.functions import auth

from mensajero import network
from mensajero.network import limited
from mensajero.terminal import UserError, ask_hidden

MAX_QR_CODES = 20  # unos diez minutos
MAX_PASSWORD_ATTEMPTS = 3

_BLACK, _WHITE = "0;0;0", "255;255;255"


def qr_text(url: str) -> str:
    """Dos filas por línea y colores propios: se lee igual con la ventana clara u oscura."""
    rows = [list(row) for row in segno.make(url, error="l", micro=False).matrix_iter(border=2)]
    if len(rows) % 2:
        rows.append([0] * len(rows[0]))
    return "\n".join(
        "".join(
            f"\x1b[38;2;{_BLACK if top else _WHITE}m\x1b[48;2;{_BLACK if bottom else _WHITE}m▀"
            for top, bottom in zip(rows[i], rows[i + 1])
        ) + "\x1b[0m"
        for i in range(0, len(rows), 2)
    )


def show_qr(url: str) -> None:
    os.system("")  # activa los colores en la consola de Windows
    print(f"\x1b[2J\x1b[H{qr_text(url)}\n")
    print("En el móvil: Telegram > Ajustes > Dispositivos > Vincular dispositivo, y escanea este código.")
    print("Se renueva solo cuando caduca. Si no cabe, agranda la ventana.", flush=True)


async def log_in(client: Any, show: Callable[[str], None] = show_qr, ask: Callable[[str], str] = ask_hidden) -> None:
    try:
        await _scan(client, show)
    except errors.SessionPasswordNeededError:
        await _password(client, ask)


async def _scan(client: Any, show: Callable[[str], None]) -> None:
    qr = await limited(client.qr_login())
    for remaining in reversed(range(MAX_QR_CODES)):
        # Si se escanea justo entre dos códigos, Telegram contesta ya con el resultado.
        if not isinstance(qr._resp, types.auth.LoginToken):
            await _finish(client, qr._resp)
            return
        show(qr.url)
        try:
            # Al código le queda su tiempo; el margen es para completar el inicio de sesión.
            left = _seconds_left(qr.expires)
            await limited(qr.wait(left), left + network.CONNECT_SECONDS)
            return
        except asyncio.TimeoutError:
            if remaining:
                await limited(qr.recreate())
    raise UserError("Nadie ha escaneado el código. Vuelve a hacer doble clic cuando tengas el móvil a mano.")


async def _finish(client: Any, answer: Any) -> None:
    if isinstance(answer, types.auth.LoginTokenMigrateTo):
        await limited(client._switch_dc(answer.dc_id), network.CONNECT_SECONDS)
        answer = await limited(client(auth.ImportLoginTokenRequest(answer.token)))
    if not isinstance(answer, types.auth.LoginTokenSuccess):
        raise UserError("Telegram no ha completado el inicio de sesión. Vuelve a hacer doble clic.")


def _seconds_left(expires: datetime.datetime) -> float:
    left = (expires - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
    # Con el reloj del PC mal, lo habitual son 30 segundos.
    return left if 5 <= left <= 60 else 25


async def _password(client: Any, ask: Callable[[str], str]) -> None:
    print("\nTu cuenta tiene contraseña de verificación en dos pasos.")
    for _ in range(MAX_PASSWORD_ATTEMPTS):
        # En otro hilo: así la conexión no se cae mientras se escribe.
        password = await asyncio.to_thread(ask, "Contraseña")
        try:
            if password:
                await limited(client.sign_in(password=password))
                return
        except errors.PasswordHashInvalidError:
            pass
        print("Contraseña incorrecta.")
    raise UserError("Demasiados intentos con la contraseña. Vuelve a hacer doble clic dentro de un rato.")
