import base64
import io

import httpx
from PIL import Image

from config import (
    GEMINI_API_KEY, GEMINI_ENDPOINT, PROMPT_DETAILED, PROMPT_QUICK,
)


class GeminiError(Exception):
    pass


class GeminiClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = (api_key or GEMINI_API_KEY).strip()
        if not self.api_key:
            raise GeminiError("GEMINI_API_KEY تنظیم نشده است.")

    @staticmethod
    def _encode_image(image: Image.Image) -> tuple[str, str]:
        buf = io.BytesIO()
        image.save(buf, format="PNG", optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return "image/png", b64

    def _post(self, payload: dict) -> str:
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(
                    GEMINI_ENDPOINT, headers=headers, json=payload
                )
        except httpx.HTTPError as exc:
            raise GeminiError(f"خطای شبکه: {exc}") from exc

        if resp.status_code != 200:
            raise GeminiError(
                f"Gemini API خطا داد ({resp.status_code}): {resp.text[:500]}"
            )

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise GeminiError(
                f"پاسخی از مدل دریافت نشد. {str(data)[:500]}"
            )

        parts = candidates[0].get("content", {}).get("parts", [])
        text = "\n".join(
            p.get("text", "") for p in parts if "text" in p
        ).strip()

        if not text:
            raise GeminiError("مدل پاسخی متنی تولید نکرد.")
        return text

    def ask(
        self,
        image: Image.Image | None = None,
        text: str = "",
        mode: str = "detailed",
    ) -> str:
        prompt = PROMPT_QUICK if mode == "quick" else PROMPT_DETAILED

        parts = []
        if text:
            parts.append({"text": f"{prompt}\n\nQuestion: {text}"})
        else:
            parts.append({"text": prompt})

        if image is not None:
            mime_type, b64 = self._encode_image(image)
            parts.append(
                {"inline_data": {"mime_type": mime_type, "data": b64}}
            )

        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": 0.0 if mode == "quick" else 0.2,
                "maxOutputTokens": 128 if mode == "quick" else 2048,
            },
        }
        return self._post(payload)
