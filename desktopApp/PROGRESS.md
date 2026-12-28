# Desktop handoff

Work is confined to desktopApp. Read AGENTS.md and PLAN.md for scope. The requested upstream/feat/mesh-integration-f8-f11 revision 2be00af59df10d81df9031467f9a0480667aa719 supplies F8–F11 and the F6 specification in mesh/AGENTS.md. There is no F6 implementation there. mesh/docs/delivery-receipts.md explicitly leaves receipt security open. Use the v1 mesh fields over conflicting older desktop examples. Per owner direction, keep unagreed integration disabled.

## Current status

The local CLI works on macOS. The Windows target has source, setup scripts and a manual radio trial. **Real phone AI and unattended boot remain disabled.** Those require further Security integration in addition to Windows testing. The existing Kotlin Compose launcher is unchanged. Gradle does not start, package or test the Python service.

## uv migration

See [service/README.md](service/README.md) for launch and maintenance commands. The service now uses pyproject.toml, a universal uv.lock and a Python 3.14 project pin. The Python package supports 3.11 or newer. Ruff belongs to the dev dependency group. The ripple entry point supports the existing modes and source-only preview. The preview starts playback after the dashboard is ready and loads the stylesheet from the package.

Windows setup uses uv sync --locked --no-dev. The helper preparation script uses the same project. The scheduled command uses uv run --offline --no-sync ripple serve after the existing readiness gate. Run setup under the task account before scheduling.

Verified on Mac with uv 0.11.29. A clean locked sync, 22 unit tests, lint and formatting, package build, installed-wheel status, the interactive preview and both Gradle app checks passed. The Windows x64 dependency wheels installed into a separate cross-platform target. Windows execution, Task Scheduler and radio hardware remain unverified.

## Implementation map

| Area | What is implemented | Evidence or limit |
| --- | --- | --- |
| service/ripple_service/__main__.py | Python 3.11+ CLI, TOML config, scoped rotating logs, chat warm-up, 20 fixed benchmark inputs and per-answer timing plus Ollama VRAM snapshots | CLI tested on Apple Silicon with Python 3.14. VRAM snapshots are not peak measurements. |
| ai.py | Local Ollama /api/chat, 4096 context, 400 predictions, non-streaming, thinking off, 120 s deadline, keep-alive, short failure response | Real qwen2.5:7b-instruct answered 17 × 23 with 391. Choose the final local model on the club GPU. |
| ai.py | Only /web sends the query to providers. ddgs then configured SearXNG, 10 s per provider, five snippets, 10-minute memory cache, no page fetch. Results are marked untrusted. | Real /web query returned python.org. Fallback, cache and outages were simulated. SearXNG needs an operator-provided URL. /status reflects the last search in the current process, initially unknown. |
| jobs.py | SQLite WAL, unique sender and message pair, durable acceptance with pending ACK, bounded FIFO admission, default one worker, serialized requests per sender, restart recovery and 24 h expiry | Tests reopen a real temporary database. A crash during inference can rerun a model call. A completed answer and its reply ID are committed together. Use a single service process per database. |
| jobs.py and ai.py | Last six exchanges per sender, dated prompt, conservative UTF-8 prompt budget, /reset, /status, 3,500-byte reply cap | Reset clears context. Unsent work is retained for delivery. Expiry runs on startup and activity. SQLite contains local plaintext. Protect the state directory with account permissions. |
| wire.py | Big-endian v1 HELLO, AUTH, PING, PONG, LEAVE, DATA and ACK. 16-byte IDs, 8,196-byte maximum, four initial hops, three on the first link, 600 s maximum lifetime | Local fixed vectors and malformed inputs tested. No shared Kotlin vectors supplied. |
| session.py | ChaCha20-Poly1305 primitive for fresh directional keys, little-endian counters, 64-packet replay window and rekey limits | Tested with synthetic keys. No production keys created. This primitive does not perform enrollment or Noise authentication. |
| delivery.py and runtime.py | Injected security interface, verified-link gate, no relay, receipt matching, persisted outbox, fan-out, first completed write per round, retries after 15/30/60 s, isolation and recovery | Simulated only. Jobs may wait up to 24 h before first sealing. Expired frames are never resent. After wire expiry a sent job becomes unconfirmed. Longer application retries require agreement. |
| helper.py and helper/ | JSON-lines subprocess, backoff, manual Nearby code check, P2P_CLUSTER, com.ripple.mesh, BYTES and transfer callbacks | Python subprocess tested with a fake. C++ and Windows scripts have not been built or executed on Windows. |
| windows/ | Setup, test runner and guarded Task Scheduler registration for Ollama and Ripple | Registration stops at the readiness check. No system settings, tasks or radios were changed. |

## Mac verification

From desktopApp/service with uv installed

    uv sync --locked

    uv run --locked python -m unittest discover -s tests -v
    uv run ripple chat
    uv run ripple ask "/status"
    uv run ripple ask "/reset"

13 tests passed. The suite includes a synthetic child process, duplicate paths, malformed packets, restart recovery, lost writes, stale or mismatched receipts, retry exhaustion, re-verification, command isolation, search fallback, HTTP request shape and UTF-8 boundaries. Expected warning lines exercise rejected inputs and provider errors. Ruff and uv pip check passed. Both Gradle tasks passed from the repo root with ./gradlew :desktopApp:classes :androidApp:assembleDebug.

## Windows runbook

