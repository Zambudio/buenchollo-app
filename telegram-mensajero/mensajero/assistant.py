"""Todo el recorrido del doble clic: claves, inicio de sesión, prueba e informe.
Cada paso queda guardado; al volver a abrirlo, sigue donde se quedó."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from telethon import errors
from telethon.tl.functions import updates

from mensajero import network, report, trial
from mensajero.gateway import AccountLimited, Gateway, WaitRequired
from mensajero.keys import ask_keys
from mensajero.login import log_in
from mensajero.network import limited
from mensajero.session import (
    KEYS_FILE, REPORT_FILE, STATE_FILE, build_client, close_client, protect_folder, read_private, session_path,
    set_aside, write_private,
)
from mensajero.terminal import UserError, require_console

MAX_KEY_ATTEMPTS = 3
KEYS, LOGIN, TRIAL = "claves de aplicación", "inicio de sesión", "prueba"


class Assistant:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.stage: str | None = KEYS
        self.state = read_private(path.parent / STATE_FILE)

    def save(self) -> None:
        write_private(self.path.parent / STATE_FILE, self.state)

    def write_report(self, problem: str | None = None) -> None:
        write_private(self.path.parent / REPORT_FILE, report.render(self.state, self.stage, problem))

    def enter(self, stage: str | None) -> None:
        self.stage = stage
        # También al empezar cada paso: si se cierra la ventana, el informe dice dónde.
        self.write_report()

    async def run(self) -> None:
        # Sin sesión con la prueba hecha: se trasladó al servicio y toca autorizar otra.
        if not trial.finished(self.state) or not self.path.exists():
            keys = await self._log_in()
            self.enter(TRIAL)
            print("\nProbando los iconos en un canal privado de prueba. Tarda unos segundos...")
            async with self._client(keys, login=False) as client:
                await trial.run_trial(Gateway(client), self.state, self.save)
        self.enter(None)

    async def _log_in(self) -> tuple[int, str]:
        rejected_keys = 0
        renewed = False
        while rejected_keys < MAX_KEY_ATTEMPTS:
            self.enter(KEYS)
            keys = self._keys()
            self.enter(LOGIN)
            try:
                async with self._client(keys, login=False) as client:
                    if await _authorized(client):
                        return keys
                async with self._client(keys, login=True) as client:
                    await log_in(client)
                print("\nSesión iniciada.")
                return keys
            except (errors.ApiIdInvalidError, errors.ApiIdPublishedFloodError):
                rejected_keys += 1
                (self.path.parent / KEYS_FILE).unlink(missing_ok=True)
                print("\nTelegram no acepta esas claves. Hay que copiarlas otra vez.\n")
            except errors.AuthKeyNotFound:
                if renewed:
                    raise
                renewed = True
                set_aside(self.path)
                print("\nTelegram ya no reconoce la sesión guardada. Hay que escanear el código otra vez.\n")
        self.stage = KEYS
        raise UserError("Telegram no acepta las claves copiadas.")

    def _keys(self) -> tuple[int, str]:
        file = self.path.parent / KEYS_FILE
        saved = read_private(file)
        if "api_id" not in saved or "api_hash" not in saved:
            api_id, api_hash = ask_keys()
            saved = {"api_id": api_id, "api_hash": api_hash}
            write_private(file, saved)
        return saved["api_id"], saved["api_hash"]

    @asynccontextmanager
    async def _client(self, keys: tuple[int, str], *, login: bool) -> AsyncIterator[Any]:
        client = build_client(self.path, *keys, login=login)
        try:
            await limited(client.connect(), network.CONNECT_SECONDS)
            yield client
        finally:
            await close_client(client)


async def _authorized(client: Any) -> bool:
    try:
        await limited(client(updates.GetStateRequest()))
        return True
    except (errors.UnauthorizedError, errors.AuthKeyError):
        return False


def _explain(exc: BaseException) -> str:
    """Texto fijo o solo el tipo: el mensaje de un error podría llevar datos de la cuenta."""
    seconds = getattr(exc, "seconds", None)
    if isinstance(exc, WaitRequired) or seconds is not None:
        return f"Telegram pide esperar {seconds} segundos. No lo abras antes."
    match exc:
        case UserError():
            return str(exc)
        case AccountLimited():
            return f"Telegram ha limitado la cuenta o cerrado la sesión ({exc}). No lo repitas por ahora."
        case KeyboardInterrupt():
            return "Cancelado. Vuelve a hacer doble clic para seguir."
        case errors.RPCError():
            return f"Telegram ha rechazado la petición ({type(exc).__name__})."
        case errors.AuthKeyNotFound():
            return "Telegram no reconoce la sesión. Vuelve a hacer doble clic dentro de un rato."
        case OSError() | asyncio.CancelledError() | asyncio.IncompleteReadError():
            return "No hay conexión con Telegram. Revisa internet y vuelve a hacer doble clic."
    return f"Ha fallado algo inesperado ({type(exc).__name__}). Vuelve a hacer doble clic."


def main() -> int:
    assistant = None
    try:
        require_console()
        path = session_path()
        protect_folder(path)
        assistant = Assistant(path)
        asyncio.run(assistant.run())
        print(f"\n{report.summary(assistant.state)}\n\nYa está: no tienes que hacer nada más.")
        code = 0
    except (Exception, KeyboardInterrupt, asyncio.CancelledError) as exc:
        problem = _explain(exc)
        print(f"\n{problem}")
        if assistant:
            assistant.write_report(problem)
        code = 1
    if assistant:
        print(f"Informe: {assistant.path.parent / REPORT_FILE}")
    return code
