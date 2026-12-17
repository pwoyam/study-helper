import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)

# ⌘P = تشریحی  |  ⌘⇧P = تستی
HOTKEY_DETAILED = "<cmd>+p"
HOTKEY_QUICK = "<cmd>+<shift>+p"

PROMPT_DETAILED = (
    "You are a precise study assistant. Solve the user's question "
    "(often in Persian) step by step with full explanation. "
    "If an image is provided, read the question from the image first. "
    "If the image contains multiple questions, answer all of them. "
    "If something is unreadable, say so instead of guessing."
)

PROMPT_QUICK = (
    "You are a precise study assistant. The user has a multiple-choice "
    "or short-answer question (often in Persian). "
    "Reply with ONLY the correct option letter/word or the final answer "
    "in one word or a very short phrase. "
    "Do NOT explain. Do NOT show steps. Do NOT add any extra text. "
    "If the image contains multiple questions, output one short answer "
    "per line in order. "
    "If an image is provided, read the question from the image first."
)
