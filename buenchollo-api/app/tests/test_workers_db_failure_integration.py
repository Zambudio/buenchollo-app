"""Los programadores ante un fallo real de la base de datos (PostgreSQL).

El error queda registrado con su identificador, la sesión sigue sirviendo, los
demás siguen y nada se envía dos veces ni se da por enviado si no salió. El
fallo lo provoca un trigger que rechaza un cambio concreto de una fila concreta.
Telegram, Amazon, WhatsApp y el correo son simulados.
"""

import uuid
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.alerts.domain.models import Alert
from app.modules.deals.domain.models import Deal
from app.modules.emails.application import digest_worker
from app.modules.products.domain.entities import ProductPreview
from app.modules.scheduled_deals.application import publication_worker
from app.modules.scheduled_deals.application.publication_worker import ScheduledPublicationWorker
from app.modules.scheduled_deals.domain.models import ScheduledDeal, ScheduledDealStatus
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository
from app.modules.whatsapp.application import publisher as whatsapp
from app.modules.whatsapp.domain.models import WhatsAppPost
from app.modules.whatsapp.infrastructure.gateway_client import GatewayError, GatewayStatus
from app.modules.whatsapp.infrastructure.repository import WhatsAppRepository

_DB_URL = get_settings().database_url or ""

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
    # Crean triggers y el esquema `auth`: solo en una BD desechable, nunca en Supabase.
    pytest.mark.skipif("supabase" in (urlsplit(_DB_URL).hostname or ""), reason="solo contra una BD desechable"),
]

NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def _now(monkeypatch):
    """La hora de cada prueba, no la de cargar el fichero: los plazos se comparan con la hora real."""
    monkeypatch.setitem(globals(), "NOW", datetime.now(timezone.utc).replace(microsecond=0))


@pytest_asyncio.fixture
async def engine():
    engine = create_async_engine(_DB_URL, connect_args={"statement_cache_size": 0})
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session(engine):
    """Como la de los jobs (`core/jobs.py`)."""
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session


@asynccontextmanager
async def _rejecting(engine, table: str, condition: str):
    """La BD rechaza los UPDATE de `table` que cumplan `condition`."""
    async with engine.begin() as conn:
        await conn.execute(text(
            "CREATE OR REPLACE FUNCTION it_rechaza() RETURNS trigger LANGUAGE plpgsql AS "
            "$$ BEGIN RAISE EXCEPTION 'it_fallo_simulado'; END $$"
        ))
        await conn.execute(text(
            f"CREATE TRIGGER it_rechaza BEFORE UPDATE ON {table} FOR EACH ROW WHEN ({condition}) "
            "EXECUTE FUNCTION it_rechaza()"
        ))
    try:
        yield
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP TRIGGER it_rechaza ON {table}"))


@contextmanager
def _losing_reservation():
    """La reserva de WhatsApp (`sending_at`) se guarda, pero la respuesta del commit se pierde."""
    commit, lost = AsyncSession.commit, []

    async def cut(session):
        lose = not lost and any(
            isinstance(row, WhatsAppPost) and row.sending_at and row.status == "pending"
            for row in session.identity_map.values()
        )
        await commit(session)
        if lose:
            lost.append(True)
            raise ConnectionResetError("it_fallo_simulado")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(AsyncSession, "commit", cut)
        yield
    assert lost, "no se ha llegado a cortar"


def _errors(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]


async def _usable(session) -> bool:
    return (await session.execute(text("SELECT 1"))).scalar_one() == 1


# ── Canal de WhatsApp ────────────────────────────────────────────────────────


class Gateway:
    def __init__(self, error=None):
        self.error, self.sent = error, []

    def status(self):
        return GatewayStatus(connection="open")

    def channel(self, *, jid=None, invite=None):
        return {"jid": jid, "name": "Canal", "role": "OWNER"}

    def send(self, jid, text, image=None, size=None):
        if self.error:
            raise self.error
        self.sent.append(text)
        return "MSG1"


@pytest_asyncio.fixture
async def post(engine):
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        post = WhatsAppPost(text=f"it-{uuid.uuid4().hex[:8]}", created_at=NOW, not_before=NOW)
        setup.add(post)
        await setup.commit()
    yield post
    whatsapp._last_alert.clear()
    whatsapp._unsent.clear()
    async with AsyncSession(engine) as cleanup:
        await cleanup.execute(delete(WhatsAppPost).where(WhatsAppPost.id == post.id))
        await cleanup.commit()


