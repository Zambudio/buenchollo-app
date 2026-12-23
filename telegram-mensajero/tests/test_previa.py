import asyncio
import base64
import json
from dataclasses import replace

import pytest
from telethon.tl import types
from telethon.tl.functions import channels, contacts, messages, upload, users

from mensajero import previa
from mensajero.compare import NO, compare
from mensajero.terminal import UserError
from tests.fakes import MAIN_ID, OWNER_NAME, TEST_ID, channel
from tests.servicio import ENTITIES, PHOTO, FakeAccount

STATE = {"channel": [TEST_ID, TEST_ID * 7]}
# Como la plantilla: acaba en líneas en blanco, dentro de la negrita.
TEXT = "🍄 Teclado\n\n🔗 Web\n\n"
BODY = {
    "clave": "prueba", "canal": "@buenchollotech", "texto": TEXT, "foto": base64.b64encode(PHOTO).decode(), "caduca": 0,
    "entidades": [*ENTITIES[:2], {"type": "bold", "offset": 0, "length": len(TEXT.encode("utf-16-le")) // 2}],
}


def account():
    telegram = FakeAccount()
    telegram.channels[TEST_ID] = channel()
    return telegram


def order(**changes):
    return previa.read_order(json.dumps({**BODY, **changes}).encode())


def check(telegram, state=STATE, **changes):
    return asyncio.run(previa.run(telegram, state, order(**changes)))


def test_publishes_the_order_only_in_the_test_channel():
    telegram = account()
    report = check(telegram)
    assert [w.peer.channel_id for w in telegram.writes] == [TEST_ID]
    sent = telegram.writes[0]
    assert isinstance(sent.media, types.InputMediaUploadedPhoto) and sent.silent and sent.message == TEXT
    text = previa.render(report)
    assert "RESULTADO: SIRVE" in text
    assert "Teclado" not in text and OWNER_NAME not in text


def test_trailing_blank_lines_removed_by_telegram_do_not_count():
    telegram = account()
    telegram.change[messages.SendMediaRequest] = {
        "message": TEXT.rstrip(),
        "entities": [
            types.MessageEntityCustomEmoji(0, 2, 5242687246162731515),
            types.MessageEntityTextUrl(3, 4, "https://example.com"),
            types.MessageEntityBold(0, len(TEXT.rstrip().encode("utf-16-le")) // 2),
        ],
    }
    assert "RESULTADO: SIRVE" in previa.render(check(telegram))


def test_reads_nothing_but_the_test_channel():
    telegram = account()
    check(telegram)
    assert {type(call) for call in telegram.calls} == {
        channels.GetChannelsRequest, channels.GetParticipantsRequest, upload.SaveFilePartRequest,
        messages.SendMediaRequest, channels.GetMessagesRequest,
    }
    assert {r.channel.channel_id for r in telegram.of(channels.GetMessagesRequest)} == {TEST_ID}


@pytest.mark.parametrize("changes", [
    {"entities": []}, {"media": None}, {"message": "otro"}, {"from_id": types.PeerUser(1)},
])
def test_says_so_when_something_is_lost(changes):
    telegram = account()
    telegram.change[messages.SendMediaRequest] = changes
    assert "NO SIRVE" in previa.render(check(telegram))


@pytest.mark.parametrize("state, changes", [
    ({}, {}), (STATE, {"username": "publico"}), (STATE, {"title": "Otro"}), (STATE, {"chat_id": MAIN_ID}),
])
def test_nothing_is_sent_without_the_private_test_channel(state, changes):
    telegram = account()
    telegram.channels[TEST_ID] = channel(**changes)
    if "chat_id" in changes:
        telegram.channels[TEST_ID].title = "BuenCholloTech"
    with pytest.raises(UserError):
        check(telegram, state)
    assert telegram.writes == [] and telegram.of(upload.SaveFilePartRequest) == []


def test_nothing_is_sent_if_someone_joined():
    telegram = account()
    telegram.members[TEST_ID] = 2
    with pytest.raises(UserError):
        check(telegram)
    assert telegram.writes == []


@pytest.mark.parametrize("changes", [
    {"foto": None}, *({"entidades": [e for e in BODY["entidades"] if e["type"] != kind]}
                      for kind in ("custom_emoji", "text_link", "bold")),
])
def test_a_deal_without_everything_does_not_prove_enough(changes):
    wanted = previa.expected(order(**changes))
    assert not previa.works(replace(compare(wanted, wanted), sender=NO))
    whole = previa.expected(order())
    assert previa.works(replace(compare(whole, whole), sender=NO))


@pytest.mark.parametrize("raw", [b"", b"no es json", b"[]", b"{}", json.dumps({**BODY, "foto": "%"}).encode()])
def test_an_invalid_request_is_refused(raw):
    with pytest.raises(UserError, match="No se envía nada"):
        previa.read_order(raw)


def test_the_door_has_no_other_way_out():
    door = previa.TestChannel(FakeAccount(), (TEST_ID, 1))
    main = types.InputPeerChannel(MAIN_ID, 1)
    for request in (
        messages.SendMessageRequest(main, "x"), contacts.SearchRequest("x", 1),
        channels.GetAdminedPublicChannelsRequest(), channels.GetGroupsForDiscussionRequest(),
        users.GetUsersRequest([types.InputUserSelf()]),
        messages.SearchRequest(main, "", types.InputMessagesFilterPhotos(), None, None, 0, 0, 1, 0, 0, 0),
    ):
        assert not door._allows(request)
