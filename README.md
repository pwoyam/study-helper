# Study Helper

A small macOS app: select part of the screen (or type a question) and get an
answer from Gemini.

## Setup

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    cp -n .env.example .env   # then put your API key in .env
    .venv/bin/python main.py

Requires Python 3.10+. Allow Terminal under
System Settings → Privacy & Security → Screen Recording.

## Shortcuts

| Keys  | Action                          |
|-------|---------------------------------|
| ⌃⌥P   | Select a region, detailed answer |
| ⌃⌥⇧P  | Select a region, short answer    |
| ⌘↩    | Send typed question (detailed)   |
| ⌘⇧↩   | Send typed question (short)      |

The selected image and typed text are sent to Google's Gemini API.

## Tests

    QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests
