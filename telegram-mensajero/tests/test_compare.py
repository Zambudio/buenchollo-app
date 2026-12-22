from telethon.tl import types

import pytest

from mensajero.compare import ABSENT, NO, PARTIAL, UNKNOWN, YES, compare
from tests.fakes import TEST_ID, photo_media, post


def arrived(**changes):
    """El mensaje tal y como queda en el canal de prueba."""
    return post(900, **{"peer_id": types.PeerChannel(TEST_ID), "post": True, **changes})


def test_identical_message_is_usable():
    report = compare(post(), arrived())
    assert (report.text, report.custom_emoji, report.formatting, report.links, report.photo) == (YES,) * 5
    assert report.buttons == ABSENT and report.sender == NO and report.usable


def test_lost_custom_emoji():
    kept = [e for e in post().entities if not isinstance(e, types.MessageEntityCustomEmoji)]
    report = compare(post(), arrived(entities=kept))
    assert report.custom_emoji == NO and report.formatting == YES and not report.usable


def test_one_of_two_custom_emoji():
    report = compare(post(), arrived(entities=post().entities[1:]))
    assert report.custom_emoji == f"{PARTIAL} (1 de 2)" and not report.usable


def test_replaced_custom_emoji_does_not_count():
    changed = [types.MessageEntityCustomEmoji(0, 2, 99), *post().entities[1:]]
    assert compare(post(), arrived(entities=changed)).custom_emoji == f"{PARTIAL} (1 de 2)"


def test_split_bold_is_the_same_format():
    split = [*post().entities[:-1], types.MessageEntityBold(0, 20), types.MessageEntityBold(20, 24)]
    assert compare(post(), arrived(entities=split)).formatting == YES


def test_missing_format_links_photo_and_text():
    report = compare(post(), arrived(entities=None, media=None, message="otro"))
    assert (report.text, report.formatting, report.links, report.photo) == (NO, NO, NO, NO)


def test_another_photo_id_is_still_a_photo():
    assert compare(post(), arrived(media=photo_media(77))).photo == YES


def _markup(url):
    button = types.KeyboardInlineButton("Ver", types.InlineButtonTypeUrl(url))
    return types.ReplyInlineMarkup([types.KeyboardInlineButtonRow([button])])


def test_buttons_are_reported_but_do_not_decide():
    original = post(reply_markup=_markup("https://example.com"))
    assert compare(original, arrived()).buttons == NO and compare(original, arrived()).usable
    assert compare(original, arrived(reply_markup=_markup("https://example.com"))).buttons == YES
    assert compare(original, arrived(reply_markup=_markup("https://example.org"))).buttons == NO


USER, OTHER, SELF = types.PeerUser(1), types.PeerChannel(1), types.PeerChannel(TEST_ID)


@pytest.mark.parametrize("changes", [
    {"fwd_from": types.MessageFwdHeader(None, from_id=OTHER)},
    {"fwd_from": types.MessageFwdHeader(None, from_name="Nombre")},
    {"fwd_from": types.MessageFwdHeader(None, post_author="Firma")},
    {"fwd_from": types.MessageFwdHeader(None, saved_from_name="Nombre")},
    {"post_author": "Firma"},
    {"from_id": USER},
    {"from_id": OTHER},
    {"via_bot_id": 3},
    {"via_business_bot_id": 3},
    {"guestchat_via_from": USER},
])
def test_visible_sender(changes):
    report = compare(post(), arrived(**changes))
    assert report.sender == YES and not report.usable


@pytest.mark.parametrize("changes", [
    # Cabecera de reenvío sin nombre: no se sabe qué enseña la aplicación.
    {"fwd_from": types.MessageFwdHeader(None)},
    {"fwd_from": types.MessageFwdHeader(None, saved_from_peer=OTHER, saved_from_msg_id=5)},
    # Fuera de un canal, quien escribe siempre es el autor.
    {"post": False},
    {"post": False, "peer_id": USER},
])
def test_doubtful_sender_is_never_a_no(changes):
    report = compare(post(), arrived(**changes))
    assert report.sender == UNKNOWN and report.content_kept and not report.usable


def test_the_channel_itself_is_not_a_sender():
    assert compare(post(), arrived(from_id=SELF)).sender == NO
