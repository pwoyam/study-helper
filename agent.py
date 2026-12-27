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

# Question kinds the agent recognises, and their short Persian chips.
TYPE_LABELS = {
    "multiple_choice": "تستی",
    "math": "ریاضی",
    "code": "کد",
    "language": "زبان",
    "descriptive": "تشریحی",
}
# The model reports the type of image questions (which have no text for the
# local heuristic) as a machine-readable tag at the end of its answer.
_TYPE_TAG_RE = re.compile(r"\[\[\s*type\s*:\s*([\w\-]+)\s*\]\]", re.IGNORECASE)
_TAG_ALIASES = {
    "multiple_choice": "multiple_choice", "multiple-choice": "multiple_choice",
    "multiplechoice": "multiple_choice", "mcq": "multiple_choice", "تستی": "multiple_choice",
    "math": "math", "ریاضی": "math",
    "code": "code", "programming": "code", "کد": "code",
    "language": "language", "زبان": "language",
    "descriptive": "descriptive", "essay": "descriptive", "تشریحی": "descriptive",
}

SYSTEM = (
    "You are an exam-answer agent. Your only job is answering exam and "
    "homework questions (often in Persian) correctly and fast. "
    "Answer in the language of the question. "
    "Write formulas as plain Unicode text, never LaTeX. "
    "Put any code or code snippet inside a fenced code block (triple "
    "backticks, with the language), and never output raw HTML. "
    "If an image is provided, read the question from the image first; "
    "if it contains several questions, answer all of them in order. "
    "Never invent facts: if the question is unreadable, incomplete, or you "
    "are genuinely unsure, say so briefly instead of guessing silently. "
    "After the answer itself, on a separate final line, write exactly one "
    "machine tag of the form [[type: KEY]] where KEY is one of: "
    "multiple_choice, math, code, language, descriptive. "
    "The tag is metadata, not part of the answer; write nothing after it."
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
        "short phrase. No explanation, no steps, no extra text besides the "
        "required [[type: ...]] tag line. "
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

# An option marker: a Persian/Latin letter or a small number at a word
# start, followed by ) . - : ـ. A dot between digits (2.5) is a decimal, not
# an option.
_OPTION_RE = re.compile(
    r"(?:^|\s)(?:الف|ب|ج|د|[a-dA-D]|[۱-۴1-4])\s*"
    r"(?:[):ـ\-]|\.(?!\d))")
_OPTION_HINT_RE = re.compile(
    r"کدام گزینه|گزینهٔ? (?:درست|صحیح)|which (?:option|of the following)|"
    r"choose the (?:correct|right)", re.IGNORECASE)
# Math operators count only between two numbers (so "state-of-the-art" is
# not math), and keywords are matched as whole words / with a ZWNJ guard so
# "می‌توان", "since" (sin) or "biology" (log) do not trigger math.
_DIGITS = r"0-9۰-۹٠-٩"
_MATH_RE = re.compile(
    r"[=^×÷√∫∑π≤≥≠]"
    rf"|(?<=[{_DIGITS}])\s*[+\-*/]\s*(?=[{_DIGITS}])"
    r"|(?<![\w\u200c\u200d])توان(?!\w)"
    r"|(?<![A-Za-z])(?:sin|cos|tan|log)(?![A-Za-z])"
    r"|معادله|مشتق|انتگرال|احتمال|مثلث|زاویه|مساحت|محیط|"
    r"سرعت|شتاب|نیرو|ولتاژ|جریان|مول|جرم|حجم|لگاریتم")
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
    options = len(_OPTION_RE.findall(text))
    if options >= 3 or (options >= 2 and _OPTION_HINT_RE.search(text)):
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


def type_label(question_type: str) -> str:
    """Short Persian chip text for a question type ('' when unknown)."""
    return TYPE_LABELS.get(question_type or "", "")


def split_type_tag(text: str):
    """Pull the model's trailing [[type: KEY]] tag out of an answer.

    Returns (clean_answer, question_type_or_None). The tag is always removed
    so it never reaches the answer card, history or clipboard.
    """
    text = text or ""
    reported = None
    for match in reversed(list(_TYPE_TAG_RE.finditer(text))):
        key = match.group(1).strip().lower()
        if key in _TAG_ALIASES:
            reported = _TAG_ALIASES[key]
            break
    clean = _TYPE_TAG_RE.sub("", text)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return clean, reported


def _leading_code_block(lines):
    """Content of a fenced code block that starts the answer, else None."""
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index >= len(lines):
        return None
    first = lines[index].strip()
    if not first.startswith("```"):
        return None
    fence = first[:len(first) - len(first.lstrip("`"))]
    rest = first[len(fence):]
    if rest.endswith(fence) and rest[:-len(fence)].strip():
        return rest[:-len(fence)].strip()
    body = []
    for line in lines[index + 1:]:
        if line.strip().startswith(fence):
            break
        body.append(line)
    code = "\n".join(body).strip("\n")
    return code or None


def direct_answer(text: str) -> str:
    """The one-line direct answer from an answer card (for «کپی پاسخ»)."""
    lines = (text or "").splitlines()
    code = _leading_code_block(lines)
    if code:
        return code
    for line in lines:
        line = line.strip()
        if not line:
            continue
        line = re.sub(r"^#{1,6}\s*", "", line)
        line = re.sub(r"^[✅✔✓⚠\ufe0f👉]+\s*", "", line)
        line = re.sub(r"^(?:[-*•]\s+)", "", line)
        line = re.sub(
            r"^\*{0,2}\s*(?:پاسخ|answer)\s*:\s*\*{0,2}\s*", "", line,
            flags=re.IGNORECASE)
        line = line.strip().strip("*`").strip()
        if line:
            return line
    return ""


def build_instruction(mode: str, text: str = "",
                      follow_up: bool = False,
                      question_type: str = "unknown") -> str:
    """The instruction block prepended to the user's question."""
    mode = normalize_mode(mode)
    if question_type not in _TYPE_GUIDANCE or question_type == "unknown":
        question_type = detect_question_type(text)
    lines = [_TYPE_GUIDANCE[question_type], _MODE_FORMAT[mode]]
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
    if image_png and contents:
        instruction += (
            "\nThe attached image is the original question from the first "
            "turn of this conversation."
        )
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
