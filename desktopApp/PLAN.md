# Ripple desktop implementation plan

For current implementation status, test results and Windows commands see [PROGRESS.md](PROGRESS.md). This document records the original plan.

Build the Python service on macOS and run the same service on the Windows club PC. Keep the current Compose launcher intact. The CLI is the first interface. A desktop UI is outside this milestone.

The checkout has a Compose entry point and Gradle configuration. The Python service and C++ helper are new work. The shared Kotlin interfaces do not yet expose packet reception or encryption. Keep local interfaces inside Desktop and use synthetic traffic until integration is agreed.

## Work split

| Desktop brief | On the Mac | What remains |
| --- | --- | --- |
| 1. Nearby | Define JSON lines, simulate the child process, implement supervision, draft C++ adapter | Build pinned Nearby revision on Windows and prove Android connectivity |
| 2. Codec and security | After agreement, check Kotlin and Python against common packet and security fixtures | Validate real enrollment, Windows key storage and authenticated phone sessions |
| 3–4. Intake and queue | Implement SQLite transactions, deduplication, command handling, limits and recovery | Check forced process termination on the PC |
| 5–7. Search, context and AI | Test providers, offline fallback, history and real local Ollama. Prepare benchmark | Select model and concurrency on club GPU |
| 8. Delivery | Simulate multiple neighbours, lost receipts, disconnects and expiry | Prove delivery over two real hops |
| 9. Operations | CLI, config, log rotation, draft setup scripts | Install tasks, configure radios and power, test unattended boot |
| 10. Agreements | Resolve with Mesh, Security and Android now | Verify interoperability before enabling real messages |
| 11. BLE | Defer until the Windows trial. Test fragmentation with fixtures if needed | Test Windows bleak with Android GATT on actual adapters |

## Start two tracks immediately

### A. Agree on integration before implementing the wire format

[Desktop brief](AGENTS.md) and [Mesh integration guide](../mesh/INTEGRATE_NEARBY.md) differ. The following are proposals for agreement, not changes to either team's contract.

- **Mesh and Security** — Use the verified 16-byte PeerID from [Security](../security/AGENTS.md). Drop the reserved lowest 8-byte ID assumption. Agree on endpoint metadata, connection direction, unattended Nearby verification, HELLO/AUTH and how the PC obtains and protects its identity.
- **Mesh** — Target v1 length-prefixed DATA/ACK with four initial hops and at most 8,196 bytes including the prefix. Desktop specifies MESSAGE/ACK and five hops. Obtain versioned positive and negative fixtures before writing the production codec.
- **Mesh and Android** — Keep 24-hour application jobs separate from frames and ACKs that expire within 600 seconds. Agree how a fresh transmission identifies the same logical reply, how Android suppresses duplicates and which verified receipt completes it. Never replay expired frames.
- **Security** — Agree on the Python integration boundary, authenticated fields, session lifecycle and shared test vectors. Require verification before accepting work or deleting replies. Keep test doubles out of production.
- **Android** — Confirm the fixed AI contact maps to the verified PC identity. Agree on UTF-8 question and reply encoding, command behavior, busy responses and the distinction between acceptance and an answer.

Record decisions with the owning teams. No shared module edits are required to start. Track B can proceed with synthetic bytes while the service uses local test doubles.

### B. First available Windows session

Run this alongside Mac development, before committing to a production transport. Arrange an Android test build and synthetic frames with Mesh. Pin the Nearby C++ commit and build a minimal helper using P2P_CLUSTER and com.ripple.mesh.

1. With internet disconnected and no shared router, discover, connect and compare synthetic bytes in both directions. Repeat with Wi-Fi fully off.
2. Walk out of range during a send, return and verify a fresh connection. Repeat with two phones.
3. Record the commit, Windows build, adapters, Android model, OS, Play services version, radio settings and outcomes. Keep message content and persistent identifiers out of logs.
4. If the build or required direct link repeatedly fails, document the failure and coordinate BLE for the phone–PC link only. Agree on UUIDs, MTU, fragment sizes and reassembly bounds before using the proposed 174-byte data chunks. Desktop owns bleak. Mesh owns Android GATT. Repeat the same tests. Diagnose routing failures separately.

## Mac implementation order

Suggested new paths are desktopApp/service/ for the Python package, tests and dependency lock, and desktopApp/helper/ for C++. Use one config file. Keep the service independent of Windows APIs and keep AI independent of transport.

