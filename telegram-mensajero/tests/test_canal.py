import asyncio

import pytest
from telethon.tl import types
from telethon.tl.functions import account, channels, messages

from mensajero.canal import MainChannel, NotReady, to_entities, trimmed
from mensajero.gateway import Forbidden, Rejected
from tests.fakes import ADMIN_ID, MAIN_ID, admin_chat, channel, main_channel
from tests.servicio import ENTITIES, MAIN, PHOTO, FakeAccount


def run(coroutine):
    return asyncio.run(coroutine)


def ready(telegram=None):
    door = MainChannel(telegram or FakeAccount())
    run(door.check())
    return door


def test_publishes_photo_text_and_icons_in_the_main_channel():
    telegram = FakeAccount()
    door = ready(telegram)
    photo = run(door.upload(PHOTO))
    message_id, icons = run(door.publish("🍄 texto", to_entities(ENTITIES), photo, 77))
    sent = telegram.writes[0]
    assert (message_id, icons) == (900, True)
    assert sent.peer == types.InputPeerChannel(MAIN_ID, MAIN_ID * 7) and sent.random_id == 77
    assert sent.media.file.parts == 2 and not sent.silent
    assert [type(e).__name__ for e in sent.entities] == [
        "MessageEntityCustomEmoji", "MessageEntityTextUrl", "MessageEntityBold"
    ]


def test_does_not_depend_on_which_icons_or_words_the_template_uses():
    telegram = FakeAccount()
    text = "🆕 Rótulo nuevo: 10 €\n🔗 Ver oferta"
    icons = [
        {"type": "custom_emoji", "offset": start, "length": 2, "custom_emoji_id": str(number)}
        for start, number in ((0, 1), (text.index("🔗") + 1, 9_223_372_036_854_775_000))
    ]
    link = {"type": "text_link", "offset": 26, "length": 10, "url": "https://example.com/x"}
    assert run(ready(telegram).publish(text, to_entities([*icons, link]), None, 1)) == (900, True)
    sent = telegram.writes[0]
    assert sent.message == text and [e.document_id for e in sent.entities[:2]] == [1, 9_223_372_036_854_775_000]


def test_notices_when_telegram_drops_the_icons():
    telegram = FakeAccount()
    telegram.change[messages.SendMessageRequest] = {"entities": []}
    assert run(ready(telegram).publish("🍄 texto", to_entities(ENTITIES), None, 1)) == (900, False)


@pytest.mark.parametrize("main", [
    channel(MAIN_ID, title="BuenCholloTech", username="otro"),
    channel(MAIN_ID, title="BuenCholloTech", username="buenchollotech", broadcast=False, megagroup=True),
    channel(MAIN_ID, title="BuenCholloTech", username="buenchollotech", creator=False),
    channel(MAIN_ID, title="BuenCholloTech", username="buenchollotech", signatures=True),
])
def test_not_ready_without_the_exact_channel(main):
    door = MainChannel(FakeAccount(main))
    with pytest.raises(NotReady):
        run(door.check())
    with pytest.raises(Forbidden):
        run(door.publish("x", [], None, 1))


def test_an_editor_with_permission_can_post():
    rights = types.ChatAdminRights(post_messages=True)
    ready(FakeAccount(channel(MAIN_ID, username="BuenCholloTech", creator=False, admin_rights=rights)))


def test_not_ready_without_premium():
    telegram = FakeAccount()
    telegram.premium = False
    with pytest.raises(NotReady):
        run(MainChannel(telegram).check())


def test_only_accepts_the_channel_the_api_knows():
    door = ready()
    assert door.is_same(MAIN) and door.is_same("@BuenCholloTech")
    assert not door.is_same(f"-100{ADMIN_ID}") and not door.is_same("") and not MainChannel(None).is_same("-100None")


def test_everything_else_is_forbidden():
    telegram = FakeAccount()
    door = ready(telegram)
    before = len(telegram.calls)
    admin = types.InputPeerChannel(ADMIN_ID, 1)
    main = types.InputPeerChannel(MAIN_ID, MAIN_ID * 7)
    for request in (
        messages.SendMessageRequest(admin, "x"),
        messages.SendMessageRequest(types.InputPeerSelf(), "x"),
        messages.SendMediaRequest(admin, types.InputMediaUploadedPhoto(None), "x"),
        messages.SendMediaRequest(main, types.InputMediaPhoto(None), "x"),
        messages.GetHistoryRequest(admin, 0, None, 0, 50, 0, 0, 0),
        messages.GetHistoryRequest(types.InputPeerSelf(), 0, None, 0, 50, 0, 0, 0),
        messages.GetHistoryRequest(main, 0, None, 0, 51, 0, 0, 0),
        messages.GetHistoryRequest(main, 9, None, 0, 50, 0, 0, 0),
        messages.SearchRequest(main, "", types.InputMessagesFilterEmpty(), None, None, 0, 0, 50, 0, 0, 0),
        messages.GetDialogsRequest(None, 0, types.InputPeerEmpty(), 1, 0),
        messages.ForwardMessagesRequest(main, [1], main),
        channels.DeleteMessagesRequest(types.InputChannel(MAIN_ID, 1), [1]),
        channels.GetGroupsForDiscussionRequest(),
        account.GetAuthorizationsRequest(),
    ):
        with pytest.raises(Forbidden):
            run(door._write(request))
        with pytest.raises(Forbidden):
            run(door._call(request))
    assert len(telegram.calls) == before


@pytest.mark.parametrize("photo", [b"RIFFxxxxWEBP", b"\xff\xd8\xff" + b"x" * (10 * 1024 * 1024)], ids=["webp", "grande"])
def test_rejects_photos_telegram_would_not_take(photo):
    with pytest.raises(Rejected):
        run(ready().upload(photo))


@pytest.mark.parametrize("entity", [{}, {"type": "raro", "offset": 0, "length": 1}, "x", {"type": "bold"}])
def test_unknown_formatting_is_rejected_before_sending(entity):
    with pytest.raises(Rejected):
        to_entities([entity])


def test_admin_chat_is_never_the_main_channel():
    with pytest.raises(NotReady):
        run(MainChannel(FakeAccount(admin_chat())).check())
    assert main_channel().username == "buenchollotech"


def test_bold_over_trailing_blank_lines_is_kept():
    """La plantilla acaba en líneas en blanco, dentro de la negrita."""
    telegram = FakeAccount(main_channel())
    text = "🍄 texto\n\n"
    bold = {"type": "bold", "offset": 0, "length": 10}
    message_id, icons = run(ready(telegram).publish(text, to_entities([ENTITIES[0], bold]), None, 1))
    sent = telegram.sent[message_id]
    assert icons and sent.message == "🍄 texto"
    assert [(e.offset, e.length) for e in sent.entities] == [(0, 2), (0, 8)]


def test_trimming_moves_every_entity_with_its_text():
    """Por los dos extremos y en unidades UTF-16; lo que solo cubría espacios desaparece."""
    bold, icon = types.MessageEntityBold, types.MessageEntityCustomEmoji
    text, entities = trimmed("\n 🍄 a\n\n🛒 b \n\n", [
        bold(0, 16), icon(2, 2, 1), icon(8, 2, 2), bold(0, 2), bold(13, 3), types.MessageEntityTextUrl(11, 1, "https://x"),
    ])
    assert text == "🍄 a\n\n🛒 b"
    assert [(type(e), e.offset, e.length) for e in entities] == [
        (bold, 0, 10), (icon, 0, 2), (icon, 6, 2), (types.MessageEntityTextUrl, 9, 1),
    ]
