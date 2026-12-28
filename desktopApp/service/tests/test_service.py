import asyncio
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock

import httpx

from ripple_service.ai import AI, FAILURE, OFFLINE, prompt
from ripple_service.delivery import Delivery
from ripple_service.helper import send, supervise
from ripple_service.jobs import BUSY, Service, format_reply
from ripple_service.session import Session
from ripple_service.wire import Frame, Kind, decode, hello

PC = b"p" * 16
PHONE = b"a" * 16
OTHER = b"b" * 16
MID = b"m" * 16
REQUEST = Frame(Kind.DATA, b"hello", PHONE, PC, MID, b"t" * 16, 100, 700)
CONFIG = {
    "waiting": 20,
    "workers": 1,
    "per_sender": 2,
    "providers": ["ddgs", "searxng"],
    "model": "test",
    "searxng": "",
}


class Fixtures:
    """Test-only plaintext adapter."""

    def verified_question(self, frame):
        if frame.payload == b"invalid":
            raise ValueError
        return frame.payload.decode()

    def receipt(self, request, created):
        return b"fixture"

    def seal_reply(self, peer, mid, created, expires, text):
        return text.encode()

    def verified_receipt(self, frame):
        return frame.payload == b"fixture"


class WireTests(unittest.TestCase):
    def test_fixed_frames(self):
        self.assertEqual(
            decode(bytes.fromhex("00000006010301020304"), 100),
            Frame(Kind.PING, b"\1\2\3\4"),
        )
        raw = (
            bytes.fromhex("000000500106")
            + PHONE
            + PC
            + MID
            + b"t" * 16
            + bytes.fromhex("00000064000002bc03")
            + b"hello"
        )
        self.assertEqual(REQUEST.encode(100), raw)
        self.assertEqual(decode(raw, 100), REQUEST)
        self.assertEqual(len(hello(PC).encode(100)), 39)
        self.assertEqual(len(replace(REQUEST, payload=bytes(8117)).encode(100)), 8196)
        for f in [
            replace(REQUEST, payload=bytes(8118)),
            replace(REQUEST, payload=b""),
            replace(REQUEST, hops=4),
            replace(REQUEST, expires=701),
            Frame(Kind.PONG, b"bad"),
            Frame(Kind.LEAVE, b"x"),
        ]:
            with self.assertRaises(ValueError):
                f.encode(100)
        for data in [
            raw[:-1],
            raw + b"x",
            raw[:4] + b"\2" + raw[5:],
            raw[:5] + b"\xff" + raw[6:],
        ]:
            with self.assertRaises(ValueError):
                decode(data, 100)
        for now in (39, 700):
            with self.assertRaises(ValueError):
                decode(raw, now)

    def test_session(self):
        a, b = bytes(32), b"x" * 32
        tx = Session(a, b)
        rx = Session(b, a)
        packets = [tx.seal(b"hello", b"aad") for _ in range(70)]
        self.assertEqual(packets[1][:8], b"\1" + bytes(7))
        with self.assertRaises(ValueError):
            rx.open(packets[69], b"wrong")
        for n in (0, 69, 67):
            self.assertEqual(rx.open(packets[n], b"aad"), b"hello")
        for n in (67, 1):
            with self.assertRaises(ValueError):
                rx.open(packets[n], b"aad")
        tx.sent = 2**32
        with self.assertRaises(ValueError):
            tx.seal(b"", b"")

    def test_prompt_and_cut(self):
        messages = prompt("q", [(str(i), "a") for i in range(9)], [])
        self.assertEqual(messages[1]["content"], "3")
        self.assertEqual(len(prompt("q", [("long" * 1000, "a")], [])), 2)
        text = format_reply("🔥" * 60, "🔥" * 2000)
        self.assertLessEqual(len(text.encode()), 3500)
        self.assertGreater(len(text.encode()), 3496)
        self.assertTrue(format_reply("/web abc", OFFLINE + "ok").startswith(OFFLINE))


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = 100
        self.ai = AI(CONFIG)
        self.addAsyncCleanup(self.ai.client.aclose)
        self.ai.chat = AsyncMock(return_value="world")
        self.start()
        self.addCleanup(lambda: self.s.db.close())

    def start(self):
        self.s = Service(Path(self.tmp.name) / "db", CONFIG, self.ai, lambda: self.now)
        self.d = Delivery(self.s, PC, Fixtures())

    async def drain_jobs(self):
        worker = asyncio.create_task(self.s.worker())
        try:
            await asyncio.wait_for(self.s.queue.join(), 2)
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)

    async def test_recovery_and_receipts(self):
        self.d.receive(REQUEST.encode(100))
        self.d.receive(replace(REQUEST, attempt=OTHER).encode(100))
        self.assertEqual(self.s.waiting(), 1)
        (ack,) = list(self.d.dispatch(["B"]))
        f = decode(ack[2], 100)
        self.assertEqual(
            (f.kind, f.message, f.destination, f.expires), (Kind.ACK, MID, PHONE, 700)
        )
        self.d.written(ack[0])
        with self.s.db:
            self.s.rows("UPDATE jobs SET state='running'")
        self.s.db.close()
        self.start()
        await self.drain_jobs()
        self.assertEqual(self.ai.chat.await_count, 1)
        self.assertEqual(list(self.d.dispatch([])), [])
        self.s.db.close()
        self.start()
        self.now = 800
        a, b = list(self.d.dispatch(["C", "D"]))
        self.assertEqual(a[2], b[2])
        self.d.written(a[0])
        self.d.written(b[0])
        reply = decode(a[2], 800)
        self.assertEqual(reply.payload, b"Re: hello\nworld")
        self.assertNotEqual(reply.message, MID)
        self.assertEqual(self.s.rows("SELECT sends FROM outbox").fetchone()[0], 1)
        self.now += 15
        (retry,) = list(self.d.dispatch(["C"]))
        self.assertNotEqual(retry[0], a[0])
        self.assertEqual(decode(retry[2], self.now).message, reply.message)
        receipt = replace(
            reply, kind=Kind.ACK, source=PHONE, destination=PC, payload=b"fixture"
        )
        for bad in (replace(receipt, source=OTHER), replace(receipt, payload=b"wrong")):
            self.d.receive(bad.encode(self.now))
            self.assertEqual(
                self.s.rows("SELECT count(*) FROM outbox").fetchone()[0], 1
            )
        self.d.receive(receipt.encode(self.now))
        self.assertEqual(self.s.rows("SELECT count(*) FROM outbox").fetchone()[0], 0)

    async def test_limits(self):
        for i in range(20):
            self.s.accept(bytes([i]) * 16, MID, "test")
        self.s.accept(PHONE, MID, "overflow")
        self.assertEqual(self.s.waiting(), 20)
        self.assertEqual(
            self.s.rows("SELECT answer FROM jobs WHERE sender=?", PHONE).fetchone()[0],
            BUSY,
        )
        self.now += 86400
        self.s.cleanup()
        self.assertEqual(self.s.waiting(), 0)
        for i in range(3):
            self.s.accept(PHONE, bytes([i]) * 16, "test")
        self.assertEqual(self.s.waiting(), 2)

    async def test_reset_and_status(self):
        self.s.accept(PHONE, MID, "first")
        self.s.accept(PHONE, OTHER, "/reset")
        self.s.accept(OTHER, MID, "private")
        self.s.accept(OTHER, PHONE, "/status")
        await self.drain_jobs()
        self.assertEqual(self.ai.chat.await_count, 2)
        self.s.accept(PHONE, PC, "followup")
        await self.drain_jobs()
        self.assertEqual(len(self.ai.chat.await_args.args[0]), 2)

    async def test_search(self):
        self.ai.fetch = AsyncMock(side_effect=[TimeoutError(), [{"title": "test"}]])
        self.assertEqual(await self.ai.answer("/web question", []), "world")
        await self.ai.answer("/web question", [])
        self.assertEqual(self.ai.fetch.await_count, 2)
        self.ai.fetch = AsyncMock(return_value=[])
        self.assertEqual(await self.ai.answer("/web other", []), OFFLINE + "world")
        self.ai.chat.side_effect = TimeoutError()
        self.assertEqual(await self.ai.answer("offline", []), FAILURE)

    async def test_rejected(self):
        self.d.receive(replace(REQUEST, destination=OTHER).encode(100))
        with self.assertRaises(ValueError):
            self.d.receive(replace(REQUEST, payload=b"invalid").encode(100))
        self.assertEqual(self.s.waiting(), 0)
        self.assertEqual(list(self.d.dispatch(["B"])), [])

    async def test_helper_process(self):
        import json

        msg = send("phone", REQUEST.encode(100), MID)
        msg["type"] = "received"
        program = """import sys,json
print('bad json')
print(sys.argv[1],flush=True)
for i in range(2):
    event=json.loads(input())
    event['type']='written'
    print(json.dumps(event),flush=True)
"""
        received = []

        class Finished(Exception):
            pass

        async def handler(event):
            if event["type"] == "received":
                self.d.receive(event["raw"])
            if event["type"] == "written":
                self.d.written(bytes.fromhex(event["attempt"]))
                if len(received) == 2:
                    raise Finished
                await self.drain_jobs()
            outgoing = list(self.d.dispatch(["phone"]))
            received.extend(decode(raw, 100).kind for _, _, raw in outgoing)
            return [send(link, raw, attempt) for attempt, link, raw in outgoing]

        with self.assertRaises(Finished):
            await asyncio.wait_for(
                supervise([sys.executable, "-c", program, json.dumps(msg)], handler), 5
            )
        self.assertEqual(received, [Kind.ACK, Kind.DATA])


class ModelTests(unittest.IsolatedAsyncioTestCase):
    async def test_http(self):
        import json

        ai = AI(CONFIG)
        await ai.client.aclose()

        def respond(req):
            self.assertEqual(req.url.path, "/api/chat")
            data = json.loads(req.content)
            self.assertFalse(data["stream"] or data["think"])
            self.assertEqual(data["options"], {"num_ctx": 4096, "num_predict": 400})
            return httpx.Response(200, json={"message": {"content": "ok"}})

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(respond)
        ) as ai.client:
            self.assertEqual(await ai.chat([]), "ok")
