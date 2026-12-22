"""Aviso de programaciones atrasadas (incidente del 2026-12-10).

El scheduler se quedó colgado y las programaciones siguieron «programado» sin
ningún error durante horas. El vigilante corre en el proceso de la API (no en
el scheduler, que es lo que vigila) y avisa una sola vez por programación a un
chat privado de Telegram (`TELEGRAM_OPS_CHAT_ID`), nunca al canal público. Sin
ese chat, el aviso queda solo como warning en el log.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.modules.scheduled_deals.application import overdue_watchdog
from app.modules.scheduled_deals.application.overdue_watchdog import (
    OVERDUE_AFTER,
    OverdueScheduleWatchdog,
    start_overdue_watchdog,
)

NOW = datetime(2026, 12, 10, 11, 20, tzinfo=timezone.utc)


class FakeRepo:
    def __init__(self, overdue):
        self.overdue = overdue
        self.calls = []

    async def claim_overdue(self, cutoff, now):
        self.calls.append((cutoff, now))
        claimed, self.overdue = self.overdue, []
        return claimed


class FakeSession:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _row(title, minutes_ago):
    return SimpleNamespace(title=title, scheduled_at=NOW - timedelta(minutes=minutes_ago))


@pytest.mark.asyncio
async def test_avisa_de_las_programaciones_con_mas_de_15_min_de_retraso():
    repo = FakeRepo([_row("Auriculares X", 20), _row("Portátil Y", 50)])
    session, sent = FakeSession(), []
    watchdog = OverdueScheduleWatchdog(session, repo, notify=lambda text: sent.append(text) or True)

    assert await watchdog.check(NOW) == 2

    assert repo.calls == [(NOW - OVERDUE_AFTER, NOW)]
    assert OVERDUE_AFTER == timedelta(minutes=15)
    assert len(sent) == 1
    assert "2 publicaciones programadas" in sent[0]
    assert "Auriculares X" in sent[0] and "Portátil Y" in sent[0]
    # Hora de Madrid (UTC+1 en diciembre).
    assert "12:00" in sent[0] and "11:30" in sent[0]
    assert "buenchollo-scheduler" in sent[0]
    assert session.commits == 1


@pytest.mark.asyncio
async def test_no_repite_el_aviso_en_el_siguiente_tick():
    repo = FakeRepo([_row("Auriculares X", 20)])
    sent = []
    watchdog = OverdueScheduleWatchdog(FakeSession(), repo, notify=lambda text: sent.append(text) or True)

    await watchdog.check(NOW)
    assert await watchdog.check(NOW + timedelta(minutes=5)) == 0

    assert len(sent) == 1


@pytest.mark.asyncio
async def test_sin_atrasos_no_avisa():
    sent = []
    watchdog = OverdueScheduleWatchdog(FakeSession(), FakeRepo([]), notify=lambda text: sent.append(text) or True)

    assert await watchdog.check(NOW) == 0
    assert sent == []


@pytest.mark.asyncio
async def test_si_telegram_falla_no_marca_como_avisado_y_se_reintenta_despues():
    session = FakeSession()
    watchdog = OverdueScheduleWatchdog(session, FakeRepo([_row("Auriculares X", 20)]), notify=lambda text: False)

    assert await watchdog.check(NOW) == 0

    assert session.commits == 0
    assert session.rollbacks == 1


def _settings(**overrides):
    values = {
        "telegram_enabled": True, "telegram_bot_token": "token", "telegram_ops_chat_id": "12345",
        "telegram_main_channel_id": "-1001111111111", "telegram_admin_channel_id": "-1002222222222",
        **overrides,
    }
    return SimpleNamespace(**values)


def test_el_aviso_va_al_chat_de_operaciones(monkeypatch):
    sent = []

    class _Bot:
        def __init__(self, token):
            assert token == "token"

        def send_admin_notification(self, text, chat_id=None):
            sent.append(chat_id)
            return True

    monkeypatch.setattr(overdue_watchdog, "TelegramBot", _Bot)
    notify = overdue_watchdog._notifier(_settings())

    assert notify("hola") is True
    assert sent == ["12345"]


@pytest.mark.parametrize("overrides", [{"telegram_ops_chat_id": ""}, {"telegram_bot_token": ""}])
def test_sin_chat_de_operaciones_solo_queda_el_warning_del_log(monkeypatch, caplog, overrides):
    monkeypatch.setattr(overdue_watchdog, "TelegramBot", lambda token: pytest.fail("no debe usar Telegram"))
    notify = overdue_watchdog._notifier(_settings(**overrides))

    with caplog.at_level("WARNING", logger=overdue_watchdog.__name__):
        assert notify("⚠️ 1 publicación atrasada") is True

    assert "1 publicación atrasada" in caplog.text


@pytest.mark.asyncio
async def test_no_arranca_sin_bd_ni_con_telegram_desactivado():
    assert start_overdue_watchdog(_settings(), None) is None
    assert start_overdue_watchdog(_settings(telegram_enabled=False), object()) is None
    task = start_overdue_watchdog(_settings(telegram_ops_chat_id=""), object())
    assert task is not None
    task.cancel()


@pytest.mark.asyncio
async def test_el_bucle_sigue_aunque_una_comprobacion_falle(monkeypatch):
    calls = []

    async def _check_once(settings, session_factory):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("BD caída")
        return 0

    monkeypatch.setattr(overdue_watchdog, "_check_once", _check_once)
    monkeypatch.setattr(overdue_watchdog, "CHECK_INTERVAL_SECONDS", 0)

    task = start_overdue_watchdog(_settings(), object())
    while len(calls) < 3:
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.parametrize(
    ("ops_chat", "reason"),
    [
        ("-1001111111111", "chat privado"),   # el canal principal (público)
        ("-1003333333333", "chat privado"),   # cualquier canal o grupo
        ("@buenchollotech", "chat privado"),  # alias de canal
        ("abc", "chat privado"),
        ("0", "chat privado"),
    ],
)
def test_ops_chat_que_no_es_privado_no_envia_y_avisa_en_el_log(monkeypatch, caplog, ops_chat, reason):
    monkeypatch.setattr(overdue_watchdog, "TelegramBot", lambda token: pytest.fail("no debe usar Telegram"))
    notify = overdue_watchdog._notifier(_settings(telegram_ops_chat_id=ops_chat))

    with caplog.at_level("WARNING", logger=overdue_watchdog.__name__):
        assert notify("⚠️ 1 publicación atrasada") is True

    assert "1 publicación atrasada" in caplog.text
    assert reason in caplog.text


@pytest.mark.parametrize("field", ["telegram_main_channel_id", "telegram_admin_channel_id"])
def test_ops_chat_igual_a_un_canal_de_publicacion_no_envia(monkeypatch, caplog, field):
    monkeypatch.setattr(overdue_watchdog, "TelegramBot", lambda token: pytest.fail("no debe usar Telegram"))
    notify = overdue_watchdog._notifier(_settings(**{field: "12345"}))

    with caplog.at_level("WARNING", logger=overdue_watchdog.__name__):
        assert notify("aviso") is True

    assert field.upper() in caplog.text


@pytest.mark.asyncio
async def test_al_arrancar_avisa_una_vez_si_el_ops_chat_no_vale(caplog):
    with caplog.at_level("WARNING", logger=overdue_watchdog.__name__):
        task = start_overdue_watchdog(_settings(telegram_ops_chat_id="-1003333333333"), object())
    task.cancel()
    assert "TELEGRAM_OPS_CHAT_ID" in caplog.text