### 1. First working question

- Create an isolated Python environment and a CLI that accepts a synthetic sender and question. Route it through the same handler as incoming requests. Start with a fake model, then use local qwen2.5:7b-instruct for development.
- Implement Ollama POST /api/chat with streaming and thinking disabled, num_ctx 4096, num_predict 400, keep_alive -1, startup warm-up and 120-second timeout. Handle unavailable models and timeouts with a short error.
- Format replies with Re: and the first 40 question characters. Cap the complete result at 3,500 UTF-8 bytes without splitting a character.

**Pass when** a local question works without internet, model failure leaves the service responsive and emoji boundary tests pass.

### 2. Durable acceptance and recovery

- Use SQLite for seen IDs, jobs, history and outgoing records. Inject a clock for expiry tests. Ignore unrelated destinations and never relay. Validate the sender before deduplication in production.
- Atomically save the accepted question, deduplication record and pending ACK before dispatch. Keep seen IDs for 24 hours. Repeated delivery through several endpoints creates one logical job. Never ACK an ACK.
- Use asyncio FIFO with one configurable worker, 20 waiting globally and two per sender. Return “Busy, try again later” on overflow. Serialize work for each sender. Recover unfinished jobs in order on startup.
- Commit completion and the outgoing reply together. A crash during inference may require rerunning the model. Ensure recovery cannot create two committed replies for the same question.

**Pass when** concurrent duplicates, both limits, expiry and forced restarts before dispatch, during inference and after completion all produce the expected durable state.

### 3. Commands and context

- Keep the last six exchanges per sender in the prompt with today's date and the new question. Reserve room for output, dropping oldest exchanges first. Expire history after 24 hours. Test isolation between senders.
- Implement /reset and prevent older in-flight work from restoring cleared context. Make /status report queue length and connectivity without invoking the model.
- Only /web triggers search. Try ddgs then SearXNG with a 10-second timeout, five results and 10-minute cache. Supply only titles, snippets and URLs as untrusted data. Never fetch result pages. If both providers fail, prefix the answer with (no web access).

**Pass when** scripted tests cover provider failure, cache expiry, reset and context trimming. Separately smoke-test live search with a synthetic query and repeat offline with local Ollama.

### 4. Simulated phone delivery

- Launch a fake helper subprocess in tests. Exchange one JSON object per line using connected, disconnected, received and send with endpoint IDs and base64 bytes. Reserve stdout for protocol traffic. Handle malformed input, restart after exit and back off retries.
- Generate a distinct reply ID. Persist pending ACKs and replies, fan out eligible transmissions to connected phones and retry on reconnect. Apply the agreed expiry rules. Remove a reply only on a matching verified ACK or expiry.
- Add rotating logs with temporary correlation IDs, timings and errors. Check that prompts, search text, model answers and packet contents never appear in logs.

**Pass when** fake helper → service → fake Ollama produces an ACK and one logical reply. Disconnect every phone during generation, restart the service and reconnect a different phone. Test both sides of the frame expiry boundary.

### 5. Interoperability and handoff

After track A, replace simulated framing and security with agreed adapters. Compare Kotlin and Python vectors byte for byte. Reject unknown versions, unknown types, length errors, tampering and invalid receipts. Run the simulated suite again. Keep plaintext confined to tests.

Prepare a repeatable 20-question benchmark, example config, Windows setup instructions and recovery checklist. Run the Python suite from desktopApp/service/ with python -m unittest discover -s tests if using the proposed standard-library runner. Run ./gradlew :desktopApp:classes from the repository root. After dependency or integration changes also run ./gradlew :androidApp:assembleDebug :desktopApp:classes. Gradle does not exercise the Python service.

## Windows release checks

- Benchmark on the actual GPU. Record answer quality, latency, throughput and peak GPU memory for each candidate. Choose the model and worker count from those results.
- Configure Task Scheduler for Ollama and the service at boot with restart on failure. Verify the task account sees the model, keys, config and database. Enable Bluetooth, disable sleep and test a cold boot without login. Kill each process and check recovery.
- Force phone A → phone B → PC with no direct A–PC connection. Verify acceptance and a separate encrypted reply. Repeat with duplicate paths, disappearing relays and a returning phone. Verify ordinary messaging still works with the PC off.
- Disconnect internet. Verify local questions still work and uncached /web reports no web access. Record real-device results separately from simulations.
