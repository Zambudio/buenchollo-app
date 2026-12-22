"""Inicio de sesión: lo ejecuta el dueño en su terminal, una sola vez.

    python -m mensajero.login"""

import asyncio
import sys
from collections.abc import Callable
from typing import Any

from telethon import errors

from mensajero.session import build_client, protect_folder, session_path
from mensajero.terminal import UserError, ask_hidden

MAX_ATTEMPTS = 3


async def log_in(client: Any, ask: Callable[[str], str] = ask_hidden) -> bool:
    """False si ya había una sesión iniciada."""
    if await client.is_user_authorized():
        return False
    phone = ask("Teléfono con prefijo, por ejemplo +34...")
    await request_code(client, phone)
    print("Telegram te ha enviado un código a la aplicación.")
    try:
        await _attempts(
            lambda: client.sign_in(phone=phone, code=ask("Código")), errors.PhoneCodeInvalidError, "Código incorrecto."
        )
    except errors.SessionPasswordNeededError:
        await _attempts(
            lambda: client.sign_in(password=ask("Contraseña de verificación en dos pasos")),
            errors.PasswordHashInvalidError, "Contraseña incorrecta.",
        )
    return True


async def request_code(client: Any, phone: str) -> None:
    """Si la cuenta es de otro centro de datos, Telegram rechaza la petición y
    Telethon se cambia a él, pero sin reintentos propios no la repite."""
    try:
        await client.send_code_request(phone)
    except (errors.PhoneMigrateError, errors.NetworkMigrateError):
        await client.send_code_request(phone)


async def _attempts(step: Callable[[], Any], wrong: type[Exception], message: str) -> None:
    for _ in range(MAX_ATTEMPTS):
        try:
            await step()
            return
        except wrong:
            print(message)
    raise UserError("Demasiados intentos. Vuelve a empezar dentro de un rato.")


async def run() -> None:
    path = session_path()
    protect_folder(path)
    client = build_client(path)
    try:
        await client.connect()
        created = await log_in(client)
    finally:
        await client.disconnect()
    protect_folder(path)
    print("Sesión iniciada." if created else "Ya había una sesión iniciada; no hace falta repetirlo.")
    print(f"Archivo: {path}")
    print("Ese archivo da acceso a tu cuenta: no lo copies ni lo compartas.")


def main() -> int:
    try:
        asyncio.run(run())
        return 0
    except UserError as exc:
        print(exc)
    except errors.RPCError as exc:
        seconds = getattr(exc, "seconds", None)
        if seconds is not None:
            print(f"Telegram pide esperar {seconds} segundos. No lo intentes antes.")
        else:
            print(f"Telegram ha rechazado el inicio de sesión ({type(exc).__name__}).")
    except KeyboardInterrupt:
        print("\nCancelado.")
    except Exception as exc:
        # Solo el tipo: el texto de un error podría llevar datos de la cuenta.
        print(f"No se ha podido iniciar sesión ({type(exc).__name__}).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
