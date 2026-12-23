import asyncio

import pytest
from telethon import TelegramClient, errors, utils
from telethon.sessions import MemorySession
from telethon.tl import types
from telethon.tl.functions import channels, contacts, messages, users

from mensajero import network
from mensajero.gateway import (
    CHANNEL_TITLE, AccountLimited, Forbidden, Gateway, Rejected, UnknownDelivery, WaitRequired,
)
from mensajero.terminal import UserError
from tests.fakes import ADMIN_ID, MAIN_ID, TEST_ID, FakeTelegram, admin_chat, channel, main_channel, post

ICON = types.MessageEntityCustomEmoji(0, 2, 11)


async def opened(telegram):
    gateway = Gateway(telegram)
    await gateway.create_channel()
    return gateway, await gateway.publish("🍄 hola", [ICON])


def test_creates_a_private_channel_without_inviting_anyone():
    telegram = FakeTelegram()
    assert asyncio.run(Gateway(telegram).create_channel()) == (TEST_ID, TEST_ID * 7)
    request, = telegram.calls
    assert request.title == CHANNEL_TITLE
    assert request.broadcast and not request.megagroup and not request.forum


def test_forward_hides_author_and_stays_in_the_test_channel():
    telegram = FakeTelegram()

    async def go():
        gateway, original = await opened(telegram)
        await gateway.forward(original)

    asyncio.run(go())
    request = telegram.writes[-1]
    assert request.drop_author is True
    assert request.from_peer.channel_id == request.to_peer.channel_id == TEST_ID


def test_copy_reuses_entities():
    telegram = FakeTelegram()

    async def go():
        gateway, original = await opened(telegram)
        await gateway.copy(await gateway.read(original))

    asyncio.run(go())
    request = telegram.writes[-1]
    assert request.entities == [ICON] and request.peer.channel_id == TEST_ID


def test_copy_reuses_the_photo():
    telegram = FakeTelegram()

    async def go():
        gateway, _ = await opened(telegram)
        await gateway.copy(post())

    asyncio.run(go())
    assert telegram.writes[-1].media.id.id == post().media.photo.id


def test_copy_of_unsupported_media_is_not_sent():
    telegram = FakeTelegram()

    async def go():
        gateway, _ = await opened(telegram)
        await gateway.copy(post(media=types.MessageMediaDice(1, "🎲")))

    with pytest.raises(Rejected):
        asyncio.run(go())
    assert len(telegram.writes) == 1


def test_known_channel_is_reopened():
    telegram = FakeTelegram()
    telegram.channels[TEST_ID] = channel()

    async def go():
        gateway = Gateway(telegram)
        assert await gateway.reopen_channel(TEST_ID, TEST_ID * 7, [])
        await gateway.publish("hola", [])

    asyncio.run(go())
    assert telegram.writes[0].peer.channel_id == TEST_ID


NOT_OURS = [
    admin_chat(), main_channel(),
    channel(username="ahora_publico"),
    channel(usernames=[types.Username("BuenCholloTech", active=True)]),
    channel(title="Otro canal mío"),
    channel(creator=False),
    channel(broadcast=False, megagroup=True), channel(broadcast=False), channel(monoforum=True),
    channel(gigagroup=True), channel(access_hash=None),
]


@pytest.mark.parametrize("chat", NOT_OURS)
def test_any_other_chat_is_never_opened(chat):
    telegram = FakeTelegram()
    telegram.channels[chat.id] = chat

    async def go():
        gateway = Gateway(telegram)
        assert not await gateway.reopen_channel(chat.id, 1, [])
        assert await gateway.find_channel() is None
        await gateway.publish("hola", [])

    with pytest.raises(Forbidden):
        asyncio.run(go())
    assert not telegram.writes


def test_channel_with_other_members_is_never_opened():
    telegram = FakeTelegram()
    telegram.channels[TEST_ID] = channel()
    telegram.members[TEST_ID] = 500

    async def go():
        gateway = Gateway(telegram)
        assert not await gateway.reopen_channel(TEST_ID, 1, [])
        assert await gateway.find_channel() is None
        await gateway.publish("hola", [])

    with pytest.raises(Forbidden):
        asyncio.run(go())


def test_nothing_is_sent_once_someone_joins():
    telegram = FakeTelegram()

    async def go():
        gateway, original = await opened(telegram)
        telegram.members[TEST_ID] = 2
        message = await gateway.read(original)
        for send in (gateway.publish("hola", []), gateway.forward(original), gateway.copy(message)):
            with pytest.raises(UserError, match="Ha entrado alguien"):
                await send

    asyncio.run(go())
    assert len(telegram.writes) == 1


@pytest.mark.parametrize("error", [errors.ChannelInvalidError(None), errors.ChannelPrivateError(None)])
def test_deleted_channel_is_not_reopened(error):
    telegram = FakeTelegram()
    telegram.fail[channels.GetChannelsRequest] = error
    assert asyncio.run(Gateway(telegram).reopen_channel(TEST_ID, 1, [])) is False


def test_a_reopening_failure_is_not_taken_for_a_deleted_channel():
    telegram = FakeTelegram()
    telegram.fail[channels.GetChannelsRequest] = errors.FloodWaitError(None, 9)
    with pytest.raises(WaitRequired):
        asyncio.run(Gateway(telegram).reopen_channel(TEST_ID, 1, []))


def test_search_only_asks_for_the_test_channel():
    telegram = FakeTelegram()
    telegram.channels = {c.id: c for c in (admin_chat(), main_channel(), channel())}
    assert asyncio.run(Gateway(telegram).find_channel()) == (TEST_ID, TEST_ID * 7)
    request, = telegram.of(contacts.SearchRequest)
    assert request.q == CHANNEL_TITLE


