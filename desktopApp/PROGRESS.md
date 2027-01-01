# Ripple desktop handoff

## Current status

The CLI and Textual dashboard use local Ollama, SQLite and optional web search. The Windows helper supports manual Nearby pairing and link monitoring. **Phone AI and automatic startup remain disabled** pending authenticated sessions and delivery receipts. The Python service is separate from the existing Compose launcher.

## Run locally

From desktopApp/service with uv installed

    uv sync --locked
    uv run ripple tui

F2 controls the Nearby helper, F3 focuses local input, F4 clears the view and Ctrl+Q quits. Use /reset to clear conversation context. Use /status for queue length and the result of the last search in this process. Only /web requests external search. See [the service README](service/README.md) for the command list.

## Implementation map

| Area | Current behavior |
| --- | --- |
| pyproject.toml and uv.lock | Python 3.14 project pin, separate Ruff dev group, locked dependencies and ripple entry point |
| config.py | Defaults from config.example.toml, operator overrides from config.toml or --config, optional --model override |
| ai.py | Local Ollama, dated prompt, bounded history, optional DDGS and configured SearXNG search, result cache and offline handling |
| jobs.py | SQLite WAL, deduplication by sender and message ID, bounded queue, per-sender serialization, restart recovery and history expiry |
| dashboard.py | Local worker and model status, helper lifecycle, temporary endpoint IDs and observed link traffic. Empty endpoint list until Nearby reports activity |
| helper.py and helper/main.cc | Supervised JSON-lines bridge, manual code verification, P2P_CLUSTER, com.ripple.mesh and BYTES callbacks. Monitoring discards received content after measuring length |
| wire.py and session.py | Mesh F6 v1 codec and ChaCha20-Poly1305 transport primitive. Enrollment and Noise identity verification remain separate work |
| runtime.py and delivery.py | Verified-link checks, durable outbox, receipt handling and retries. Requires a real Security adapter before use |
| windows/ | Locked setup and guarded startup task registration |

State lives in the service state directory by default. CLI and dashboard have separate databases. Conversation text is stored locally in plaintext. Restrict the directory to the operator account. Application logs exclude questions, replies and keys.

## Windows steps

Install uv, Git, Ollama, Visual Studio C++ tools, the Windows SDK with C++/WinRT and Bazel via Bazelisk. From the repository root in PowerShell

    ./desktopApp/windows/setup.ps1 -BuildHelper
    Set-Location desktopApp/service
    ollama list
    uv run --no-dev ripple tui

Set model to a downloaded local tag. Set node_id to the desktop's assigned 16-byte ID in hexadecimal before enabling Nearby. Neither a node ID nor an accepted link proves a peer's identity. Enter the phone's Nearby code only for a device you intend to pair.

The build uses google/nearby commit 57d15d4a602de38c0394baa936f1ed33c1cb240f. The preparation script substitutes Nearby's shared executor, relies on the SDK WinRT headers and removes optional Intel PIE channel selection. Windows compilation and radio performance remain unverified.

## Verification and open work

Run the following on macOS with the configured local model available

    RIPPLE_LIVE=1 uv run --locked python -m unittest discover -s tests -v
    uv run --locked ruff check .
    uv run --locked ruff format --check .

Ten tests passed, including the live dashboard request to Ollama. Other checks exercise SQLite reopening, deduplication, queue limits, prompt history, UTF-8 boundaries, config validation, packet encoding and authenticated encryption. Without RIPPLE_LIVE the model-dependent check is explicitly skipped.

The requested Mesh branch at 2be00af59df10d81df9031467f9a0480667aa719 documents the F6 format and an unresolved receipt contract in mesh/docs/delivery-receipts.md. Cross-platform authentication, retry behavior over real links, two-hop delivery, Windows startup and hardware checks remain open. See [PLAN.md](PLAN.md).
