"""«Los chollos de la semana» en el canal principal: una vez, sin perderse en silencio."""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.core import events
from app.core.config import Settings
from app.modules.telegram.application import weekly_publication as wp
from app.modules.telegram.application.post_generator import TelegramPostGenerator
from app.modules.telegram.application.weekly_digest import WeeklyDigestService
from app.modules.telegram.domain.exceptions import TelegramAlreadyPublished
from app.tests.test_main_channel import ADMIN, MAIN, SETTINGS, Channel, FakeBot, FakeRelays, FakeService, publisher
from app.tests.test_weekly_digest import NOW, FakeAmazon, FakeRepo, _deal, _png

WHATSAPP = {"whatsapp_enabled": True, "whatsapp_channels": "main,admin"}


class Relays(FakeRelays):
    """Con la memoria que usa el resumen: cómo acabó cada intento."""

    def __init__(self):
        super().__init__()
        self.closed_at = datetime.now(timezone.utc) - timedelta(minutes=10)

    async def open(self, key, *, content, **kwargs):
        failed = sum(state == "fallido" for state in self.rows.values())
        self.content = content
        return await super().open(f"{key}.{failed + 1}" if failed else key, content=content, **kwargs)

    async def attempts(self, channel_id, content):
        assert channel_id == MAIN
        return [
            SimpleNamespace(state=s, created_at=self.closed_at, closed_at=self.closed_at, message_id=77)
            for s in self.rows.values()
        ]


class Publications:
    def __init__(self):
        self.session, self.rows = Session(), []

    async def add(self, publication):
        self.rows.append(publication)

    async def exists_since(self, channel_id, source, since):
        return bool(self.rows)


class Session:
    async def commit(self):
        pass

    @asynccontextmanager
    async def begin_nested(self):
        yield


class World:
    def __init__(self, monkeypatch, *, deals=None, service=None, fail=None, settings=None, amazon=None):
        self.channel, self.relays, self.publications = Channel(), Relays(), Publications()
        self.bot = FakeBot(self.channel, fail)
        self.bot.image = _png()
        self.service = FakeService(self.channel, **(service or {}))
        self.settings = SETTINGS.model_copy(update=WHATSAPP | (settings or {}))
        self.events, self.copies = [], []
        self.digests = WeeklyDigestService(
            FakeRepo(deals if deals is not None else [_deal(i, image_url="https://img/x") for i in range(12)]),
            amazon or FakeAmazon(), TelegramPostGenerator(ai_service=object()).build_entities, self.bot.download_image,
            "https://bct.test",
        )

        async def publish(event):
            self.events.append(event)

        monkeypatch.setattr(events, "publish", publish)
        monkeypatch.setattr(wp, "send_whatsapp_copy", lambda bot, **kwargs: self.copies.append(kwargs))
        self.restart()

    def restart(self):
        self.weekly = wp.WeeklyPublisher(
            self.publications.session, self.settings, self.digests, publisher(self.service, self.relays, self.settings),
            self.bot, self.relays, self.publications,
        )

    def of(self, kind):
        return [e for e in self.events if isinstance(e, kind)]


@pytest.mark.asyncio
async def test_sale_una_vez_en_el_principal_con_el_mensajero_y_en_whatsapp(monkeypatch):
    world = World(monkeypatch)
    assert await world.weekly.run_due(NOW) is True
    sent = world.service.received
    assert world.channel.posts == ["mensajero"] and sent["channel"] == MAIN
    assert sent["photo"].startswith(b"\xff\xd8\xff")
    # El texto llega entero: con el precio, que en los chollos se quita porque va en la tarjeta.
    assert sent["text"].count("💶") == 10 and "http" not in sent["text"]
    assert sum(e["type"] == "text_link" for e in sent["entities"]) == 11
    [whatsapp] = world.of(events.WhatsAppPostRequested)
    assert whatsapp.whatsapp_text.count("👉 https://") == 10 and whatsapp.image == sent["photo"]
    # Ni Instagram ni Facebook, que escuchan `DealPostPublished`; tampoco copia al Admin.
    assert world.events == [whatsapp] and world.copies == []
    [row] = world.publications.rows
    assert (row.channel_kind, row.source, row.telegram_message_id, row.deal_id) == ("main", "weekly", 77, None)
    assert world.relays.content == "resumen:2026-11-22"

    world.restart()
    assert await world.weekly.run_due(NOW + timedelta(minutes=5)) is False
    assert world.channel.posts == ["mensajero"] and len(world.events) == 1


