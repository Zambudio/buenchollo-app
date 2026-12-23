"""El script que pasa al canal principal las manuales pendientes, contra PostgreSQL real."""

import json
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import text

from app.modules.scheduled_deals.domain.models import ScheduledDeal
from app.tests.test_autopilot_flow_integration import ADMIN, MAIN, pytestmark, world  # noqa: F401
from scripts.manuals_to_main import Move, move, order_from, parse

TO_MAIN = Move(before=ADMIN, after=MAIN)


async def snapshot(world):  # noqa: F811
    async with world.engine.connect() as conn:
        rows = await conn.execute(text("SELECT id::text, to_jsonb(s) AS row FROM scheduled_deals s"))
        return {row.id: row.row for row in rows}


@pytest_asyncio.fixture
async def rows(world):  # noqa: F811
    """Una de cada: la que cambia y todas las que no se pueden tocar."""
    later = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=2)
    ids, margins = {}, {}
    for n, (name, minutes, channel) in enumerate([
        ("cambia", 60, ADMIN), ("cambia también", 16, ADMIN), ("a punto", 14, ADMIN), ("ya en el principal", 60, MAIN),
        ("sin canal", 60, None), ("publicada", 60, ADMIN), ("reservada", 60, ADMIN), ("automática", 60, ADMIN),
    ]):
        ids[name] = await world.manual(f"B0TEST{n:04d}", later, telegram_channel_id=channel)
        margins[name] = minutes
    async with world.engine.begin() as conn:
        for name, minutes in margins.items():
            await conn.execute(text(
                f"UPDATE scheduled_deals SET scheduled_at = now() + interval '{minutes} minutes' WHERE id = '{ids[name]}'"
            ))
        for name, change in {
            "publicada": "status = 'publicado'", "reservada": "claimed_at = now()", "automática": "origin = 'auto'",
        }.items():
            await conn.execute(text(f"UPDATE scheduled_deals SET {change} WHERE id = '{ids[name]}'"))
    return ids


async def run(world, order, **options):  # noqa: F811
    async with world.engine.begin() as conn:
        return [row["id"] for row in await move(conn, order, **options)]


async def test_la_simulacion_no_cambia_nada(world, rows):  # noqa: F811
    before = await snapshot(world)
    assert await run(world, TO_MAIN, apply=False) == [rows["cambia también"], rows["cambia"]]
    assert await snapshot(world) == before


async def test_cambia_solo_el_canal_de_las_que_tocan_y_se_puede_deshacer(world, rows, tmp_path):  # noqa: F811
    before, copy = await snapshot(world), tmp_path / "copia.json"
    chosen = [rows["cambia también"], rows["cambia"]]

    assert await run(world, TO_MAIN, apply=True, backup=copy) == chosen

    after = await snapshot(world)
    assert after == {i: {**row, "telegram_channel_id": MAIN} if i in chosen else row for i, row in before.items()}
    assert json.loads(copy.read_text(encoding="utf-8")) == {"before": ADMIN, "after": MAIN, "ids": chosen}
    assert await run(world, TO_MAIN, apply=True, backup=tmp_path / "otra.json") == []  # nada que repetir

    # La que ha salido entretanto no vuelve atrás; la del dueño que ya iba al principal, tampoco.
    async with world.engine.begin() as conn:
        await conn.execute(text(f"UPDATE scheduled_deals SET status = 'publicado' WHERE id = '{rows['cambia']}'"))
    undo = order_from(parse(["--undo", str(copy)]), ADMIN, MAIN)
    assert await run(world, undo, apply=True) == [rows["cambia también"]]
    assert (await snapshot(world))[rows["cambia también"]] == before[rows["cambia también"]]


async def test_no_pisa_una_copia_ni_cambia_nada_sin_ella(world, rows, tmp_path):  # noqa: F811
    before, copy = await snapshot(world), tmp_path / "copia.json"
    copy.write_text("la buena")
    with pytest.raises(FileExistsError):
        await run(world, TO_MAIN, apply=True, backup=copy)
    assert await snapshot(world) == before and copy.read_text() == "la buena"
    with pytest.raises(SystemExit):
        parse(["--apply"])


async def test_si_cambiara_algo_mas_no_se_guarda(world, rows, tmp_path):  # noqa: F811
    async with world.engine.begin() as conn:
        await conn.execute(text(
            "CREATE FUNCTION retoca() RETURNS trigger LANGUAGE plpgsql AS "
            "$$ BEGIN NEW.title := 'otro'; RETURN NEW; END $$"
        ))
        await conn.execute(text(
            "CREATE TRIGGER retoca BEFORE UPDATE ON scheduled_deals FOR EACH ROW EXECUTE FUNCTION retoca()"
        ))
    before = await snapshot(world)
    with pytest.raises(RuntimeError):
        await run(world, TO_MAIN, apply=True, backup=tmp_path / "copia.json")
    assert await snapshot(world) == before


async def test_la_sesion_ve_el_canal_nuevo(world, rows, tmp_path):  # noqa: F811
    await run(world, TO_MAIN, apply=True, backup=tmp_path / "copia.json")
    assert {r.telegram_channel_id for r in await world.rows(ScheduledDeal, id=rows["cambia"])} == {MAIN}


@pytest.mark.parametrize("admin, main", [("", MAIN), (ADMIN, ""), (MAIN, MAIN)])
async def test_sin_dos_canales_distintos_no_empieza(admin, main):
    with pytest.raises(SystemExit):
        order_from(parse([]), admin, main)