async def _whatsapp_step(engine, gateway, now, notices):
    """Un paso del job, con su propia sesión."""
    settings = SimpleNamespace(
        whatsapp_enabled=True, whatsapp_channel="123@newsletter", whatsapp_min_interval_minutes=0,
        whatsapp_daily_limit=100, whatsapp_gateway_url="", whatsapp_gateway_token="",
    )
    async with AsyncSession(engine, expire_on_commit=False) as session:
        publisher = whatsapp.WhatsAppPublisher(
            session, WhatsAppRepository(session), settings, client=gateway, notify=notices.append
        )
        published = await publisher.run(now)
        assert await _usable(session)
        return published


async def _saved_post(engine, post) -> WhatsAppPost:
    async with AsyncSession(engine) as session:
        return (await session.execute(select(WhatsAppPost).where(WhatsAppPost.id == post.id))).scalar_one()


async def test_whatsapp_salio_pero_no_se_guardo(engine, post, caplog):
    gateway, notices = Gateway(), []
    async with _rejecting(engine, "whatsapp_posts", f"NEW.id = '{post.id}' AND NEW.status = 'published'"):
        assert await _whatsapp_step(engine, gateway, NOW, notices) == 0
        [error] = _errors(caplog)
        assert post.id in error
        assert "it_fallo_simulado" in caplog.text

    # Con la BD ya bien: ni se repite enseguida ni pasado el plazo, y se avisa.
    assert await _whatsapp_step(engine, gateway, NOW + timedelta(minutes=5), notices) == 0
    [failure] = notices
    assert "fallo al procesar" in failure and post.text in failure
    await _whatsapp_step(engine, gateway, NOW + timedelta(minutes=15), notices)
    assert gateway.sent == [post.text]
    assert (await _saved_post(engine, post)).status == "published"
    assert len(notices) == 2 and "sin confirmar" in notices[1]


async def test_whatsapp_no_salio_y_no_se_guardo(engine, post, caplog):
    """La pasarela la rechazó: no puede acabar como publicada."""
    gateway, notices = Gateway(GatewayError("rechazada", status=502)), []
    condition = f"NEW.id = '{post.id}' AND OLD.sending_at IS NOT NULL AND NEW.sending_at IS NULL"
    async with _rejecting(engine, "whatsapp_posts", condition):
        assert await _whatsapp_step(engine, gateway, NOW, notices) == 0
        assert post.id in _errors(caplog)[0]

    assert await _whatsapp_step(engine, gateway, NOW + timedelta(minutes=15), notices) == 0
    saved = await _saved_post(engine, post)
    assert (saved.status, saved.sending_at, saved.attempts) == ("pending", None, 0)

    gateway.error = None
    assert await _whatsapp_step(engine, gateway, NOW + timedelta(minutes=20), notices) == 1
    assert gateway.sent == [post.text] and len(notices) == 1


async def test_whatsapp_corte_tras_enviar_y_no_se_guardo_no_se_repite(engine, post):
    """Sin respuesta de la pasarela pudo salir: no se reenvía y se avisa."""
    gateway, notices = Gateway(GatewayError("sin respuesta (ConnectionError)", unknown=True)), []
    condition = f"NEW.id = '{post.id}' AND NEW.status = 'published'"
    async with _rejecting(engine, "whatsapp_posts", condition):
        await _whatsapp_step(engine, gateway, NOW, notices)
    gateway.error = None
    await _whatsapp_step(engine, gateway, NOW + timedelta(minutes=15), notices)
    assert gateway.sent == [] and "sin confirmar" in notices[-1]


async def test_whatsapp_se_pierde_la_respuesta_al_reservar(engine, post):
    """La reserva se guardó, pero no se llegó a llamar a la pasarela: sale después, una vez."""
    gateway, notices = Gateway(), []
    with _losing_reservation():
        assert await _whatsapp_step(engine, gateway, NOW, notices) == 0
    saved = await _saved_post(engine, post)
    assert (saved.status, saved.sending_at, gateway.sent) == ("pending", NOW, [])

    for minutes in (5, 10, 15, 20):
        await _whatsapp_step(engine, gateway, NOW + timedelta(minutes=minutes), notices)
    assert gateway.sent == [post.text] and (await _saved_post(engine, post)).last_error is None
    assert len(notices) == 1 and "fallo al procesar" in notices[0]


