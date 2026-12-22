"""Datos que escribe el dueño: nunca se muestran ni se registran."""

import getpass
import os
import sys
import warnings


class UserError(Exception):
    """Fallo con un mensaje ya listo para enseñar, sin datos personales."""


def ask_hidden(prompt: str) -> str:
    # Sin una consola real, getpass mostraría lo que se escribe.
    if not sys.stdin.isatty():
        raise UserError("Abre PowerShell o Terminal de Windows: aquí no se puede ocultar lo que escribes.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(f"{prompt} (no se verá al escribir): ").strip()
        except getpass.GetPassWarning:
            raise UserError("Esta terminal no permite ocultar lo que escribes. Usa PowerShell.") from None


def env_or_ask(name: str, prompt: str) -> str:
    value = os.environ.get(name, "").strip() or ask_hidden(prompt)
    if not value:
        raise UserError(f"Falta un dato: {prompt}.")
    return value
