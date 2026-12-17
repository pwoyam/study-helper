# Study Helper

A small macOS app: select part of the screen (or type a question) and get an
answer from Gemini.

## Setup

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python main.py

Requires Python 3.10+. Allow Terminal under
System Settings → Privacy & Security → Screen Recording.

## Use

Enter your Gemini API key on first launch (stored in Keychain).
⌘⇧2 selects a question on screen. Enter sends typed text.

The selected image and typed text are sent to Google's Gemini API.

## Tests

    QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests

## Install (macOS app)

Run `bash build_app.sh`, open `dist/StudyHelper.dmg` and drag the app to
Applications. The app is not notarized: on first launch allow it under
System Settings → Privacy & Security, then grant Screen Recording.