@pytest.mark.asyncio
async def test_sin_el_canal_automatico_la_copia_de_whatsapp_va_al_admin(monkeypatch):
    world = World(monkeypatch, settings={"whatsapp_enabled": False})
    assert await world.weekly.run_due(NOW)
    assert [c["chat_id"] for c in world.copies] == [ADMIN] and world.events == []


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"service": {"ready": False}}, {"settings": {"telegram_relay_enabled": False}}])
async def test_sin_mensajero_sale_por_el_bot_una_sola_vez(monkeypatch, changes):
    world = World(monkeypatch, **changes)
    assert await world.weekly.run_due(NOW)
    assert await world.weekly.run_due(NOW) is False
    assert world.channel.posts == ["bot"]


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [
    {"service": {"outcome": "dudoso"}}, {"service": {"answers": False, "cancel_answers": False}},
    {"service": {"ready": False}, "fail": "duda"},
])
async def test_en_duda_no_se_repite_y_sigue_a_whatsapp(monkeypatch, changes):
    world = World(monkeypatch, **changes)
    await world.weekly.run_due(NOW)
    world.restart()
    await world.weekly.run_due(NOW + timedelta(minutes=5))
    assert len(world.channel.posts) == 1 and len(world.of(events.WhatsAppPostRequested)) == 1


@pytest.mark.asyncio
async def test_un_rechazo_seguro_se_reintenta_y_al_tercero_avisa(monkeypatch):
    world = World(monkeypatch, service={"ready": False}, fail="rechazo")
    for step in range(5):
        assert await world.weekly.run_due(NOW + timedelta(minutes=5 * step)) is False
    assert list(world.relays.rows.values()) == ["fallido"] * 3
    [alert] = world.events
    assert isinstance(alert, events.AdminAlert) and "no ha salido" in alert.text

    world = World(monkeypatch, service={"ready": False}, fail="rechazo")
    await world.weekly.run_due(NOW)
    world.bot.fail = None
    assert await world.weekly.run_due(NOW) is True and world.channel.posts == ["bot"]


@pytest.mark.asyncio
async def test_sin_collage_y_con_la_conexion_cortada_a_mitad_no_se_repite(monkeypatch):
    world, doubts = World(monkeypatch, service={"ready": False}), []
    monkeypatch.setattr(world.digests, "collage", lambda digest: None)

    def cut(method, what, **request):
        world.bot._reset_result()
        world.channel.posts.append("bot")
        world.bot.last_connection_reset, world.bot.last_retry_after = True, 2.0
        return False

    async def record_doubt(session, bot, admin, **doubt):
        doubts.append(doubt)
        world.relays.rows[doubt["key"]] = "sin_confirmar"

    world.bot._post = cut
    monkeypatch.setattr(wp, "record_doubt", record_doubt)
    await world.weekly.run_due(NOW)
    await world.weekly.run_due(NOW)
    assert world.channel.posts == ["bot"]
    assert doubts[0]["content"] == "resumen:2026-11-22" and doubts[0]["channel_id"] == MAIN


@pytest.mark.asyncio
async def test_sin_collage_sale_el_texto(monkeypatch):
    world = World(monkeypatch)
    monkeypatch.setattr(world.digests, "collage", lambda digest: None)
    assert await world.weekly.run_due(NOW)
    assert world.service.received["photo"] is None and world.service.received["text"].count("💶") == 10


