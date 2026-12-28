# Ripple desktop service

Run these commands from `desktopApp/service` on macOS or Windows with uv installed. The first sync needs internet access to obtain Python and dependencies. The project selects Python 3.14. No shell activation is required.

```sh
uv sync --locked
uv run ripple preview
```

The preview uses synthetic phone events and an in-memory database. Questions you type go to local Ollama. For real local inference, run Ollama and choose a downloaded local model from `ollama list`. Use `--model` or set `model` in `config.toml`. Only `/web` requests search providers.

| Command | Purpose |
| --- | --- |
| `uv run ripple tui` | Open the dashboard and optionally start a Nearby trial with F2 |
| `uv run ripple chat` | Start the interactive console |
| `uv run ripple ask "/status"` | Read local queue status |
| `uv run ripple benchmark` | Run the configured benchmark |
| `uv run ripple trial` | Run the synthetic Windows radio check with a built helper |
| `uv run --offline --no-sync ripple tui` | Run from an already synced environment without package downloads |

The offline flag applies to uv. It does not disable the application's explicit web searches. Production phone processing remains disabled until the Security adapter is available.

## Development

```sh
uv lock --check
uv run --locked python -m unittest discover -s tests -v
uv run --locked ruff check .
uv run --locked ruff format --check .
uv build
```

Use `uv add` for runtime dependencies and `uv add --dev` for development tools. Commit `pyproject.toml` and `uv.lock` together. Use `uv sync --locked --no-dev` for a runtime environment. Use `uv run --no-dev` to keep development tools out of that environment.

The editable checkout uses the service directory for config, benchmark and state paths. A standalone wheel includes the default settings, benchmark and stylesheet. Its writable directory is `~/.ripple`. Simulated phone playback is available only from the checkout. The Windows C++ helper is built separately.

See [the desktop handoff](../PROGRESS.md) for Windows setup and integration status.