1. Install Git, uv, Ollama and a local model. For the helper use Visual Studio C++ build tools, a recent Windows SDK with C++/WinRT, and Bazel via Bazelisk available as bazel. Use a short checkout path. Run the following in PowerShell from the repository root.

       ./desktopApp/windows/setup.ps1
       ollama list
       Set-Location desktopApp/service
       uv run --no-dev ripple chat
       uv run --no-dev ripple benchmark --model qwen2.5:7b-instruct

   Setup creates config.toml if absent. Set model to an installed local tag. The example is a development default. Configure searxng only for an instance you trust. Compare the same 20 questions on each candidate model, record latency, answer quality and peak GPU memory using Windows monitoring. Test plain text and an uncached /web query with internet disconnected. Expect the latter to start with (no web access).

2. From desktopApp/service run the helper build and synthetic trial.

       ../helper/build.ps1
       uv run --no-dev ripple trial

   Alternatively run setup.ps1 -BuildHelper from the setup step. The build script uses a disposable checkout in TEMP pinned to google/nearby 57d15d4a602de38c0394baa936f1ed33c1cb240f. The public Windows BUILD references missing internal targets. prepare.py substitutes Nearby's shared executor, uses SDK WinRT headers and removes optional Intel PIE channel selection. Preparation ran successfully against that revision on Mac. Bazel, MSVC, linking and radio support remain unverified.

3. Use a Mesh Android test build with the same service ID and strategy. Enter the digits displayed on the phone in the PC console and accept on the phone. Check exact ASCII bytes RIPPLE-F13-PC from PC and RIPPLE-F13-PHONE from phone, without a newline. The console should report a successful write and a matching phone fixture. The trial cannot invoke AI. Repeat without a shared router, with Wi-Fi switched off, out of range and back, and with two phones. Record OS, adapters, Android and Play services versions, errors and results. If direct connectivity repeatedly fails, coordinate BLE UUIDs, MTU and fragment handling with Mesh. BLE is deferred pending that decision.

## What the next developer needs

1. Obtain the agreed enrollment and certificate format, unattended Nearby token policy, HELLO/AUTH records, Noise session lifecycle, receipt binding, application payload and Kotlin fixtures. Mesh requires binding kind, message ID and times beyond the shorter Security AAD description. Agree how verified retransmissions can receive another ACK without accepting a replay as a new question.
2. Implement runtime.Security with the approved adapter and Windows key storage. Wire runtime.serve to the CLI with a dedicated phone database and a real readiness check. Keep tests-only Fixtures out of production. Test invalid certificates, malformed receipts, lost ACKs and reboot recovery with real keys.
3. After readiness passes, use windows/register.ps1 with a credential for the Windows account that owns the models and keys. Make sure only one Ollama server owns the port. Verify Bluetooth, AC sleep policy, cold boot without login, restart after process failure and log rotation. Never log message bodies or keys.
4. Run phone A → phone B → PC with no direct A–PC link. Verify one question commit across duplicate paths, separate authenticated ACK and reply, returning relay, dropped internet and ordinary phone messaging with the PC off. Record actual measurements here.

## Terminal dashboard

Textual is pinned in service/pyproject.toml. The dashboard runs a local service and supervises its own optional helper process. It cannot attach to a separately running CLI, scheduled service or trial. Run one dashboard per state directory.

From desktopApp/service on the configured Mac

    uv run ripple tui

For the Mac preview with three simulated phones and real local Ollama

    uv run ripple preview

The preview uses an in-memory database and cycles through synthetic discovery, byte transfers, disconnection and reconnection. Only explicitly typed questions reach Ollama. The simulated links never start Nearby. The normal dashboard uses state/dashboard.sqlite separately from the CLI. In either mode /web sends the supplied query to search providers.

On Windows run windows/setup.ps1 again to install Textual, then from desktopApp/service run

    uv run --no-dev ripple tui

- F2 starts or stops the synthetic Nearby trial. Build the helper first on Windows. Enter the code displayed on the phone within 30 seconds or press Escape to reject. The preview uses F2 to toggle playback.
- F3 focuses the local question field. Enter submits. The local reply pane may contain private text.
- F4 clears the activity, input and reply display. Use /reset to clear conversation context.
- Ctrl+Q exits and stops dashboard workers and the trial.
- Ollama readiness checks the configured model in /api/tags every ten seconds. Queue counts belong to this dashboard. Phone labels are temporary per helper session. RX and TX show trial bytes. A completed write does not establish AI delivery or a verified identity.

Verification includes 16 Python tests, an 80×24 and 100×28 layout check, a simulated pairing prompt with accept and reject, a missing-helper check, preview playback and a real dashboard question answered by local Ollama. Both Gradle app checks passed. Windows terminal rendering and real radio events remain untested.

## Runtime configuration cleanup

The service loads defaults from service/config.example.toml, then applies the local service/config.toml or an explicit --config file. Partial overrides work. The --model flag takes precedence. Relative helper, benchmark and state paths use the service directory. Unknown keys, invalid types and invalid limits fail at startup. Keep the Ollama endpoint local. The dashboard, CLI and benchmark share its URL and inference settings.

The benchmark reads service/benchmark.txt with one question per line. Set benchmark_file to use a different set. Warm-up sends an empty message list. The dashboard stylesheet is ripple_service/dashboard.tcss. Search limits, history, prompt budget, logging, queue and outbox capacities, display refresh, helper retry settings and trial payloads are configurable. The trial generates a temporary ID for each launch when node_id is empty. Existing configurations with an explicit node_id retain it. Use an empty string to switch to generated IDs. Production authentication remains disabled.

Rebuild the C++ helper for the new bytes field in write events. The dashboard counts completed bytes reported by the helper. Older helpers show a size warning. Fixture playback stays in tests/preview.py. Mesh field sizes, wire deadlines, F10 retry schedule and Security replay and rekey limits remain protocol constants.

Verified 21 Python tests, Ruff, :desktopApp:classes and a live local Ollama model check, empty warm-up and synthetic question. Windows compilation and real phone transfers remain unverified.
