"""Lo que escribe el dueño: nunca se muestra ni se registra."""

import getpass
import sys
import warnings


class UserError(Exception):
    """Fallo con un mensaje ya listo para enseñar, sin datos personales."""


def require_console() -> None:
    # Sin una consola real, getpass mostraría lo que se escribe.
    if not sys.stdin.isatty():
        raise UserError("Ábrelo con doble clic en el acceso directo: aquí no se puede ocultar lo que escribes.")


def ask_hidden(prompt: str) -> str:
    require_console()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(f"{prompt} (no se verá al escribir): ").strip()
        except getpass.GetPassWarning:
            raise UserError("Esta ventana no permite ocultar lo que escribes.") from None