OTHER = types.InputPeerChannel(ADMIN_ID, 1)
MAIN = types.InputPeerChannel(MAIN_ID, 1)
TEST = types.InputPeerChannel(TEST_ID, 1)


@pytest.mark.parametrize("request_", [
    messages.GetDialogsRequest(None, 0, types.InputPeerEmpty(), 10, 0),
    messages.GetHistoryRequest(TEST, 0, None, 0, 10, 0, 0, 0),
    messages.GetMessagesRequest([types.InputMessageID(5)]),
    channels.GetMessagesRequest(types.InputChannel(TEST_ID, 1), [types.InputMessageID(5)]),
    channels.GetMessagesRequest(types.InputChannel(ADMIN_ID, 1), [types.InputMessageID(900)]),
    messages.SendMessageRequest(MAIN, "hola"),
    messages.SendMessageRequest(OTHER, "hola"),
    messages.SendMessageRequest(types.InputPeerUser(1, 1), "hola"),
    messages.SendMessageRequest(types.InputPeerSelf(), "hola"),
    messages.SendMediaRequest(MAIN, types.InputMediaEmpty(), "hola"),
    messages.ForwardMessagesRequest(OTHER, [900], TEST),
    messages.ForwardMessagesRequest(TEST, [900], MAIN),
    messages.ForwardMessagesRequest(TEST, [5], TEST),
    messages.DeleteMessagesRequest([1]),
    messages.CheckChatInviteRequest("x"),
    channels.GetParticipantsRequest(types.InputChannel(ADMIN_ID, 1), types.ChannelParticipantsRecent(), 0, 2, 0),
    channels.InviteToChannelRequest(types.InputChannel(TEST_ID, 1), []),
    channels.DeleteChannelRequest(types.InputChannel(TEST_ID, 1)),
    channels.CreateChannelRequest(CHANNEL_TITLE, "", broadcast=True),
    contacts.SearchRequest("otra cosa", 10),
    contacts.ResolveUsernameRequest("buenchollotech"),
    users.GetUsersRequest([types.InputUser(1, 1)]),
])
def test_anything_outside_the_allowed_list_is_blocked(request_):
    telegram = FakeTelegram()

    async def go():
        gateway, _ = await opened(telegram)
        telegram.calls.clear()
        await gateway._call(request_)

    with pytest.raises(Forbidden):
        asyncio.run(go())
    assert not telegram.calls


@pytest.mark.parametrize("options", [{"title": "Otro", "broadcast": True}, {"title": CHANNEL_TITLE, "megagroup": True}])
def test_only_the_test_channel_can_be_created(options):
    telegram = FakeTelegram()
    with pytest.raises(Forbidden):
        asyncio.run(Gateway(telegram)._call(channels.CreateChannelRequest(about="", **options)))
    assert not telegram.calls


FAILURES = [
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
]


@pytest.mark.parametrize("error, expected", FAILURES)
def test_failed_send_is_classified_and_never_repeated(error, expected):
    telegram = FakeTelegram()
    telegram.fail[messages.ForwardMessagesRequest] = error

    async def go():
        gateway, original = await opened(telegram)
        await gateway.forward(original)

    with pytest.raises(expected):
        asyncio.run(go())
    assert len(telegram.of(messages.ForwardMessagesRequest)) == 1


@pytest.mark.parametrize("error, expected", FAILURES)
def test_failed_channel_creation_is_classified_and_never_repeated(error, expected):
    telegram = FakeTelegram()
    telegram.fail[channels.CreateChannelRequest] = error
    with pytest.raises(expected):
        asyncio.run(Gateway(telegram).create_channel())
    assert len(telegram.calls) == 1


def test_send_without_answer_is_unknown(monkeypatch):
    monkeypatch.setattr(network, "REQUEST_SECONDS", 0.01)
    telegram = FakeTelegram()

    async def invoke(request):
        if isinstance(request, messages.ForwardMessagesRequest):
            await asyncio.sleep(10)
        return await telegram(request)

    async def go():
        gateway, original = await opened(invoke)
        await gateway.forward(original)

    with pytest.raises(UnknownDelivery):
        asyncio.run(go())


def test_missing_message_reads_as_none():
    telegram = FakeTelegram()

    async def go():
        gateway, original = await opened(telegram)
        telegram.sent.clear()
        return await gateway.read(original)

    assert asyncio.run(go()) is None


@pytest.mark.parametrize("mime, expected", [
    ("application/x-tgsticker", 2), ("video/webm", 2), ("image/webp", 0),
])
def test_counts_which_icons_are_animated(mime, expected):
    telegram = FakeTelegram()
    telegram.mime = mime
    assert asyncio.run(Gateway(telegram).count_animated([1, 2])) == expected


def test_requests_are_valid_for_the_real_client():
    """El cliente real, sin conectar, prepara y serializa cada petición: ninguna
    necesita consultar otros chats para resolver el destino."""
    telegram = FakeTelegram()

    async def go():
        client = TelegramClient(MemorySession(), 1, "x")
        gateway, original = await opened(telegram)
        await gateway.is_premium()
        await gateway.count_animated([1])
        await gateway.forward(original)
        await gateway.copy(await gateway.read(original))
        await Gateway(telegram).find_channel()
        await Gateway(telegram).reopen_channel(TEST_ID, 1, [])
        for request in telegram.calls:
            await request.resolve(client, utils)
            assert bytes(request)

    asyncio.run(go())
