import argparse
import asyncio
import logging
import time
import tomllib
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .ai import AI
from .helper import Trial, supervise
from .jobs import Service

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = [
    "What makes a network a mesh?",
    "Explain a queue with an example.",
    "Compute 17 times 23.",
    "Translate hello into Hindi.",
    "Name three renewable energy sources.",
    "Explain evaporation.",
    "Write a Python palindrome check.",
    "What is a database transaction?",
    "Explain an ACK.",
    "Compare TCP and UDP.",
    "Define latency.",
    "Explain recursion.",
    "Summarize photosynthesis.",
    "How many minutes in 2.5 hours?",
    "What is a prime number?",
    "Explain UTF-8.",
    "Why does ice float?",
    "Name two sorting algorithms.",
    "Write a haiku about rain.",
    "What is a local language model?",
]


async def run(args):
    config = tomllib.loads(args.config.read_text(encoding="utf8"))
    if args.model:
        config["model"] = args.model
    for key in ("workers", "waiting", "per_sender"):
        if type(config[key]) is not int or config[key] < 1:
            raise SystemExit(f"Invalid {key}")
    state = ROOT / "state"
    state.mkdir(exist_ok=True)
    logger = logging.getLogger("ripple_service")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(
        RotatingFileHandler(state / "desktop.log", maxBytes=1000000, backupCount=3)
    )
    if args.mode == "serve":
        raise SystemExit(
            "Phone service disabled pending verified AUTH, enrollment and receipt contracts. Use trial for synthetic F13 only."
        )
    if args.mode == "trial":
        if len(bytes.fromhex(config["node_id"])) != 16:
            raise SystemExit("Invalid node ID")
        if not (ROOT / config["helper"]).is_file():
            raise SystemExit("Build the Nearby helper first.")
        return await supervise(
            [str(ROOT / config["helper"]), config["node_id"]], Trial()
        )
    ai = AI(config)
    try:
        if args.mode == "tui":
            from .dashboard import Dashboard

            service = Service(state / "dashboard.sqlite", config, ai)
            try:
                await Dashboard(service, ROOT / config["helper"]).run_async()
            finally:
                service.db.close()
            return
        if args.mode == "benchmark":
            await ai.warm()
            for i, q in enumerate(QUESTIONS, 1):
                start = time.monotonic()
                a = await ai.answer(q, [])
                elapsed = time.monotonic() - start
                print(
                    i,
                    round(elapsed, 2),
                    "seconds",
                    await ai.vram(),
                    "MiB VRAM",
                    q,
                    a,
                    flush=True,
                )
            return
        service = Service(state / "cli.sqlite", config, ai)
        try:
            async with asyncio.TaskGroup() as group:
                workers = [
                    group.create_task(service.worker())
                    for _ in range(config["workers"])
                ]
                if args.mode == "chat":
                    await ai.warm()
                try:
                    while True:
                        q = (
                            args.question
                            if args.mode == "ask"
                            else await asyncio.to_thread(input, "> ")
                        )
                        if not q.strip():
                            break
                        print(await service.ask(b"local", q))
                        if args.mode == "ask":
                            break
                except EOFError:
                    pass
                finally:
                    for worker in workers:
                        worker.cancel()
        finally:
            service.db.close()
    finally:
        await ai.client.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode", choices=["ask", "chat", "benchmark", "trial", "serve", "tui"]
    )
    parser.add_argument("question", nargs="?", default="")
    parser.add_argument("--model")
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--config",
        type=Path,
        default=ROOT
        / ("config.toml" if (ROOT / "config.toml").exists() else "config.example.toml"),
    )
    args = parser.parse_args()
    if args.mode == "ask" and not args.question.strip():
        parser.error("provide a question")
    asyncio.run(run(args))
