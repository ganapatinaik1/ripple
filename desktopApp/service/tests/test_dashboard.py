import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from ripple_service.ai import AI
from ripple_service.dashboard import Dashboard, Verification
from ripple_service.jobs import Service


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        config = {
            "workers": 1,
            "waiting": 20,
            "per_sender": 2,
            "node_id": "01" * 16,
            "model": "local",
        }
        ai = AI(config)
        await ai.client.aclose()

        def respond(request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "local:latest"}]})
            return httpx.Response(200, json={"message": {"content": "local answer"}})

        ai.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        self.addAsyncCleanup(ai.client.aclose)
        service = Service(":memory:", config, ai)
        self.addCleanup(service.db.close)
        self.app = Dashboard(service, Path(__file__))

    async def test_preview_loads_dashboard_styles_and_playback(self):
        from tests.preview import Preview

        preview = Preview(self.app.service, Path(__file__))
        async with preview.run_test(size=(100, 28)) as pilot:
            await pilot.pause()
            self.assertEqual(preview.helper_state, "Simulated")
            self.assertEqual(preview.table.row_count, 3)
            self.assertEqual(preview.entry.region.bottom, 27)

    async def test_ask_and_clear(self):
        app = self.app
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            self.assertEqual(app.model_state, "Ready")
            self.assertTrue(app.entry.has_focus)
            app.entry.value = "private question"
            await pilot.press("enter")
            await pilot.pause(0.15)
            self.assertIn("local answer", str(app.reply.content))
            self.assertNotIn("private question", str(app.events.lines))
            self.assertEqual(app.completed, 1)
            await pilot.press("f4")
            self.assertFalse(app.reply.content)
            await pilot.resize_terminal(110, 30)
            self.assertEqual(app.entry.region.bottom, 29)

    async def test_pair_trial(self):
        app = self.app
        answers = []

        async def helper(command, handler, *, on_start):
            on_start()

            async def emit(kind, **extra):
                return await handler(
                    {"type": kind, "endpoint": "hidden-endpoint", **extra}
                )

            await emit("found")
            answers.extend(await emit("initiated", token="0341"))
            await emit("connected")
            await emit("written", bytes=97)
            await emit("received", raw=b"RIPPLE-F13-PHONE")
            await emit("lost")
            await emit("initiated", token="8542")

        with patch("ripple_service.dashboard.supervise", helper):
            async with app.run_test() as pilot:
                await pilot.press("f2")
                await pilot.pause()
                self.assertIsInstance(app.screen, Verification)
                await pilot.press("0", "3", "4", "1", "enter")
                await pilot.pause()
                self.assertEqual(answers[0]["type"], "accept")
                self.assertEqual(app.table.get_row_at(0), ["P01", "Verify", "16", "97"])
                await pilot.press("escape")
                await pilot.pause()
                self.assertEqual(app.table.get_row_at(0)[1], "Rejected")
                lines = "".join(line.text for line in app.events.lines)
                self.assertNotIn("hidden-endpoint", lines)
                self.assertNotIn("0341", lines)
                self.assertIn("RX matched", lines)
                self.assertEqual(app.service.waiting(), 0)

    async def test_missing_helper(self):
        app = self.app
        app.helper = Path("missing-helper.exe")
        async with app.run_test() as pilot:
            await pilot.press("f2")
            self.assertIsNone(app.trial_worker)
            self.assertIn("build.ps1", "".join(line.text for line in app.events.lines))
