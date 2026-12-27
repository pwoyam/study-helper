import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# In a PyInstaller bundle __file__ lives inside the app; a .env next to the
# executable is the only user-writable place, so look there too.
_HERE = Path(sys.executable).parent if getattr(sys, "frozen", False) \
    else Path(__file__).parent
load_dotenv(_HERE / ".env")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite"
GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)
