import asyncio

import pytest
from telethon import TelegramClient, errors, utils
from telethon.sessions import MemorySession
from telethon.tl import types
from telethon.tl.functions import channels, messages

from mensajero import gateway as gateway_module
from mensajero.gateway import AccountLimited, Forbidden, Gateway, Rejected, UnknownDelivery, WaitRequired
from mensajero.terminal import UserError
from tests.fakes import SOURCE_ID, SOURCE_LINK, TEST_ID, TEST_LINK, FakeTelegram, channel, post


async def opened(telegram, target=TEST_LINK):
    gateway = Gateway(telegram)
    await gateway.open_source(SOURCE_LINK)
    await gateway.open_target(target)
    return gateway


def test_forward_hides_author_and_goes_to_test_channel():
    telegram = FakeTelegram()

    async def go():
        gateway = await opened(telegram)
        return await gateway.forward(await gateway.read_source(5))

    assert asyncio.run(go()) == 900
    request, = telegram.writes
    assert request.drop_author is True
    assert request.from_peer.channel_id == SOURCE_ID and request.to_peer.channel_id == TEST_ID


def test_copy_reuses_entities_and_photo():
    telegram = FakeTelegram()

    async def go():
        gateway = await opened(telegram, None)
        await gateway.copy(await gateway.read_source(5))

    asyncio.run(go())
    request, = telegram.writes
    assert isinstance(request.peer, types.InputPeerSelf)
    assert request.entities == post().entities
    assert request.media.id.id == post().media.photo.id


def test_copy_of_unsupported_media_is_not_sent():
    telegram = FakeTelegram(post(media=types.MessageMediaDice(1, "🎲")))

    async def go():
        gateway = await opened(telegram)
        await gateway.copy(await gateway.read_source(5))

    with pytest.raises(Rejected):
        asyncio.run(go())
    assert not telegram.writes


@pytest.mark.parametrize("reference", ["@buenchollotech", "https://t.me/BuenCholloTech", "t.me/+principal"])
def test_main_channel_is_never_a_target(reference):
    telegram = FakeTelegram()
    telegram.public["BuenCholloTech"] = telegram.chats["principal"] = telegram.public["buenchollotech"]
    with pytest.raises(UserError, match="canal principal"):
        asyncio.run(opened(telegram, reference))


def test_main_channel_is_detected_by_secondary_username():
    telegram = FakeTelegram()
    telegram.chats["prueba"] = channel(300, usernames=[types.Username("BuenCholloTech", active=True)])
    with pytest.raises(UserError, match="canal principal"):
        asyncio.run(opened(telegram))


def test_public_channel_and_source_are_not_valid_targets():
    telegram = FakeTelegram()
    telegram.public["otro"] = channel(400, "otro")
    with pytest.raises(UserError, match="privado"):
        asyncio.run(opened(telegram, "@otro"))
    with pytest.raises(UserError, match="origen"):
        asyncio.run(opened(telegram, SOURCE_LINK))


@pytest.mark.parametrize("flags", [
    {"broadcast": False, "megagroup": True},
    {"broadcast": False, "gigagroup": True},
    {"broadcast": True, "megagroup": True},
    {"broadcast": True, "monoforum": True},
    {"broadcast": False},
])
def test_only_a_channel_is_a_valid_target(flags):
    telegram = FakeTelegram()
    telegram.chats["prueba"] = channel(TEST_ID, **flags)
    with pytest.raises(UserError, match="no un grupo"):
        asyncio.run(opened(telegram))


def test_source_can_be_a_group():
    telegram = FakeTelegram()
    telegram.chats["origen"] = channel(SOURCE_ID, broadcast=False, megagroup=True)
    asyncio.run(opened(telegram))


def test_link_must_belong_to_the_source():
    telegram = FakeTelegram()
    telegram.chats["origen"] = channel(SOURCE_ID, "admin_chat")

    async def go():
        gateway = await opened(telegram)
        for chat in (None, str(SOURCE_ID), "admin_chat", "ADMIN_chat"):
            gateway.require_source(chat)
        for chat in (str(TEST_ID), "buenchollotech", "1"):
            with pytest.raises(UserError, match="otro chat"):
                gateway.require_source(chat)

    asyncio.run(go())


def test_never_joins_a_chat():
    telegram = FakeTelegram()
    telegram.chats["prueba"] = types.ChatInvite("Chat", types.PhotoEmpty(1), 3, 0)
    with pytest.raises(UserError, match="Entra primero"):
        asyncio.run(opened(telegram))