async def test_whatsapp_se_reserva_y_se_reinicia_no_se_repite(engine, post):
    """Sin la memoria del proceso no se sabe si salió: no se reenvía y se avisa."""
    gateway, notices = Gateway(), []
    with _losing_reservation():
        await _whatsapp_step(engine, gateway, NOW, notices)
    whatsapp._unsent.clear()
    for minutes in (5, 15, 20):
        await _whatsapp_step(engine, gateway, NOW + timedelta(minutes=minutes), notices)
    assert gateway.sent == [] and "sin confirmar" in notices[-1]


async def test_whatsapp_caducada_a_mitad_de_envio_no_se_da_por_descartada(engine, post, schedules):
    """Pudo salir: hay que mirarlo en el Canal, no decir que no se publicó."""
    async with AsyncSession(engine) as setup:
        await setup.execute(update(Deal).where(Deal.id == schedules.bad_deal).values(status="expired"))
        await setup.execute(update(WhatsAppPost).where(WhatsAppPost.id == post.id).values(
            deal_id=schedules.bad_deal, sending_at=NOW - timedelta(minutes=15)))
        await setup.commit()
    gateway, notices = Gateway(), []
    await _whatsapp_step(engine, gateway, NOW, notices)
    assert gateway.sent == [] and (await _saved_post(engine, post)).status == "published"
    assert len(notices) == 1 and "sin confirmar" in notices[0]


async def test_whatsapp_una_que_no_se_puede_cerrar_no_frena_a_las_demas(engine, post):
    gateway, notices = Gateway(), []
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        other = WhatsAppPost(text=f"{post.text}-otra", created_at=NOW - timedelta(minutes=5), not_before=NOW)
        setup.add(other)
        await setup.commit()
    try:
        async with _rejecting(engine, "whatsapp_posts", f"NEW.id = '{post.id}' AND NEW.status = 'published'"):
            for minutes in (0, 15, 30, 65, 70):
                await _whatsapp_step(engine, gateway, NOW + timedelta(minutes=minutes), notices)
        assert gateway.sent == [post.text, other.text]
        assert len(notices) == 1, "ni un aviso por paso"
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(WhatsAppPost).where(WhatsAppPost.id == other.id))
            await cleanup.commit()


# ── Chollos programados ──────────────────────────────────────────────────────


class Bot:
    last_error = None

    def __init__(self):
        self.ok, self.posts, self.notices = True, [], []

    def send_preformatted(self, text, entities, image_url=None, chat_id=None):
        self.posts.append(text)
        return self.ok

    def send_admin_notification(self, text, chat_id=None):
        self.notices.append(text)
        return True


@pytest_asyncio.fixture
async def schedules(engine):
    """Tres programaciones a su hora; la del medio es la que falla."""
    ids, deals = [], []
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        for i, name in enumerate(("antes", "falla", "despues")):
            asin = "IT" + uuid.uuid4().hex[:8].upper()
            deal = Deal(title=f"{name} {asin}", slug=f"it-{asin.lower()}", current_price=50, images=[],
                        affiliate_url=f"https://www.amazon.es/dp/{asin}", status="scheduled", external_id=asin)
            setup.add(deal)
            await setup.flush()
            scheduled = ScheduledDeal(
                deal_id=deal.id, asin=asin, title=deal.title, telegram_text=f"🔥 {name}", offer_price=50,
                affiliate_url=deal.affiliate_url, scheduled_at=NOW - timedelta(minutes=3 - i),
            )
            setup.add(scheduled)
            await setup.flush()
            ids.append(scheduled.id)
            deals.append(deal.id)
        await setup.commit()
    yield SimpleNamespace(ids=ids, bad=ids[1], bad_deal=deals[1])
    async with AsyncSession(engine) as cleanup:
        await cleanup.execute(delete(Deal).where(Deal.id.in_(deals)))
        await cleanup.commit()


async def _publish_due(engine, bot, now=None):
    async with AsyncSession(engine, expire_on_commit=False) as session:
        amazon = SimpleNamespace(
            get_product_preview=lambda asin: ProductPreview(asin=asin, current_price=50, in_stock=True)
        )
        worker = ScheduledPublicationWorker(
            session, ScheduledDealRepository(session), amazon, bot, "-1", "-2", whatsapp_auto=lambda channel: True
        )
        await worker.process_due(now or NOW)
        assert await _usable(session)


