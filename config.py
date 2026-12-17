import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite"
GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)

# Thinking tokens may count toward the output limit, so keep it generous.
GENERATION = {
    "detailed": {
        "maxOutputTokens": 8192,
        "thinkingConfig": {"thinkingLevel": "MEDIUM"},
    },
    "quick": {
        "maxOutputTokens": 4096,
        "thinkingConfig": {"thinkingLevel": "LOW"},
    },
}

PROMPT_DETAILED = (
    "You are a precise study assistant. Solve the user's question "
    "(often in Persian) step by step with full explanation. "
    "Answer in the language of the question. "
    "Write formulas as plain Unicode text, never LaTeX. "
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
    "If an image is provided, read the question from the image first. "
    "If something is unreadable, say so instead of guessing."
)
