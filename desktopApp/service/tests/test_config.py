import base64
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from ripple_service.ai import AI, prompt
from ripple_service.config import DEFAULTS, benchmark_questions, load_config, trial_id
from ripple_service.helper import Trial
from ripple_service.jobs import format_reply


class ConfigurationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "overrides.toml"

    def config(self, text):
        self.path.write_text(text, encoding="utf8")
        return load_config(self.path)

    def test_partial_overrides(self):
        cfg = self.config('model="custom"\nreply_bytes=20\nhistory_exchanges=1')
        self.assertEqual(cfg["workers"], DEFAULTS["workers"])
        self.assertEqual(load_config(self.path, "override")["model"], "override")
        self.assertLessEqual(len(format_reply("question", "🔥" * 40, cfg).encode()), 20)
        history = [("old", "old"), ("recent", "recent")]
        self.assertEqual(len(prompt("q", history, [], cfg)), 4)
        self.assertNotEqual(trial_id(cfg), trial_id(cfg))
        cfg["node_id"] = "ab" * 16
        self.assertEqual(trial_id(cfg), cfg["node_id"])

    def test_reject_invalid_settings(self):
        for value in [
            "workers=false",
            "waiting=0",
            "unknown=2",
            "num_predict=9000",
            'trial_send=""',
            'ollama_url="https://example.org"',
        ]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.config(value)

    def test_benchmark_file(self):
        questions = self.path.with_suffix(".txt")
        questions.write_text("first\n\nsecond\n", encoding="utf8")
        self.assertEqual(
            benchmark_questions({"benchmark_file": str(questions)}), ["first", "second"]
        )

    async def test_configured_trial(self):
        trial = Trial(self.config('trial_send="probe"'))
        with patch.object(trial, "observe"):
            (message,) = await trial({"type": "connected", "endpoint": "temporary"})
        self.assertEqual(base64.b64decode(message["packet"]), b"probe")

    async def test_custom_model_endpoint(self):
        cfg = self.config(
            'ollama_url="http://localhost:4567/"\nnum_ctx=8192\nnum_predict=123\nmodel="custom"'
        )

        def respond(req):
            self.assertEqual(req.url.port, 4567)
            if req.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "custom"}]})
            body = json.loads(req.content)
            self.assertEqual(body["messages"], [])
            self.assertEqual(body["options"], {"num_ctx": 8192, "num_predict": 123})
            return httpx.Response(200, json={"done": True})

        ai = AI(cfg)
        await ai.client.aclose()
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(respond)
        ) as ai.client:
            self.assertTrue(await ai.model_available())
            self.assertEqual(await ai.chat([]), "")