@pytest.mark.asyncio
async def test_si_el_proceso_cae_tras_enviarlo_se_avisa_una_vez_de_whatsapp(monkeypatch):
    world = World(monkeypatch)
    world.relays.rows["w-2026-11-22"] = "enviado"
    for _ in range(2):
        assert await world.weekly.run_due(NOW) is False
    [alert] = world.events
    assert "WhatsApp" in alert.text and world.channel.posts == []


@pytest.mark.asyncio
async def test_recien_enviado_por_otro_proceso_no_avisa_todavia(monkeypatch):
    world = World(monkeypatch)
    world.relays.rows["w-2026-11-22"] = "enviado"
    world.relays.closed_at = datetime.now(timezone.utc)
    await world.weekly.run_due(NOW)
    assert world.events == []


@pytest.mark.asyncio
async def test_si_amazon_no_responde_espera_al_siguiente_paso(monkeypatch):
    from app.modules.products.application.preview_product_from_url import ProductProviderBusyError

    class Busy(FakeAmazon):
        down = True

        def get_product_previews(self, asins):
            if self.down:
                raise ProductProviderBusyError("429")
            return super().get_product_previews(asins)

    amazon = Busy()
    world = World(monkeypatch, amazon=amazon)
    assert await world.weekly.run_due(NOW) is False and world.relays.rows == {}
    amazon.down = False
    assert await world.weekly.run_due(NOW) is True


@pytest.mark.asyncio
async def test_el_lunes_avisa_si_no_salio(monkeypatch):
    monday = NOW + timedelta(hours=11)
    world = World(monkeypatch)
    await world.weekly.check_last(monday)
    [alert] = world.events
    assert "16–22 de noviembre" in alert.text and "no ha salido" in alert.text

    # Si salió, está en duda o ya se avisó de los tres rechazos, no dice nada.
    for rows in (["enviado"], ["sin_confirmar"], ["no_salio"], ["fallido"] * 3):
        world = World(monkeypatch)
        world.publications.rows.append("ya registrada")
        world.relays.rows = dict(enumerate(rows))
        await world.weekly.check_last(monday)
        assert world.events == []


@pytest.mark.asyncio
async def test_a_mano_no_repite_el_que_ya_salio(monkeypatch):
    world = World(monkeypatch)
    assert (await world.weekly.publish(NOW))[1] is True
    with pytest.raises(TelegramAlreadyPublished):
        await world.weekly.publish(NOW)
    assert world.channel.posts == ["mensajero"]


@pytest.mark.asyncio
async def test_sin_chollos_no_envia(monkeypatch):
    world = World(monkeypatch, deals=[])
    assert await world.weekly.run_due(NOW) is False
    assert world.channel.posts == [] and world.relays.rows == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("settings", [
    SETTINGS.model_copy(update={"weekly_digest_enabled": False}), Settings(telegram_enabled=False),
    SETTINGS.model_copy(update={"telegram_main_channel_id": ""}),
])
async def test_apagado_o_sin_canal_principal_no_abre_ni_la_bd(monkeypatch, settings):
    monkeypatch.setattr(wp, "job_session", None)
    assert await wp._run(settings, NOW) is False


def test_pasos_del_domingo_sin_coincidir_con_las_programadas():
    from app.scheduler import build_deals_scheduler

    scheduler, _ = build_deals_scheduler(Settings())

    def runs(job_id, start, end):
        trigger, found = scheduler.get_job(job_id).trigger, []
        while (at := trigger.get_next_fire_time(found[-1] if found else None, start)) and at < end:
            found.append(at)
            start = at + timedelta(microseconds=1)
        return found

    start = datetime(2026, 12, 21, tzinfo=wp.MADRID)
    due = [at for at in runs("weekly_deals_digest", start, start + timedelta(days=7)) if wp.is_due(at)]
    assert due[0] == datetime(2026, 12, 27, 22, 32, tzinfo=wp.MADRID)
    assert due[-1] == datetime(2026, 12, 27, 23, 57, tzinfo=wp.MADRID)
    assert not {at.minute for at in due} & set(range(0, 60, 5))
    [check] = runs("weekly_deals_digest_check", start, start + timedelta(days=7))
    assert (check.weekday(), check.hour) == (0, 9)
