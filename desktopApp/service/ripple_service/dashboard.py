"""Interactive desktop console. Phone traffic stays in the F13 synthetic trial."""

import time
from dataclasses import dataclass
from typing import ClassVar

import httpx
from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import DataTable, Footer, Input, Label, RichLog, Static

from .ai import FAILURE, OFFLINE
from .helper import Trial, supervise

MINT = "#64e5c1"
AMBER = "#ffc875"
DIM = "#94abc2"


class Verification(ModalScreen[str]):
    BINDINGS: ClassVar = [("escape", "reject", "Reject")]

    def __init__(self, phone):
        super().__init__()
        self.phone = phone

    def compose(self):
        with Vertical(id="dialog"):
            yield Label(f"Nearby trial  /  {self.phone}")
            yield Input(
                placeholder="Enter code from phone", password=True, max_length=12
            )
            yield Label("Enter to verify   ·   Esc to reject")

    def on_mount(self):
        self.query_one(Input).focus()
        self.set_timer(30, self.action_reject)

    def action_reject(self):
        self.dismiss("")

    def on_input_submitted(self, event):
        self.dismiss(event.value)


@dataclass
class Phone:
    name: str
    state: str = "Found"
    rx: int = 0
    tx: int = 0


class PhoneTrial(Trial):
    def __init__(self, app):
        super().__init__()
        self.app = app

    async def read_code(self, endpoint):
        return await self.app.push_screen_wait(
            Verification(self.app.phones[endpoint].name)
        )

    def observe(self, event):
        self.app.phone_event(event)

    async def __call__(self, event):
        messages = await super().__call__(event)
        for msg in messages:
            if msg["type"] in ("connect", "accept", "reject"):
                self.app.phone_event(msg)
        return messages


