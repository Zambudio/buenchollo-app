from telethon.tl import types

from mensajero.compare import ABSENT, NO, PARTIAL, YES, compare
from tests.fakes import photo_media, post


def test_identical_message_is_usable():
    report = compare(post(), post(900))
    assert (report.text, report.custom_emoji, report.formatting, report.links, report.photo) == (YES,) * 5
    assert report.buttons == ABSENT and not report.shows_sender and report.usable


def test_lost_custom_emoji():
    kept = [e for e in post().entities if not isinstance(e, types.MessageEntityCustomEmoji)]
    report = compare(post(), post(entities=kept))
    assert report.custom_emoji == NO and report.formatting == YES and not report.usable


def test_one_of_two_custom_emoji():
    report = compare(post(), post(entities=post().entities[1:]))
    assert report.custom_emoji == f"{PARTIAL} (1 de 2)" and not report.usable


def test_replaced_custom_emoji_does_not_count():
    changed = [types.MessageEntityCustomEmoji(0, 2, 99), *post().entities[1:]]
    assert compare(post(), post(entities=changed)).custom_emoji == f"{PARTIAL} (1 de 2)"


def test_split_bold_is_the_same_format():
    split = [*post().entities[:-1], types.MessageEntityBold(0, 20), types.MessageEntityBold(20, 24)]
    assert compare(post(), post(entities=split)).formatting == YES


def test_missing_format_links_photo_and_text():
    report = compare(post(), post(entities=None, media=None, message="otro"))
    assert (report.text, report.formatting, report.links, report.photo) == (NO, NO, NO, NO)


def test_another_photo_id_is_still_a_photo():
    assert compare(post(), post(media=photo_media(77))).photo == YES


def _markup(url):
    button = types.KeyboardInlineButton("Ver", types.InlineButtonTypeUrl(url))
    return types.ReplyInlineMarkup([types.KeyboardInlineButtonRow([button])])


def test_buttons_are_reported_but_do_not_decide():
    original = post(reply_markup=_markup("https://example.com"))
    assert compare(original, post()).buttons == NO and compare(original, post()).usable
    assert compare(original, original).buttons == YES
    assert compare(original, post(reply_markup=_markup("https://example.org"))).buttons == NO


def test_sender():
    peer = types.PeerChannel(1)
    for changes in (
        {"fwd_from": types.MessageFwdHeader(None, from_id=peer)},
        {"fwd_from": types.MessageFwdHeader(None, from_name="Nombre")},
        {"post_author": "Firma"},
        {"via_bot_id": 3},
    ):
        report = compare(post(), post(**changes))
        assert report.shows_sender and not report.usable
    saved = types.MessageFwdHeader(None, saved_from_peer=peer, saved_from_msg_id=5)
    assert not compare(post(), post(fwd_from=saved)).shows_sender
