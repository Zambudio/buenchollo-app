"""Cuenta simulada para el servicio: canal principal, chat de admin y canal de prueba."""

import asyncio

from telethon.tl import types
from telethon.tl.functions import channels, messages, upload

from tests.fakes import ADMIN_ID, MAIN_ID, FakeTelegram, admin_chat, main_channel, post

MAIN = f"-100{MAIN_ID}"
PHOTO = b"\xff\xd8\xff" + b"x" * 600_000
ENTITIES = [
    {"type": "custom_emoji", "offset": 0, "length": 2, "custom_emoji_id": "5242687246162731515"},
    {"type": "text_link", "offset": 3, "length": 4, "url": "https://example.com"},
    {"type": "bold", "offset": 0, "length": 9},
]


class FakeAccount(FakeTelegram):
    """También hace de cliente de Telethon."""

    def __init__(self, main=None, admin_posts=()):
        super().__init__()
        self.public = [main or main_channel()]
        self.groups = [admin_chat()]
        self.admin_posts = list(admin_posts)
        self.connected = False
        self.connections = 0
        self.connect_error = None
        self.during_send = None
        self.session = self

    def close(self):
        pass

    def is_connected(self):
        return self.connected

    async def connect(self):
        self.connections += 1
        if self.connect_error:
            raise self.connect_error
        self.connected = True

    async def disconnect(self):
        self.connected = False

    async def download_media(self, media, file):
        return PHOTO

    async def __call__(self, request):
        if self.during_send and isinstance(request, (messages.SendMediaRequest, messages.SendMessageRequest)):
            await self.during_send()
        return await super().__call__(request)

    def _answer(self, request):
        match request:
            case channels.GetAdminedPublicChannelsRequest():
                return types.messages.Chats(self.public)
            case channels.GetGroupsForDiscussionRequest():
                return types.messages.Chats(self.groups)
            case upload.SaveFilePartRequest():
                return True
            case messages.SearchRequest():
                return types.messages.Messages(messages=self.admin_posts, topics=[], chats=[], users=[])
        return super()._answer(request)

    def _deliver(self, request, random_id, text, entities, media):
        result = super()._deliver(request, random_id, text, entities, media)
        message = self.sent[result.updates[0].id]
        result.updates.append(types.UpdateNewChannelMessage(message, 1, 1))
        return result


def admin_post(message_id=5, **changes):
    return post(message_id, **{"peer_id": types.PeerChannel(ADMIN_ID), "post": False, **changes})


class Clock:
    def __init__(self):
        self.now = 1_000_000.0
        self.slept = []

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds
        await asyncio.sleep(0)
