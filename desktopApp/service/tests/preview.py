"""Run from service/ with uv run ripple preview. No radio or disk history."""

import asyncio
from pathlib import Path

from ripple_service.ai import AI
from ripple_service.config import load_config
from ripple_service.dashboard import Dashboard
from ripple_service.jobs import Service


class Preview(Dashboard):
    def on_ready(self):
        self.query_one("#brand").update(
            "◉  RIPPLE    /    SIMULATED PHONES    ·    LOCAL OLLAMA"
        )
        self.action_helper()

    def action_helper(self):
        if self.trial_worker and not self.trial_worker.is_finished:
            self.trial_worker.cancel()
            self.trial_worker = None
            self.reset_links("Stopped")
        else:
            self.trial_worker = self.run_worker(self.playback())

    async def playback(self):
        self.helper_state = "Simulated"
        self.record("Simulating three phones")

        def emit(kind, phone):
            self.phone_event(
                {
                    "type": kind,
                    "endpoint": phone,
                    "raw": self.service.config["trial_expect"].encode(),
                    "bytes": len(self.service.config["trial_send"].encode()),
                }
            )

        for phone in ("a", "b", "c"):
            emit("found", phone)
        while True:
            for phone in ("a", "b", "c"):
                if self.phones[phone].state != "Linked":
                    emit("connect", phone)
                    await asyncio.sleep(0.6)
                    emit("connected", phone)
                emit("written", phone)
                await asyncio.sleep(0.8)
                emit("received", phone)
                await asyncio.sleep(1)
            emit("disconnected", "b")
            await asyncio.sleep(2)


async def preview(config):
    ai = AI(config)
    service = Service(":memory:", ai.config, ai)
    try:
        await Preview(service, Path(__file__)).run_async()
    finally:
        service.db.close()
        await ai.client.aclose()


if __name__ == "__main__":
    asyncio.run(preview(load_config()))
