"""Prueba: pasa un mensaje del chat de origen de dos maneras y compara.

    python -m mensajero.probe --mensaje <enlace o número>            (simulación)
    python -m mensajero.probe --mensaje <enlace o número> --enviar"""

import argparse
import asyncio
import os
import re
import sys

from mensajero.compare import UNKNOWN as NOT_SURE, Report, compare, custom_emoji
from mensajero.gateway import AccountLimited, Gateway, Rejected, UnknownDelivery, WaitRequired
from mensajero.session import build_client, protect_folder, session_path
from mensajero.terminal import UserError, env_or_ask

PAUSE_SECONDS = 3

OK, FAILED, WAIT, UNKNOWN, UNVERIFIED = 0, 1, 3, 4, 5

_LINK = re.compile(
    r"(?:https?://)?t\.me/(?:c/(?P<id>\d+)|(?P<name>[A-Za-z]\w{3,31}))/(?:\d+/)?(?P<message>\d+)"
    r"(?:\?(?:single|thread=\d+))?"
)


def message_link(value: str) -> tuple[str | None, int]:
    """Chat y número del enlace de un mensaje; chat None si solo se da el número."""
    value = value.strip()
    if value.isdecimal() and int(value):
        return None, int(value)
    match = _LINK.fullmatch(value)
    if match is None or not int(match["message"]):
        raise argparse.ArgumentTypeError("usa el enlace del mensaje («Copiar enlace del mensaje»)")
    return match["id"] or match["name"], int(match["message"])


def _reason(exc: Exception) -> str:
    if isinstance(exc, WaitRequired):
        return f"Telegram pide esperar {exc.seconds} segundos."
    # De un error inesperado, solo el tipo: su texto podría llevar datos de la cuenta.
    return str(exc) if isinstance(exc, UserError) else f"{type(exc).__name__}."


def _print_report(report: Report) -> None:
    for label, value in (
        ("Texto idéntico", report.text),
        ("Iconos animados", report.custom_emoji),
        ("Formato", report.formatting),
        ("Enlaces", report.links),
        ("Foto", report.photo),
        ("Botones", report.buttons),
        ("Muestra remitente", report.sender),
    ):
        print(f"  {label + ':':<19}{value}")


async def probe(gateway: Gateway, source_id: int, *, send: bool, saved_messages: bool,
                pause: float = PAUSE_SECONDS) -> int:
    original = await gateway.read_source(source_id)
    icons = len(custom_emoji(original))
    premium = await gateway.is_premium()
    print(f"Mensaje de origen: {icons} iconos animados.")
    print(f"Destino: {'Mensajes guardados' if saved_messages else 'canal privado de prueba'}.")
    print(f"Cuenta con Telegram Premium: {'sí' if premium else 'no'}.")
    if not icons:
        raise UserError("Ese mensaje no tiene iconos animados: elige otro que sí los tenga.")
    if saved_messages:
        print("Aviso: en Mensajes guardados cualquiera puede usar iconos animados. "
              "Para decidir, repite la prueba en un canal privado.")
    if not send:
        print("Simulación: no se ha enviado nada. Añade --enviar para hacer la prueba.")
        return OK

    usable, doubtful = [], []
    for number, (label, action) in enumerate((
        ("(a) Reenvío sin autor", gateway.forward), ("(b) Copia", gateway.copy),
    )):
        if number:
            await asyncio.sleep(pause)
        print(f"\n{label}")
        try:
            sent_id = await action(original)
        except Rejected as exc:
            print(f"  No enviado: {exc}.")
            continue
        except UnknownDelivery as exc:
            print(f"  No se sabe si ha llegado ({exc}). Mira el destino; la prueba se detiene y no lo repite.")
            return UNKNOWN
        try:
            result = await gateway.read_result(sent_id)
        except Exception as exc:
            print(f"  Enviado, pero no se ha podido comprobar: {_reason(exc)}")
            print("  La prueba se detiene. Mira el destino: si la repites, se enviará otra vez.")
            return UNVERIFIED
        report = compare(original, result)
        _print_report(report)
        if report.usable:
            usable.append(label)
        elif report.content_kept and report.sender == NOT_SURE:
            doubtful.append(label)
    if usable or not doubtful:
        print(f"\nSirve para publicar: {' y '.join(usable) or 'ninguna de las dos'}.")
    if doubtful:
        print(f"\nSirve para publicar: sin decidir {' y '.join(doubtful)}. Conserva el contenido, "
              "pero no se puede asegurar que no se vea el remitente.")
    return OK


async def run(args: argparse.Namespace) -> int:
    path = session_path()
    if not path.exists():
        raise UserError("No hay sesión. Ejecuta antes: python -m mensajero.login")
    protect_folder(path)
    source = env_or_ask("MENSAJERO_ORIGEN", "Enlace de invitación del chat de admin")
    target = os.environ.get("MENSAJERO_DESTINO_PRUEBA", "").strip() or None
    client = build_client(path)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise UserError("La sesión ya no vale. Ejecuta: python -m mensajero.login")
        gateway = Gateway(client)
        await gateway.open_source(source)
        await gateway.open_target(target)
        chat, number = args.mensaje
        gateway.require_source(chat)
        return await probe(gateway, number, send=args.enviar, saved_messages=target is None)
    finally:
        await client.disconnect()


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m mensajero.probe", description="Prueba del mensajero de Telegram")
    parser.add_argument("--mensaje", type=message_link, required=True, help="enlace o número del mensaje de origen")
    parser.add_argument("--enviar", action="store_true", help="envía de verdad; sin esto solo simula")
    args = parser.parse_args()
    try:
        return asyncio.run(run(args))
    except UserError as exc:
        print(exc)
    except WaitRequired as exc:
        print(f"Telegram pide esperar {exc.seconds} segundos. La prueba se detiene: no la repitas antes.")
        return WAIT
    except AccountLimited as exc:
        print(f"Telegram ha limitado la cuenta o cerrado la sesión ({exc}). La prueba se detiene: no la repitas.")
        return WAIT
    except KeyboardInterrupt:
        print("\nCancelado. Si se estaba enviando, mira el destino antes de repetir.")
    except Exception as exc:
        # Solo el tipo: el texto de un error podría llevar datos de la cuenta.
        print(f"La prueba ha fallado ({type(exc).__name__}). Si se estaba enviando, mira el destino antes de repetir.")
    return FAILED


if __name__ == "__main__":
    sys.exit(main())
