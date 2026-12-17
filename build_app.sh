#!/bin/bash
# Builds "dist/Study Helper.app" (unsigned, for local testing).
set -euo pipefail
cd "$(dirname "$0")"
.venv/bin/python -m pip install -q 'pyinstaller>=6,<7'
.venv/bin/pyinstaller --noconfirm --windowed --name "Study Helper" \
  --collect-submodules keyring --collect-all quickmachotkey main.py
open dist
