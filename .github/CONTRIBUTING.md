# Contributing

Thanks for helping improve Colab Control Center.

## Development setup

Use Python 3.12 or newer. From a clean clone:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
```

Run the automated test suite before opening a pull request:

```bash
python -m pytest -q
```

The browser regression scripts are optional. They require the `browser-test` extra and a local Chromium-compatible browser. Set `CHROMIUM_EXECUTABLE` to its executable path when it is not `/usr/bin/chromium`. Generated screenshots go under the ignored `.test-output/previews/` directory, not into the published screenshot gallery.

```bash
python -m pip install -e ".[browser-test]"
CHROMIUM_EXECUTABLE=/path/to/chromium python tests/verify_page_scroll_and_explorer_alignment_0423.py
CHROMIUM_EXECUTABLE=/path/to/chromium python tests/verify_hidden_scrollbars_0422.py
```

These browser checks use simulated data and do not require a Google account or create Colab sessions. Do not include credentials, logs, model weights, datasets, or private account data in a change.

## Changes and pull requests

- Keep changes focused and preserve the localhost-only security boundary.
- Add or update tests for behavior changes; update the README when setup or user-facing behavior changes.
- Describe what changed, how it was tested, and any unverified real Colab, WSL, or Drive behavior in the pull request.
