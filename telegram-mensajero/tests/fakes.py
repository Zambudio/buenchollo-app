"""Telegram simulado: responde a las peticiones del `Gateway` sin red."""

from telethon.tl import types
from telethon.tl.functions import channels, contacts, messages, users

from mensajero.gateway import CHANNEL_TITLE

TEST_ID, ADMIN_ID, MAIN_ID = 200200200, 100100100, 300300300
OWNER_ID, OWNER_NAME, OWNER_PHONE = 700700700, "Nombre Apellido", "34000000000"

TEXT = "🍄 Teclado\n\n🛒 https://example.com/x\n\n🔗 Web"


def channel(chat_id=TEST_ID, **changes):
    fields = {
        "id": chat_id, "title": CHANNEL_TITLE, "photo": types.ChatPhotoEmpty(), "date": None,
        "access_hash": chat_id * 7, "broadcast": True, "creator": True,
    }
    return types.Channel(**{**fields, **changes})


def admin_chat():
    return channel(ADMIN_ID, title="Admin", broadcast=False, megagroup=True)


def main_channel():
    return channel(MAIN_ID, title="BuenCholloTech", username="buenchollotech")


def photo_media(photo_id=9):
    return types.MessageMediaPhoto(photo=types.Photo(
        id=photo_id, access_hash=8, file_reference=b"ref", date=None, sizes=[], dc_id=1
    ))


def post(message_id=5, **changes):
    fields = {
        "id": message_id, "peer_id": types.PeerChannel(TEST_ID), "date": None, "message": TEXT, "post": True,
        "media": photo_media(),
        "entities": [
            types.MessageEntityCustomEmoji(0, 2, 11), types.MessageEntityCustomEmoji(12, 2, 22),
            types.MessageEntityUrl(15, 21), types.MessageEntityTextUrl(41, 3, "https://example.com"),
            types.MessageEntityBold(0, 44),
        ],
    }
    return types.Message(**{**fields, **changes})


class FakeTelegram:
    def __init__(self, premium=True):
        self.calls = []
        self.premium = premium
        self.channels = {}  # los que existen en la cuenta
        self.members = {}   # canal → miembros, si no está solo el dueño
        self.next_channel = TEST_ID
        self.sent = {}
        self.fail = {}      # tipo de petición → excepción (antes de hacer nada)
        self.lose = set()   # tipo de petición → la hace, pero la respuesta se pierde
        self.change = {}    # tipo de petición → cambios en el mensaje que llega
        self.mime = "application/x-tgsticker"

    def of(self, kind):
        return [c for c in self.calls if isinstance(c, kind)]

    @property
    def writes(self):
        return self.of((messages.ForwardMessagesRequest, messages.SendMediaRequest, messages.SendMessageRequest))

    async def __call__(self, request):
        self.calls.append(request)
        if type(request) in self.fail:
            raise self.fail[type(request)]
        answer = self._answer(request)
        if type(request) in self.lose:
            raise ConnectionError
        return answer

    def _answer(self, request):
        match request:
            case users.GetUsersRequest():
                return [types.User(
                    id=OWNER_ID, premium=self.premium, first_name=OWNER_NAME, phone=OWNER_PHONE, username="usuario_x",
                )]
            case messages.GetCustomEmojiDocumentsRequest():
                return [types.Document(i, 1, b"", None, self.mime, 1, 1, []) for i in request.document_id]
            case channels.CreateChannelRequest():
                chat = channel(self.next_channel, title=request.title)
                self.channels[chat.id] = chat
                self.next_channel += 1
                return types.Updates(updates=[], users=[], chats=[chat], date=None, seq=0)
            case contacts.SearchRequest():
                found = list(self.channels.values())
                return types.contacts.Found(my_results=[], results=[], chats=found, users=[])
            case channels.GetChannelsRequest():
                chat = self.channels.get(request.id[0].channel_id)
                gone = types.ChannelForbidden(request.id[0].channel_id, 1, "x")
                return types.messages.Chats([chat or gone])
            case channels.GetParticipantsRequest():
                count = self.members.get(request.channel.channel_id, 1)
                people = [types.ChannelParticipant(OWNER_ID + n, None) for n in range(min(count, request.limit))]
                return types.channels.ChannelParticipants(count, people, [], [])
            case channels.GetMessagesRequest():
                wanted = request.id[0].id
                return types.messages.Messages(
                    messages=[self.sent.get(wanted) or types.MessageEmpty(wanted, None)], topics=[], chats=[], users=[]
                )
            case messages.ForwardMessagesRequest():
                original = self.sent[request.id[0]]
                return self._deliver(request, request.random_id[0], original.message, original.entities, original.media)
            case messages.SendMediaRequest():
                return self._deliver(request, request.random_id, request.message, request.entities, photo_media())
            case messages.SendMessageRequest():
                return self._deliver(request, request.random_id, request.message, request.entities, None)
        raise AssertionError(f"Petición inesperada: {type(request).__name__}")

    def _deliver(self, request, random_id, text, entities, media):
        # Como Telegram: quita los espacios del final y, con ellos, el formato que no cabe.
        text = text.rstrip()
        entities = [e for e in entities or [] if e.offset + e.length <= len(text.encode("utf-16-le")) // 2]
        new_id = 900 + len(self.sent)
        target = getattr(request, "to_peer", None) or request.peer
        self.sent[new_id] = post(new_id, **{
            "peer_id": types.PeerChannel(target.channel_id), "message": text, "entities": entities, "media": media,
            **self.change.get(type(request), {}),
        })
        return types.Updates(
            updates=[types.UpdateMessageID(id=new_id, random_id=random_id)], users=[], chats=[], date=None, seq=0
        )
