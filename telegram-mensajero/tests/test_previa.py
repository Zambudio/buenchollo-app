import asyncio
from dataclasses import replace

import pytest
from telethon.tl import types
from telethon.tl.functions import channels, messages

from mensajero import previa
from mensajero.compare import NO, compare
from mensajero.gateway import Forbidden
from mensajero.terminal import UserError
from tests.fakes import ADMIN_ID, MAIN_ID, OWNER_NAME, TEST_ID, TEXT, channel, post
from tests.servicio import FakeAccount, admin_post

ADMIN = f"-100{ADMIN_ID}"
STATE = {"channel": [TEST_ID, TEST_ID * 7]}


def account(posts=None):
    telegram = FakeAccount(admin_posts=[admin_post()] if posts is None else posts)
    telegram.channels[TEST_ID] = channel()
    return telegram


def check(telegram, state=STATE, admin=ADMIN):
    return asyncio.run(previa.run(telegram, state, admin))


def test_copies_the_last_deal_only_to_the_test_channel():
    telegram = account([admin_post(9, entities=[]), admin_post(8, media=None), admin_post(7), admin_post(6)])
    report = check(telegram)
    assert report.usable and report.photo == "sí" and report.links == "sí"
    assert [w.peer.channel_id for w in telegram.writes] == [TEST_ID]
    assert isinstance(telegram.writes[0].media, types.InputMediaUploadedPhoto) and telegram.writes[0].silent
    text = previa.render(report)
    assert "RESULTADO: SIRVE" in text
    assert TEXT not in text and OWNER_NAME not in text


def test_reads_only_the_admin_chat():
    telegram = account()
    check(telegram)
    assert [r.peer.channel_id for r in telegram.of(messages.SearchRequest)] == [ADMIN_ID]
    assert {r.channel.channel_id for r in telegram.of(channels.GetMessagesRequest)} == {TEST_ID}


def test_says_so_when_the_icons_are_lost():
    telegram = account()
    telegram.change[messages.SendMediaRequest] = {"entities": []}
    assert "NO SIRVE" in previa.render(check(telegram))


@pytest.mark.parametrize("state, changes", [
    ({}, {}), (STATE, {"username": "publico"}), (STATE, {"title": "Otro"}), (STATE, {"id": MAIN_ID, "title": "Otro"}),
])
def test_nothing_is_read_or_sent_without_the_private_test_channel(state, changes):
    telegram = account()
    telegram.channels[TEST_ID] = channel(**{"chat_id": TEST_ID, **{k: v for k, v in changes.items() if k != "id"}})
    with pytest.raises(UserError):
        check(telegram, state)
    assert telegram.writes == [] and telegram.of(messages.SearchRequest) == []


def test_nothing_is_sent_if_someone_joined():
    telegram = account()
    telegram.members[TEST_ID] = 2
    with pytest.raises(UserError):
        check(telegram)
    assert telegram.writes == []


@pytest.mark.parametrize("admin", ["", "-100999"])
def test_unknown_admin_chat(admin):
    telegram = account()
    with pytest.raises(UserError):
        check(telegram, admin=admin)
    assert telegram.writes == [] and telegram.of(messages.SearchRequest) == []


@pytest.mark.parametrize("changes", [
    {"media": None}, {"entities": [types.MessageEntityCustomEmoji(0, 2, 11), types.MessageEntityBold(0, 9)]},
    {"entities": [types.MessageEntityCustomEmoji(0, 2, 11), types.MessageEntityUrl(15, 21)]},
])
def test_a_post_without_everything_does_not_prove_enough(changes):
    text = post(**changes)
    report = replace(compare(text, text), sender=NO)
    assert not previa.works(report)


def test_admin_without_icons():
    with pytest.raises(UserError, match="iconos"):
        check(account([admin_post(entities=[])]))


def test_the_admin_door_cannot_write():
    door = previa.AdminChat(FakeAccount(), ADMIN)
    asyncio.run(door._find())
    for request in (
        messages.SendMessageRequest(door._peer, "x"),
        messages.SearchRequest(types.InputPeerSelf(), "", types.InputMessagesFilterPhotos(), None, None, 0, 0, 1, 0, 0, 0),
    ):
        with pytest.raises(Forbidden):
            asyncio.run(door._call(request))