async def _saved(engine, schedules) -> list[ScheduledDeal]:
    async with AsyncSession(engine) as session:
        rows = (await session.execute(select(ScheduledDeal).where(ScheduledDeal.id.in_(schedules.ids)))).scalars()
        by_id = {row.id: row for row in rows}
    return [by_id[i] for i in schedules.ids]


async def _deal_status(engine, deal_id) -> str:
    async with AsyncSession(engine) as session:
        return (await session.execute(select(Deal.status).where(Deal.id == deal_id))).scalar_one()


PUBLISHED, ERROR, SCHEDULED = ScheduledDealStatus.PUBLISHED, ScheduledDealStatus.ERROR, ScheduledDealStatus.SCHEDULED


async def test_programada_la_bd_falla_antes_de_enviar(engine, schedules, caplog):
    bot = Bot()
    async with _rejecting(engine, "scheduled_deals", f"NEW.id = '{schedules.bad}' AND NEW.claimed_at IS NOT NULL"):
        await _publish_due(engine, bot)

    rows = await _saved(engine, schedules)
    assert [row.status for row in rows] == [PUBLISHED, ERROR, PUBLISHED]
    assert len(bot.posts) == 2 and not any("falla" in post for post in bot.posts)
    [notice] = bot.notices
    assert rows[1].title in notice
    # El motivo se ve en el panel y en Telegram: sin SQL ni datos de la fila.
    assert "base de datos" in rows[1].cancellation_reason
    assert "UPDATE" not in rows[1].cancellation_reason + notice
    assert any(schedules.bad in error for error in _errors(caplog)) and "it_fallo_simulado" in caplog.text

    await _publish_due(engine, bot, NOW + timedelta(minutes=30))
    assert len(bot.posts) == 2 and len(bot.notices) == 1


async def test_programada_sale_pero_la_bd_no_lo_guarda(engine, schedules, caplog):
    """Ya está en Telegram: marcarla como error invitaría a repetirla."""
    bot = Bot()
    condition = f"NEW.id = '{schedules.bad}' AND NEW.status = 'publicado' AND NEW.cancellation_reason IS NULL"
    async with _rejecting(engine, "scheduled_deals", condition):
        await _publish_due(engine, bot)

    rows = await _saved(engine, schedules)
    assert [row.status for row in rows] == [PUBLISHED] * 3
    assert rows[1].cancellation_reason == publication_worker.SAVE_FAILED
    assert await _deal_status(engine, schedules.bad_deal) == "active"
    [notice] = bot.notices
    assert rows[1].title in notice and "No la repitas" in notice
    assert any(schedules.bad in error for error in _errors(caplog)) and "it_fallo_simulado" in caplog.text

    await _publish_due(engine, bot, NOW + timedelta(minutes=30))
    assert sum("falla" in post for post in bot.posts) == 1 and len(bot.notices) == 1


async def test_programada_sale_y_la_bd_no_deja_cerrarla(engine, schedules):
    """Ni el resultado ni el cierre se pueden guardar: se queda reservada y no se repite."""
    bot = Bot()
    async with _rejecting(engine, "scheduled_deals", f"NEW.id = '{schedules.bad}' AND NEW.status <> 'programado'"):
        await _publish_due(engine, bot)
        rows = await _saved(engine, schedules)
        assert [row.status for row in rows] == [PUBLISHED, SCHEDULED, PUBLISHED]
        assert rows[1].claimed_at is not None
        await _publish_due(engine, bot, NOW + timedelta(minutes=30))
        await _publish_due(engine, bot, NOW + timedelta(minutes=60))

    assert sum("falla" in post for post in bot.posts) == 1
    assert len(bot.notices) == 1 and "no se puede cerrar" in bot.notices[0]


async def test_programada_rechazada_por_telegram_queda_en_error(engine, schedules):
    bot = Bot()
    bot.ok = False
    await _publish_due(engine, bot)

    assert [row.status for row in await _saved(engine, schedules)] == [ERROR] * 3
    assert len(bot.notices) == 3


async def test_programada_rechazada_y_sin_guardar_no_acaba_como_publicada(engine, schedules):
    bot = Bot()
    bot.ok = False
    async with _rejecting(engine, "scheduled_deals", f"NEW.id = '{schedules.bad}' AND NEW.status <> 'programado'"):
        await _publish_due(engine, bot)
        assert (await _saved(engine, schedules))[1].status == SCHEDULED
    tried = len(bot.posts)

    await _publish_due(engine, bot, NOW + timedelta(minutes=30))
    row = (await _saved(engine, schedules))[1]
    assert row.status == ERROR and await _deal_status(engine, schedules.bad_deal) != "active"
    assert len(bot.posts) == tried, "no se reenvía"
    assert sum(row.title in notice for notice in bot.notices) == 1


