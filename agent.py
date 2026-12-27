"""Exam-answer agent logic: modes, question-type detection, prompt building.

Pure Python (no Qt, no network) so it is cheap to run and easy to test.
The agent has exactly one job: answer exam questions. Every prompt below
keeps it on that job.
"""
import base64
import re

# Canonical modes. Legacy names from v1 map onto them.
MODES = ("answer", "explain", "steps")
ALIASES = {"quick": "answer", "detailed": "explain"}

# Generation settings per mode. Thinking tokens may count toward the output
# limit, so the limits stay generous; answer-only stays fast and cheap.
GENERATION = {
    "answer": {"maxOutputTokens": 2048, "thinkingConfig": {"thinkingLevel": "LOW"}},
    "explain": {"maxOutputTokens": 8192, "thinkingConfig": {"thinkingLevel": "MEDIUM"}},
    "steps": {"maxOutputTokens": 8192, "thinkingConfig": {"thinkingLevel": "MEDIUM"}},
}

MAX_CONTEXT_TURNS = 4  # follow-up memory: last question/answer pairs

SYSTEM = (
    "You are an exam-answer agent. Your only job is answering exam and "
    "homework questions (often in Persian) correctly and fast. "
    "Answer in the language of the question. "
    "Write formulas as plain Unicode text, never LaTeX. "
    "If an image is provided, read the question from the image first; "
    "if it contains several questions, answer all of them in order. "
    "Never invent facts: if the question is unreadable, incomplete, or you "
    "are genuinely unsure, say so briefly instead of guessing silently."
)

_TYPE_GUIDANCE = {
    "multiple_choice": (
        "This looks like a multiple-choice question: name the correct option "
        "(letter and its text) and briefly rule out the distractors."
    ),
    "math": (
        "This looks like a math/physics/chemistry problem: show the key "
        "formula, substitute the numbers, and give the final value with units."
    ),
    "language": (
        "This looks like a language question: give the correct form/meaning "
        "and one short example if it helps."
    ),
    "code": (
        "This looks like a programming question: give the correct output or "
        "the minimal correct code, then one line on why."
    ),
    "descriptive": (
        "This looks like a descriptive/essay question: structure the answer "
        "with the key points an examiner looks for."
    ),
    "unknown": "First work out what kind of question this is, then answer it.",
}

_MODE_FORMAT = {
    "answer": (
        "Format: ONLY the final answer — the correct option, value, or a very "
        "short phrase. No explanation, no steps, no extra text. "
        "Exception: if you are unsure or the question is unreadable, output "
        "your best answer followed by '⚠️' and a few words on why."
    ),
    "explain": (
        "Format: start with the direct answer on its own first line, prefixed "
        "with '✅ پاسخ: '. Then a short explanation (a few lines) of why it is "
        "correct. End with a confidence note only if you are not fully sure: "
        "'⚠️ اطمینان: ...' saying what is uncertain."
    ),
    "steps": (
        "Format: start with the direct answer on its own first line, prefixed "
        "with '✅ پاسخ: '. Then solve it step by step in numbered steps, each "
        "step one idea, so a student can follow and reproduce it in an exam. "
        "End with a confidence note only if you are not fully sure: "
        "'⚠️ اطمینان: ...' saying what is uncertain."
    ),
}

_OPTION_RE = re.compile(
    r"(?:^|\n)\s*(?:[الفبجد]|[abcdABCD]|[۱-۴1-4])\s*[).\-ـ:]", re.MULTILINE)
_MATH_RE = re.compile(
    r"[=+\-×÷*/^√∫∑π≤≥≠]|معادله|مشتق|انتگرال|احتمال|مثلث|زاویه|مساحت|محیط|"
    r"سرعت|شتاب|نیرو|ولتاژ|جریان|مول|جرم|حجم|توان|لگاریتم|sin|cos|tan|log")
_CODE_RE = re.compile(
    r"```|def |class |print\(|for\s+\w+\s+in|#include|function\s|console\.|"
    r"خروجی (?:برنامه|کد)|کدنویسی|الگوریتم")
_LANGUAGE_RE = re.compile(
    r"ترجمه|معنی|مترادف|متضاد|گرامر|grammar|translate|meaning of|"
    r"جای خالی|کلمهٔ? مناسب|املا")
_DESCRIPTIVE_RE = re.compile(
    r"توضیح دهید|شرح دهید|بیان کنید|نام ببرید|تعریف کنید|علت|چرا|"
    r"مقایسه کنید|بحث کنید|explain|describe|discuss")


def normalize_mode(mode: str) -> str:
    mode = ALIASES.get(mode, mode)
    return mode if mode in MODES else "explain"


def detect_question_type(text: str) -> str:
    """Cheap local heuristic; image questions are classified by the model."""
    text = (text or "").strip()
    if not text:
        return "unknown"
    if len(_OPTION_RE.findall(text)) >= 3:
        return "multiple_choice"
    if _CODE_RE.search(text):
        return "code"
    if _MATH_RE.search(text):
        return "math"
    if _LANGUAGE_RE.search(text):
        return "language"
    if _DESCRIPTIVE_RE.search(text) or len(text) > 120:
        return "descriptive"
    return "unknown"


def build_instruction(mode: str, text: str = "", follow_up: bool = False) -> str:
    """The instruction block prepended to the user's question."""
    mode = normalize_mode(mode)
    lines = [_TYPE_GUIDANCE[detect_question_type(text)], _MODE_FORMAT[mode]]
    if follow_up:
        lines.append(
            "This is a follow-up about the previous question/answer in this "
            "conversation: keep that context and answer only what is asked now."
        )
    return "\n".join(lines)


def build_contents(mode, text="", image_png=None, context=()):
    """Gemini `contents` for one ask, with follow-up context as prior turns.

    context: iterable of (question, answer) pairs, oldest first. Only the
    last MAX_CONTEXT_TURNS pairs are sent, to bound cost and latency.
    """
    contents = []
    for question, answer in list(context)[-MAX_CONTEXT_TURNS:]:
        contents.append({"role": "user", "parts": [{"text": question}]})
        contents.append({"role": "model", "parts": [{"text": answer}]})
    instruction = build_instruction(mode, text, follow_up=bool(contents))
    prompt = f"{instruction}\n\nQuestion: {text}" if text else instruction
    parts = [{"text": prompt}]
    if image_png:
        data = base64.b64encode(image_png).decode("ascii")
        parts.append({"inline_data": {"mime_type": "image/png", "data": data}})
    contents.append({"role": "user", "parts": parts})
    return contents


def build_request(mode, text="", image_png=None, context=()):
    """Full Gemini generateContent payload for one ask."""
    mode = normalize_mode(mode)
    return {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": build_contents(mode, text, image_png, context),
        "generationConfig": GENERATION[mode],
    }
