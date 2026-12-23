"""Pasa al canal principal las programaciones manuales que aún van a Admin.

Solo cambia `telegram_channel_id`, y solo en las manuales todavía programadas, sin
reservar para enviar y a más de 15 minutos de su hora. Sin `--apply` es una simulación:
enseña cuáles serían y no guarda nada.

La copia con el canal anterior se escribe antes de confirmar el cambio, y `--undo` la usa
para dejar cada una como estaba, con las mismas condiciones. Lo que ya ha salido no se toca
nunca: saldría dos veces.

Dentro del contenedor de la API (la copia queda en `/tmp`: sácala con `docker cp`):

    python scripts/manuals_to_main.py
    python scripts/manuals_to_main.py --apply --backup /tmp/manuales.json
    python scripts/manuals_to_main.py --undo /tmp/manuales.json [--apply]
"""

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent) if "__file__" in globals() else "/app")

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository  # noqa: E402

MARGIN = timedelta(minutes=15)
MADRID = ZoneInfo("Europe/Madrid")

# `rest`: todo lo demás de la fila, para comprobar que no cambia.
_SELECT = text("""
    SELECT id::text AS id, title, scheduled_at, md5((to_jsonb(s) - 'telegram_channel_id')::text) AS rest
    FROM scheduled_deals s
    WHERE status = 'programado' AND origin = 'manual' AND claimed_at IS NULL
      AND telegram_channel_id = :before AND scheduled_at > clock_timestamp() + :margin
      AND (CAST(:ids AS text[]) IS NULL OR id::text = ANY(CAST(:ids AS text[])))
    ORDER BY scheduled_at FOR UPDATE
""")
_UPDATE = text("UPDATE scheduled_deals SET telegram_channel_id = :after WHERE id::text = ANY(:ids)")
_CHECK = text("""
    SELECT id::text AS id, telegram_channel_id AS channel, md5((to_jsonb(s) - 'telegram_channel_id')::text) AS rest
    FROM scheduled_deals s WHERE id::text = ANY(:ids)
""")


@dataclass(frozen=True)
class Move:
    before: str
    after: str
    ids: list[str] | None = None  # None: todas las que cumplan


async def move(conn: AsyncConnection, order: Move, *, apply: bool, backup: Path | None = None) -> list[dict]:
    """Las que cambian (o cambiarían), por hora. Quien llama confirma la transacción."""
    await conn.execute(text("SET LOCAL lock_timeout = '10s'"))
    await ScheduledDealRepository(conn).lock_schedule()  # el turno de programar, editar y enviar
    found = await conn.execute(_SELECT, {"before": order.before, "margin": MARGIN, "ids": order.ids})
    rows = [dict(row) for row in found.mappings()]
    if not apply or not rows:
        return rows
    ids = [row["id"] for row in rows]
    if backup is not None:
        with backup.open("x", encoding="utf-8") as file:  # nunca pisa una copia
            json.dump({"before": order.before, "after": order.after, "ids": ids}, file, indent=1)
    await conn.execute(_UPDATE, {"after": order.after, "ids": ids})
    now = {row["id"]: row for row in (await conn.execute(_CHECK, {"ids": ids})).mappings()}
    if any(now[r["id"]]["channel"] != order.after or now[r["id"]]["rest"] != r["rest"] for r in rows):
        raise RuntimeError("Ha cambiado algo más que el canal: no se guarda nada")
    return rows


def order_from(args: argparse.Namespace, admin: str, main: str) -> Move:
    if not admin or not main or admin == main:
        raise SystemExit("Faltan los canales Admin y principal en la configuración, o son el mismo")
    if args.undo is None:
        return Move(before=admin, after=main)
    saved = json.loads(args.undo.read_text(encoding="utf-8"))
    if (saved["before"], saved["after"]) != (admin, main):
        raise SystemExit("La copia es de otros canales")
    return Move(before=main, after=admin, ids=saved["ids"])


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Manuales pendientes: de Admin al canal principal")
    parser.add_argument("--apply", action="store_true", help="guardar el cambio (sin esto, simulación)")
    parser.add_argument("--backup", type=Path, help="archivo nuevo para la copia; obligatorio con --apply")
    parser.add_argument("--undo", type=Path, help="copia con la que volver atrás")
    args = parser.parse_args(argv)
    if args.apply and args.undo is None and args.backup is None:
        parser.error("--apply necesita --backup")
    return args


async def run(args: argparse.Namespace) -> None:
    settings = get_settings()
    order = order_from(args, settings.telegram_admin_channel_id, settings.telegram_main_channel_id)
    engine = create_async_engine(
        settings.database_url, poolclass=NullPool, connect_args={"statement_cache_size": 0},
    )
    try:
        async with engine.connect() as conn:
            rows = await move(conn, order, apply=args.apply, backup=args.backup)
            await (conn.commit() if args.apply else conn.rollback())
    finally:
        await engine.dispose()
    for row in rows:
        print(f"{row['scheduled_at'].astimezone(MADRID):%d/%m %H:%M}  {row['id']}  {row['title'][:70]}")
    target = "canal Admin" if args.undo else "canal principal"
    print(f"{len(rows)} {'pasadas' if args.apply else 'pasarían (simulación)'} al {target}")
    if args.undo and len(rows) < len(order.ids or []):
        print(f"{len(order.ids) - len(rows)} de la copia no se tocan: ya han salido, falta poco o se han cambiado")


if __name__ == "__main__":
    asyncio.run(run(parse()))