async def test_programada_rechazada_mientras_otro_proceso_tiene_la_fila(engine, schedules):
    """El vigilante de atrasadas retiene la fila mientras avisa, al rechazarla y al cerrarla."""
    bot = Bot()
    lock = select(ScheduledDeal.id).where(ScheduledDeal.id == schedules.bad).with_for_update()
    async with AsyncSession(engine) as watchdog:

        class Session(AsyncSession):
            async def rollback(self):
                await super().rollback()
                if bot.posts and "falla" in bot.posts[-1] and not watchdog.in_transaction():
                    await watchdog.execute(lock)

        bot.ok = False
        async with Session(engine, expire_on_commit=False) as session:
            amazon = SimpleNamespace(
                get_product_preview=lambda asin: ProductPreview(asin=asin, current_price=50, in_stock=True)
            )
            await ScheduledPublicationWorker(
                session, ScheduledDealRepository(session), amazon, bot, "-1", "-2", whatsapp_auto=lambda channel: True
            ).process_due(NOW)
        assert watchdog.in_transaction()
        await _publish_due(engine, bot, NOW + timedelta(minutes=30))
        assert (await _saved(engine, schedules))[1].status == SCHEDULED
        await watchdog.rollback()

    await _publish_due(engine, bot, NOW + timedelta(minutes=35))
    assert [row.status for row in await _saved(engine, schedules)] == [ERROR] * 3
    assert len(bot.posts) == 3 and len(bot.notices) == 3


# ── Resumen nocturno de alertas ──────────────────────────────────────────────


@pytest_asyncio.fixture(params=["error", "conexion"])
async def subscribers(engine, request):
    """Tres usuarios con la misma alerta; la consulta del segundo falla o tira la conexión."""
    failure = {
        "error": "RAISE EXCEPTION 'it_fallo_simulado'", "conexion": "PERFORM pg_terminate_backend(pg_backend_pid())",
    }[request.param]
    users = [str(uuid.uuid4()) for _ in range(3)]
    tag = uuid.uuid4().hex[:8]
    async with engine.connect() as conn:
        if (await conn.execute(text("SELECT to_regnamespace('auth')"))).scalar() is not None:
            pytest.skip("esta BD ya tiene un esquema `auth`")
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        await setup.execute(text("CREATE SCHEMA auth"))
        await setup.execute(text(
            "CREATE FUNCTION auth.email_of(id uuid) RETURNS text LANGUAGE plpgsql AS $$ BEGIN "
            f"IF id = '{users[1]}' THEN {failure}; END IF; RETURN id || '@example.test'; END $$"
        ))
        ids = ", ".join(f"('{u}'::uuid)" for u in users)
        await setup.execute(text(
            f"CREATE VIEW auth.users AS SELECT id, auth.email_of(id) AS email FROM (VALUES {ids}) AS u(id)"
        ))
        deal = Deal(title=f"Producto {tag}", slug=f"it-{tag}", current_price=50, images=[], status="active",
                    affiliate_url="https://www.amazon.es/dp/B0TEST1234", published_at=datetime.now(timezone.utc))
        setup.add(deal)
        for user in users:
            setup.add(Alert(user_id=user, name="Alerta", keyword=tag, notify_email=True))
            await setup.flush()  # se leen en este orden
        await setup.commit()
    yield users
    async with AsyncSession(engine) as cleanup:
        await cleanup.execute(text("DROP SCHEMA auth CASCADE"))
        await cleanup.execute(delete(Alert).where(Alert.user_id.in_(users)))
        await cleanup.execute(delete(Deal).where(Deal.id == deal.id))
        await cleanup.commit()


async def test_resumen_el_fallo_de_un_usuario_no_deja_sin_correo_a_los_demas(subscribers, monkeypatch, caplog):
    sent = []

    class Sender:
        def __init__(self, settings):
            pass

        def send(self, email):
            sent.append(email.to)
            return True

    monkeypatch.setattr(digest_worker, "SmtpEmailSender", Sender)

    await digest_worker._process_nightly_alert_digest(get_settings())

    first, bad, last = subscribers
    assert sent == [f"{first}@example.test", f"{last}@example.test"]
    [error] = _errors(caplog)
    assert bad in error
