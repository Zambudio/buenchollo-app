"""Telegram simulado: responde a las peticiones del `Gateway` sin red."""

from telethon.tl import types
from telethon.tl.functions import channels, contacts, messages, users

SOURCE_LINK = "https://t.me/+origen"
TEST_LINK = "https://t.me/+prueba"
SOURCE_ID, TEST_ID, MAIN_ID = 100, 200, 300

TEXT = "🍄 Teclado\n\n🛒 https://example.com/x\n\n🔗 Web"


def channel(chat_id, username=None, usernames=None, broadcast=True, **flags):
    return types.Channel(
        id=chat_id, title="Chat", photo=types.ChatPhotoEmpty(), date=None, access_hash=chat_id * 7,
        username=username, usernames=usernames,
        broadcast=broadcast, **flags,
    )


def photo_media(photo_id=9):
    return types.MessageMediaPhoto(photo=types.Photo(
        id=photo_id, access_hash=8, file_reference=b"ref", date=None, sizes=[], dc_id=1
    ))


def post(message_id=5, **changes):
    fields = {
        "id": message_id, "peer_id": types.PeerChannel(SOURCE_ID), "date": None, "message": TEXT,
        "media": photo_media(),
        "entities": [
            types.MessageEntityCustomEmoji(0, 2, 11), types.MessageEntityCustomEmoji(12, 2, 22),
            types.MessageEntityUrl(15, 21), types.MessageEntityTextUrl(41, 3, "https://example.com"),
            types.MessageEntityBold(0, 44),
        ],
    }
    return types.Message(**{**fields, **changes})


class FakeTelegram:
    def __init__(self, original=None, premium=True):
        self.calls = []
        self.premium = premium
        self.chats = {"origen": channel(SOURCE_ID), "prueba": channel(TEST_ID)}
        self.public = {"buenchollotech": channel(MAIN_ID, "buenchollotech")}
        self.source = {5: original or post()}
        self.sent = {}
        self.fail = {}      # tipo de petición → excepción
        self.change = {}    # tipo de petición → cambios en el mensaje que llega

    def of(self, kind):
        return [c for c in self.calls if isinstance(c, kind)]

    @property
    def writes(self):
        return self.of((messages.ForwardMessagesRequest, messages.SendMediaRequest, messages.SendMessageRequest))

    async def __call__(self, request):
        self.calls.append(request)
        if type(request) in self.fail:
            raise self.fail[type(request)]
        match request:
            case messages.CheckChatInviteRequest():
                chat = self.chats[request.hash]
                return types.ChatInviteAlready(chat) if isinstance(chat, types.Channel) else chat
            case contacts.ResolveUsernameRequest():
                chat = self.public[request.username]
                return types.contacts.ResolvedPeer(types.PeerChannel(chat.id), [chat], [])
            case users.GetUsersRequest():
                return [types.User(id=1, premium=self.premium)]
            case channels.GetMessagesRequest():
                store = self.source if request.channel.channel_id == SOURCE_ID else self.sent
                return self._found(store, request)
            case messages.GetMessagesRequest():
                return self._found(self.sent, request)
            case messages.ForwardMessagesRequest():
                original = self.source[request.id[0]]
                return self._deliver(request, request.random_id[0], original.message, original.entities, original.media)
            case messages.SendMediaRequest():
                return self._deliver(request, request.random_id, request.message, request.entities, photo_media())
            case messages.SendMessageRequest():
                return self._deliver(request, request.random_id, request.message, request.entities, None)
        raise AssertionError(f"Petición inesperada: {type(request).__name__}")

    @staticmethod
    def _found(store, request):
        wanted = request.id[0].id
        return types.messages.Messages(
            messages=[store.get(wanted) or types.MessageEmpty(wanted)], topics=[], chats=[], users=[]
        )

    def _deliver(self, request, random_id, text, entities, media):
        new_id = 900 + len(self.sent)
        changes = self.change.get(type(request), {})
        target = getattr(request, "to_peer", None) or request.peer
        if isinstance(target, types.InputPeerChannel):
            where = {"peer_id": types.PeerChannel(target.channel_id), "post": True}
        else:
            where = {"peer_id": types.PeerUser(1), "post": False}
        self.sent[new_id] = post(new_id, **{**where, "message": text, "entities": entities, "media": media, **changes})
        return types.Updates(
            updates=[types.UpdateMessageID(id=new_id, random_id=random_id)], users=[], chats=[], date=None, seq=0
        )
