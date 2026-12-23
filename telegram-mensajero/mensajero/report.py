"""Informe de la prueba, sin datos personales: solo textos fijos, recuentos y
nombres de error. Nunca identificadores, nombres, teléfono ni enlaces."""

import datetime
import os
import re
from typing import Any

from mensajero.compare import NO, Report
from mensajero.gateway import CHANNEL_TITLE
from mensajero.trial import COPY, FORWARD, ICON_IDS, finished

LABELS = {FORWARD: "reenvío sin remitente", COPY: "copia"}
FIELDS = (
    ("text", "Texto idéntico"), ("custom_emoji", "Iconos animados"), ("formatting", "Formato"),
    ("links", "Enlaces"), ("sender", "Muestra remitente"),
)
CLOSING = f"""Cómo deshacerlo todo:
1. Cerrar la sesión: en Telegram, Ajustes > Dispositivos > BuenCholloTech mensajero > Cerrar sesión.
2. Borrar el canal: en Telegram, abre «{CHANNEL_TITLE}» > Información > Eliminar canal.
3. Borrar lo guardado en este PC: la carpeta .buenchollo-mensajero de tu usuario de Windows."""


def _names(methods: list[str]) -> str:
    return " y ".join(LABELS[m] for m in methods) or "ninguno"


def summary(state: dict[str, Any]) -> str:
    """Conclusión en pocas líneas, la misma en pantalla y en el informe."""
    if state.get("premium") is False:
        return (
            "La cuenta no tiene Telegram Premium. Sin él, Telegram quita los iconos animados al publicar en un canal,\n"
            "así que no se ha creado ni enviado nada. Con Premium activo, vuelve a hacer doble clic."
        )
    reports = {
        method: Report(**result["report"])
        for method in (FORWARD, COPY) if "report" in (result := state.get("results", {}).get(method, {}))
    }
    if not reports:
        return "Todavía no hay resultados."
    usable = [m for m, r in reports.items() if r.usable]
    animated = state.get("animated", 0)
    all_animated = animated == len(ICON_IDS)
    return "\n".join((
        *(() if all_animated else (
            f"Ojo: Telegram da por animados solo {animated} de los {len(ICON_IDS)} iconos de la prueba.",
        )),
        f"Conserva los iconos {'animados' if all_animated else 'personalizados'}: {_names([m for m, r in reports.items() if r.custom_emoji == 'sí'])}.",
        f"No muestra remitente: {_names([m for m, r in reports.items() if r.sender == NO])}.",
        # Si sirven los dos, el reenvío: no reconstruye nada.
        f"Método recomendado: {_names(usable[:1])}.",
    ))


def render(state: dict[str, Any], stage: str | None, problem: str | None) -> str:
    """`stage`: paso en el que se quedó, o None si ha terminado."""
    commit = os.environ.get("MENSAJERO_COMMIT", "")
    premium = {True: "sí", False: "no"}.get(state.get("premium"), "sin comprobar")
    lines = [
        "Informe del mensajero de Telegram (sin datos personales)",
        f"Fecha: {datetime.datetime.now():%Y-%m-%d %H:%M}",
        f"Versión: {commit if re.fullmatch('[0-9a-f]{40}', commit) else 'desconocida'}",
        f"Estado: {'terminado' if stage is None else 'sin terminar'}",
        *([f"Se quedó en: {stage}"] if stage else []),
        *([f"Motivo: {problem}"] if problem else []),
        f"Telegram Premium: {premium}",
    ]
    if "animated" in state:
        lines.append(f"Iconos de la prueba: {len(ICON_IDS)}, animados: {state['animated']}")
    lines.append(f"Canal de prueba: {'creado' if state.get('channel') else 'sin crear'}")
    if state.get("maybe_extra_channel"):
        lines.append("Aviso: puede haber otro canal vacío con el mismo nombre, de un intento que se cortó. Bórralo también.")
    if state.get("replaced_channel"):
        lines.append(
            "Aviso: ya no se usa el canal de prueba anterior (borrado, cambiado o con más miembros). "
            "Si sigue en Telegram, puedes borrarlo."
        )
    for method, label in LABELS.items():
        result = state.get("results", {}).get(method, {})
        lines.append(f"\n[{label}]")
        if "report" in result:
            lines += [f"{name}: {result['report'][field]}" for field, name in FIELDS]
        elif "rejected" in result:
            lines.append(f"Telegram lo ha rechazado: {result['rejected']}")
        else:
            lines.append("Sin hacer")
    lines += ["", summary(state), ""]
    if finished(state):
        lines += ["Sin comprobar: mensajes con foto y mensajes que vienen del chat de admin.", ""]
    return "\n".join([*lines, CLOSING, ""])