class Dashboard(App):
    BINDINGS: ClassVar = [
        ("f2", "helper", "Start / stop trial"),
        ("f3", "prompt", "Ask"),
        ("f4", "clear", "Clear view"),
        ("ctrl+q", "quit", "Quit"),
    ]
    CSS = """
    Screen { background: #0a121e; color: #dbe8f5; }
    #brand { height: 1; background: #183047; color: #64e5c1; text-style: bold; padding: 0 1; }
    #metrics {height: 4;}
    .metric, #phones, #events, #answer {border: round #31516a; border-title-color: #94abc2; padding: 0 1;}
    .metric {width: 1fr; height: 4; color: #dbe8f5;}
    #middle {height: 3fr; min-height: 5;}
    #phones {width: 2fr;}
    #events {width: 3fr; background: #0a121e;}
    #answer {height: 2fr; min-height: 3; border-title-color: #64e5c1;}
    #query {height: 3; border: round #31516a; background: #101c2b;}
    #query:focus {border: round #64e5c1;}
    #phones:focus, #events:focus, #answer:focus {border: round #64e5c1;}
    #phones > DataTable {height: 1fr; background: #0a121e;}
    DataTable > .datatable--header {background: #183047; color: #94abc2;}
    #empty {color: #94abc2; height: auto;}
    Verification {align: center middle; background: #030912 80%;}
    #dialog {width: 45; max-width: 95%; height: 9; padding: 1 2; border: round #64e5c1; background: #101c2b;}
    .small #middle {layout: vertical; height: 1fr; min-height: 10;}
    .small #phones, .small #events {width: 100%; height: 1fr;}
    .small .metric {padding: 0;}
    .small #answer {height: 4;}
    """

    def __init__(self, service, helper):
        super().__init__()
        self.service = service
        self.helper = helper
        self.trial_worker = None
        self.phones = {}
        self.serial = 0
        self.model_state = "Checking"
        self.helper_state = "Stopped" if helper.is_file() else "Missing"
        self.completed = 0

    def compose(self) -> ComposeResult:
        yield Static(
            "◉  RIPPLE    /    LOCAL AI     ·     PHONE TRIAL ONLY", id="brand"
        )
        with Horizontal(id="metrics"):
            for name in ("ollama", "queue", "nearby", "traffic"):
                metric = Static(id=name, classes="metric", markup=False)
                metric.border_title = {
                    "ollama": "Ollama",
                    "queue": "Queue",
                    "nearby": "C++ helper",
                    "traffic": "Trial bytes",
                }[name]
                yield metric
        with Horizontal(id="middle"):
            with Vertical(id="phones") as phones:
                phones.border_title = "Phones"
                yield Static("No endpoints yet", id="empty")
                yield DataTable(show_cursor=False)
            yield RichLog(
                id="events", wrap=True, max_lines=250, markup=False, min_width=1
            )
        with VerticalScroll(id="answer") as answer:
            answer.border_title = "Local reply"
            yield Static(
                "Ask a question below. Only /web sends a query to search providers.",
                markup=False,
                id="reply",
            )
        yield Input(id="query", placeholder="Ask Ollama   /web …   /status   /reset")
        yield Footer()

    def on_mount(self):
        self.events = self.query_one("#events", RichLog)
        self.events.border_title = "Activity"
        self.table = self.query_one(DataTable)
        self.table.add_columns("Phone", "Link", "RX", "TX")
        self.empty = self.query_one("#empty", Static)
        self.metrics = {
            k: self.query_one("#" + k, Static)
            for k in ("ollama", "queue", "nearby", "traffic")
        }
        self.answer = self.query_one("#answer", VerticalScroll)
        self.reply = self.query_one("#reply", Static)
        self.entry = self.query_one("#query", Input)
        self.action_prompt()
        for _ in range(self.service.config["workers"]):
            self.run_worker(self.service.worker())
        self.record("Local workers started")
        if self.helper_state == "Missing":
            self.record("Helper missing · build on Windows", AMBER)
        self.refresh_metrics()
        self.set_interval(0.4, self.refresh_metrics)
        self.set_interval(10, self.check_model)
        self.run_worker(self.check_model())

    def on_resize(self, event):
        self.screen_stack[0].set_class(event.size.width < 86, "small")

    def record(self, message, color=MINT):
        line = Text(time.strftime("%H:%M:%S  "), style=DIM)
        line.append(message, style=color)
        self.events.write(line)

    def refresh_metrics(self):
        s = self.service

        def metric(name, top, bottom, color=MINT):
            self.metrics[name].update(Text.assemble((top, color), "\n", (bottom, DIM)))

        metric(
            "ollama",
            self.model_state,
            s.config["model"],
            MINT if self.model_state == "Ready" else AMBER,
        )
        metric(
            "queue",
            f"{s.waiting()}/{s.config['waiting']} waiting",
            f"{len(s.active)} busy · {self.completed} done",
        )
        online = sum(p.state == "Linked" for p in self.phones.values())
        metric(
            "nearby",
            self.helper_state,
            f"{online} linked",
            MINT if self.helper_state == "Running" else AMBER,
        )
        metric(
            "traffic",
            f"↓ {sum(p.rx for p in self.phones.values())} RX",
            f"↑ {sum(p.tx for p in self.phones.values())} TX",
        )

    async def check_model(self):
        try:
            r = await self.service.ai.client.get(
                "http://127.0.0.1:11434/api/tags", timeout=3
            )
            r.raise_for_status()
            names = {row["name"] for row in r.json()["models"]}
            name = self.service.config["model"]
            state = "Ready" if {name, name + ":latest"} & names else "No model"
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            state = "Offline"
        if self.model_state != state:
            self.model_state = state
            self.record("Ollama · " + state, MINT if state == "Ready" else AMBER)
            self.refresh_metrics()

    def action_prompt(self):
        if isinstance(self.screen, Verification):
            return
        self.entry.focus()

    def action_clear(self):
        if isinstance(self.screen, Verification):
            return
        self.events.clear()
        self.reply.update("")
        self.entry.value = ""

    def on_input_submitted(self, event: Input.Submitted):
        if event.input is not self.entry:
            return
        q = event.value.strip()
        if not q:
            return
        if len(q.encode()) > 8117:
            self.record("Question exceeds 8,117 bytes", AMBER)
            return
        self.entry.value = ""
        self.run_worker(self.ask(q))

    async def ask(self, q):
        started = time.monotonic()
        self.record("Web request" if q.startswith("/web ") else "Local request")
        self.reply.update("Waiting for reply…")
        result = await self.service.ask(b"dashboard", q)
        self.completed += 1
        self.reply.update(result)
        self.answer.scroll_home(animate=False)
        outcome = (
            "Model failed"
            if FAILURE in result
            else "No web access"
            if result.startswith(OFFLINE)
            else "Answered"
        )
        self.record(
            f"{outcome} · {time.monotonic() - started:.1f}s",
            MINT if outcome == "Answered" else AMBER,
        )
        self.refresh_metrics()

    def started(self):
        self.helper_state = "Running"
        self.record("Helper started · F13 trial")
        self.refresh_metrics()

    def action_helper(self):
        if isinstance(self.screen, Verification):
            return
        if self.trial_worker and not self.trial_worker.is_finished:
            self.trial_worker.cancel()
            self.trial_worker = None
            self.reset_links("Stopped")
        elif not self.helper.is_file():
            self.record("Run helper/build.ps1 on Windows", AMBER)
        else:
            node = self.service.config["node_id"]
            if len(node) != 32 or any(c not in "0123456789abcdefABCDEF" for c in node):
                self.record("Invalid trial node ID", AMBER)
                return
            self.trial_worker = self.run_worker(
                supervise(
                    [str(self.helper), node], PhoneTrial(self), on_start=self.started
                )
            )

    def reset_links(self, state):
        self.helper_state = state
        self.phones.clear()
        self.table.clear()
        self.empty.display = True
        self.record("Helper · " + state, AMBER)
        self.refresh_metrics()

    def phone_event(self, event):
        kind = event["type"]
        if kind == "stopped":
            self.reset_links("Retrying")
            return
        if kind == "radio_error":
            self.record("Radio setup failed", AMBER)
            return
        states = {
            "found": "Found",
            "connect": "Dialing",
            "initiated": "Verify",
            "accept": "Pending",
            "reject": "Rejected",
            "connected": "Linked",
            "disconnected": "Offline",
            "lost": "Lost",
        }
        if kind not in states and kind not in ("received", "written", "failed"):
            return
        endpoint = event["endpoint"]
        if endpoint not in self.phones:
            self.serial += 1
            self.phones[endpoint] = Phone(f"P{self.serial:02}")
        phone = self.phones[endpoint]
        detail = states.get(kind)
        if kind == "received":
            raw = event["raw"]
            phone.rx += len(raw)
            detail = "RX matched" if raw == b"RIPPLE-F13-PHONE" else "RX mismatch"
        elif kind == "written":
            phone.tx += len(b"RIPPLE-F13-PC")
            detail = "TX complete"
        elif kind == "failed":
            detail = "TX failed"
        elif kind in ("found", "lost") and phone.state == "Linked":
            return
        else:
            phone.state = detail
        self.record(
            f"{phone.name} · {detail}",
            AMBER
            if detail in ("RX mismatch", "TX failed", "Offline", "Rejected")
            else MINT,
        )
        self.empty.display = False
        self.table.clear()
        for p in self.phones.values():
            self.table.add_row(p.name, p.state, str(p.rx), str(p.tx))
        self.refresh_metrics()