@pytest.mark.parametrize("reference", ["-1001234567890", "https://t.me/c/123/4", "", "hola"])
def test_other_references_are_rejected_without_asking_telegram(reference):
    telegram = FakeTelegram()
    with pytest.raises(UserError):
        asyncio.run(Gateway(telegram).open_source(reference))
    assert not telegram.calls


@pytest.mark.parametrize("request_", [
    messages.GetDialogsRequest(None, 0, types.InputPeerEmpty(), 10, 0),
    messages.GetHistoryRequest(types.InputPeerSelf(), 0, None, 0, 10, 0, 0, 0),
    messages.GetMessagesRequest([types.InputMessageID(5)]),
    channels.GetMessagesRequest(types.InputChannel(TEST_ID, 1), [types.InputMessageID(5)]),
    channels.GetMessagesRequest(types.InputChannel(999, 1), [types.InputMessageID(5)]),
    messages.SendMessageRequest(types.InputPeerChannel(300, 1), "hola"),
    messages.SendMessageRequest(types.InputPeerUser(1, 1), "hola"),
    messages.SendMessageRequest(types.InputPeerSelf(), "hola"),
    messages.ForwardMessagesRequest(types.InputPeerChannel(999, 1), [1], types.InputPeerChannel(TEST_ID, 1)),
    messages.ForwardMessagesRequest(types.InputPeerChannel(SOURCE_ID, 1), [1], types.InputPeerChannel(300, 1)),
    messages.DeleteMessagesRequest([1]),
])
def test_anything_outside_the_allowed_list_is_blocked(request_):
    telegram = FakeTelegram()

    async def go():
        gateway = await opened(telegram)
        telegram.calls.clear()
        await gateway._call(request_)

    with pytest.raises(Forbidden):
        asyncio.run(go())
    assert not telegram.calls


def test_chats_cannot_be_changed_once_set():
    async def go():
        gateway = await opened(FakeTelegram())
        with pytest.raises(Forbidden):
            await gateway.open_target(None)
        with pytest.raises(Forbidden):
            await gateway.open_source(TEST_LINK)

    asyncio.run(go())


@pytest.mark.parametrize("error, expected", [
    (errors.FloodWaitError(None, 42), WaitRequired),
    (errors.SlowModeWaitError(None, 42), WaitRequired),
    (errors.PeerFloodError(None), AccountLimited),
    (errors.UserRestrictedError(None), AccountLimited),
    (errors.AuthKeyUnregisteredError(None), AccountLimited),
    (errors.FloodError(None, "FLOOD"), AccountLimited),
    (errors.ChatForwardsRestrictedError(None), Rejected),
    (errors.ChatWriteForbiddenError(None), Rejected),
    (errors.ServerError(None, "INTERNAL"), UnknownDelivery),
    (errors.RpcCallFailError(None), UnknownDelivery),
    (errors.TimedOutError(None, "TIMEOUT"), UnknownDelivery),
    (errors.RandomIdDuplicateError(None), UnknownDelivery),
    (ConnectionError(), UnknownDelivery),
    (OSError(), UnknownDelivery),
])
def test_failed_send_is_classified_and_never_repeated(error, expected):
    telegram = FakeTelegram()
    telegram.fail[messages.ForwardMessagesRequest] = error

    async def go():
        gateway = await opened(telegram)
        await gateway.forward(await gateway.read_source(5))

    with pytest.raises(expected):
        asyncio.run(go())
    assert len(telegram.writes) == 1


def test_send_without_answer_is_unknown(monkeypatch):
    monkeypatch.setattr(gateway_module, "REQUEST_TIMEOUT_SECONDS", 0.01)
    telegram = FakeTelegram()

    async def invoke(request):
        if isinstance(request, messages.ForwardMessagesRequest):
            await asyncio.sleep(10)
        return await telegram(request)

    async def go():
        gateway = await opened(invoke)
        await gateway.forward(await gateway.read_source(5))

    with pytest.raises(UnknownDelivery):
        asyncio.run(go())


def test_requests_are_valid_for_the_real_client():
    """El cliente real, sin conectar, prepara y serializa cada petición: ninguna
    necesita consultar otros chats para resolver el destino."""
    telegram = FakeTelegram()

    async def go():
        client = TelegramClient(MemorySession(), 1, "x")
        for target in (TEST_LINK, None):
            gateway = await opened(telegram, target)
            original = await gateway.read_source(5)
            await gateway.is_premium()
            await gateway.read_result(await gateway.forward(original))
            await gateway.read_result(await gateway.copy(original))
        for request in telegram.calls:
            await request.resolve(client, utils)
            assert bytes(request)

    asyncio.run(go())
