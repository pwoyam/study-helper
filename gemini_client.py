import base64

import httpx

from config import (
    GEMINI_API_KEY, GEMINI_ENDPOINT, GEMINI_MODEL, GENERATION,
    PROMPT_DETAILED, PROMPT_QUICK,
)

HTTP_HINTS = {
    400: "درخواست نامعتبر است (یا API key اشتباه است).",
    401: "API key معتبر نیست.",
    403: "این API key دسترسی لازم را ندارد.",
    404: f"مدل {GEMINI_MODEL} پیدا نشد.",
    429: "سقف درخواست‌ها پر شده است. کمی بعد دوباره امتحان کنید.",
}


class GeminiError(Exception):
    pass


class GeminiClient:
    def __init__(
        self,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.api_key = (api_key or GEMINI_API_KEY).strip()
        if not self.api_key:
            raise GeminiError("GEMINI_API_KEY در فایل .env تنظیم نشده است.")
        self._http = httpx.Client(timeout=90.0, transport=transport)

    def ask(
        self,
        image_png: bytes | None = None,
        text: str = "",
        mode: str = "detailed",
    ) -> str:
        prompt = PROMPT_QUICK if mode == "quick" else PROMPT_DETAILED
        if text:
            prompt = f"{prompt}\n\nQuestion: {text}"
        parts = [{"text": prompt}]

        if image_png:
            data = base64.b64encode(image_png).decode("ascii")
            parts.append({"inline_data": {"mime_type": "image/png", "data": data}})

        return self._post({
            "contents": [{"parts": parts}],
            "generationConfig": GENERATION["quick" if mode == "quick" else "detailed"],
        })

    def _post(self, payload: dict) -> str:
        try:
            resp = self._http.post(
                GEMINI_ENDPOINT,
                headers={"x-goog-api-key": self.api_key},
                json=payload,
            )
        except httpx.TimeoutException as exc:
            raise GeminiError("پاسخ Gemini بیش از حد طول کشید.") from exc
        except httpx.HTTPError as exc:
            raise GeminiError(f"خطای شبکه: {exc}") from exc

        if resp.status_code != 200:
            hint = HTTP_HINTS.get(resp.status_code, "سرور Gemini خطا داد.")
            raise GeminiError(f"{hint}\n({resp.status_code}) {resp.text[:300]}")

        try:
            data = resp.json()
        except ValueError as exc:
            raise GeminiError("پاسخ Gemini قابل خواندن نبود.") from exc

        return self._extract_text(data)

    @staticmethod
    def _extract_text(data: dict) -> str:
        candidates = data.get("candidates") or []
        if not candidates:
            reason = data.get("promptFeedback", {}).get("blockReason", "نامشخص")
            raise GeminiError(f"مدل پاسخی نداد (دلیل: {reason}).")

        candidate = candidates[0]
        parts = candidate.get("content", {}).get("parts", [])
        text = "".join(
            p.get("text", "") for p in parts if not p.get("thought")
        ).strip()
        reason = candidate.get("finishReason", "")

        if not text:
            raise GeminiError(f"مدل متنی تولید نکرد (دلیل: {reason or 'نامشخص'}).")
        if reason == "MAX_TOKENS":
            text += "\n\n⚠️ پاسخ به سقف طول رسید و ناقص است."
        return text
