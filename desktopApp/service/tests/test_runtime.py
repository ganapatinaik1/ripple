import base64
import unittest
from unittest.mock import AsyncMock

from test_service import CONFIG, PC, REQUEST, Fixtures

from ripple_service.jobs import Service
from ripple_service.runtime import Endpoint
from ripple_service.wire import Kind, decode, hello


class TestSecurity(Fixtures):
    def __init__(self):
        self.links = set()

    def link_commands(self, event):
        return []

    def authenticate(self, endpoint, frame):
        self.links.add(endpoint)
        return []

    def verified(self, endpoint):
        return endpoint in self.links

    def disconnected(self, endpoint):
        self.links.discard(endpoint)


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = 100
        self.s = Service(":memory:", CONFIG, AsyncMock(), lambda: self.now)
        self.addCleanup(self.s.db.close)
        self.handler = Endpoint(self.s, PC, TestSecurity())
        await self.event("connected")

    async def event(self, kind, **data):
        return await self.handler({"type": kind, "endpoint": "E", **data})

    async def test_pre_auth_rejection(self):
        result = await self.event("received", raw=REQUEST.encode(100))
        self.assertEqual(result[0]["type"], "disconnect")
        self.assertEqual(self.s.waiting(), 0)

    async def test_retry_budget(self):
        await self.event("received", raw=hello(REQUEST.source).encode(100))
        (ack,) = await self.event("received", raw=REQUEST.encode(100))
        self.assertEqual(decode(base64.b64decode(ack["packet"]), 100).kind, Kind.ACK)
        await self.event("written", attempt=ack["attempt"])
        with self.s.db:
            self.s.finish(1, "reply", True)
        (first,) = await self.event("tick")
        (retry,) = await self.event("failed", attempt=first["attempt"])
        self.assertNotEqual(first["attempt"], retry["attempt"])
        for delay in (15, 30, 60):
            self.assertEqual(await self.event("written", attempt=retry["attempt"]), [])
            self.now += delay - 1
            self.assertEqual(await self.event("tick"), [])
            self.now += 1
            (retry,) = await self.event("tick")
        await self.event("written", attempt=retry["attempt"])
        self.now = 699
        self.assertEqual(await self.event("tick"), [])
        self.assertEqual(self.s.rows("SELECT sends FROM outbox").fetchone()[0], 4)
        self.now = 700
        self.assertEqual(await self.event("tick"), [])
        self.assertEqual(self.s.rows("SELECT count(*) FROM outbox").fetchone()[0], 0)

    async def test_restart_requires_verification(self):
        await self.event("received", raw=hello(REQUEST.source).encode(100))
        await self.event("received", raw=REQUEST.encode(100))
        await self.event("stopped")
        self.assertEqual(await self.event("tick"), [])
        (control,) = await self.event("connected")
        self.assertEqual(
            decode(base64.b64decode(control["packet"]), 100).kind, Kind.HELLO
        )
        self.assertEqual(await self.event("tick"), [])
        (ack,) = await self.event("received", raw=hello(REQUEST.source).encode(100))
        self.assertEqual(decode(base64.b64decode(ack["packet"]), 100).kind, Kind.ACK)
