import httpx

import agent
from config import GEMINI_API_KEY, GEMINI_ENDPOINT, GEMINI_MODEL

# Friendly Persian errors: "title\nhint". Raw server bodies (HTML error
# pages, JSON dumps) are never shown to the user.
HTTP_ERRORS = {
    400: ("درخواست پذیرفته نشد",
          "احتمالاً کلید API اشتباه است. در تنظیمات کلید را بررسی کنید."),
    401: ("کلید API معتبر نیست",
          "کلید را در تنظیمات دوباره وارد کنید."),
    403: ("دسترسی کلید API رد شد",
          "کلید ممکن است محدود شده باشد یا برای این منطقه فعال نباشد. "
          "در Google AI Studio وضعیت کلید را بررسی کنید."),
    404: ("مدل پیدا نشد",
          f"مدل {GEMINI_MODEL} در دسترس نیست؛ برنامه را به‌روز کنید."),
    429: ("سقف درخواست‌ها پر شده است",
          "کمی صبر کنید و دوباره بپرسید."),
    500: ("سرور Gemini خطا داد",
          "مشکل از سمت Google است؛ چند لحظه بعد دوباره تلاش کنید."),
    503: ("Gemini موقتاً در دسترس نیست",
          "سرورها شلوغ‌اند؛ چند لحظه بعد دوباره تلاش کنید."),
}
DEFAULT_ERROR = ("پاسخ گرفته نشد",
                 "دوباره تلاش کنید؛ اگر ادامه داشت کلید API را بررسی کنید.")


class GeminiError(Exception):
    """User-facing error: str(exc) is 'title' or 'title\\nhint' in Persian."""

    def __init__(self, title, hint=""):
        self.title = title
        self.hint = hint
        super().__init__(f"{title}\n{hint}" if hint else title)


def _error_for_status(status):
    title, hint = HTTP_ERRORS.get(status, DEFAULT_ERROR)
    return GeminiError(title, hint)


def _error_from_response(resp):
    """Map a non-200 response to a friendly error (never the raw body).

    A 400 FAILED_PRECONDITION / "User location is not supported" is Google
    refusing the caller's region, not a wrong API key, so it gets its own
    message. Only `error.status` and `error.message` are read; the payload
    itself is never shown.
    """
    status_code = resp.status_code
    status, message = "", ""
    try:
        payload = resp.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            status = str(error.get("status") or "")
            message = str(error.get("message") or "")
    lowered = message.lower()
    if status_code == 400 and (
            status.upper() == "FAILED_PRECONDITION"
            or "location is not supported" in lowered
            or "user location" in lowered):
        return GeminiError(
            "Gemini در منطقهٔ شما در دسترس نیست",
            "Google سرویس Gemini را از کشور/منطقهٔ فعلی شما ارائه نمی‌دهد "
            "(ایران جزو مناطق پشتیبانی‌شده نیست). اگر VPN یا پروکسی دارید، "
            "اتصال آن را به یک منطقهٔ پشتیبانی‌شده بررسی کنید.")
    return _error_for_status(status_code)


class GeminiClient:
    def __init__(
        self,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.api_key = (api_key or GEMINI_API_KEY).strip()
        if not self.api_key:
            raise GeminiError(
                "کلید API تنظیم نشده است",
                "در تنظیمات برنامه کلید Gemini را وارد کنید.")
        try:
            self._http = httpx.Client(timeout=90.0, transport=transport)
        except (ImportError, ValueError, TypeError) as exc:
            # e.g. a system/env SOCKS proxy without socksio, or socks://
            raise GeminiError(
                "اتصال به Gemini برقرار نشد",
                "پروکسی دستگاه (مثل socks5) درست تنظیم نشده یا پشتیبانی "
                "نمی‌شود. تنظیمات پروکسی/VPN را بررسی کنید و برنامه را "
                "دوباره باز کنید.") from exc

    def ask(
        self,
        image_png: bytes | None = None,
        text: str = "",
        mode: str = "explain",
        context=(),
    ) -> str:
        """Answer one exam question. context = prior (question, answer) pairs."""
        return self._post(agent.build_request(mode, text, image_png, context))

    def _post(self, payload: dict) -> str:
        try:
            resp = self._http.post(
                GEMINI_ENDPOINT,
                headers={"x-goog-api-key": self.api_key},
                json=payload,
            )
        except httpx.TimeoutException as exc:
            raise GeminiError(
                "پاسخ بیش از حد طول کشید",
                "اتصال اینترنت را بررسی کنید و دوباره بپرسید.") from exc
        except httpx.HTTPError as exc:
            raise GeminiError(
                "اتصال به Gemini برقرار نشد",
                "اینترنت را بررسی کنید و دوباره تلاش کنید.") from exc

        if resp.status_code != 200:
            # Never surface resp.text: Google may return a raw HTML page.
            raise _error_from_response(resp)

        try:
            data = resp.json()
        except ValueError as exc:
            raise GeminiError(
                "پاسخ قابل خواندن نبود",
                "دوباره بپرسید.") from exc

        return self._extract_text(data)

    @staticmethod
    def _extract_text(data: dict) -> str:
        candidates = data.get("candidates") or []
        if not candidates:
            raise GeminiError(
                "مدل پاسخی نداد",
                "سؤال را واضح‌تر بنویسید یا دوباره انتخاب کنید.")

        candidate = candidates[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(
            p.get("text", "") for p in parts if not p.get("thought")
        ).strip()

        if not text:
            if candidate.get("finishReason") == "MAX_TOKENS":
                raise GeminiError(
                    "پاسخ به سقف طول رسید",
                    "مدل پیش از نوشتن جواب تمام شد؛ سؤال را کوتاه‌تر بپرسید "
                    "یا دوباره تلاش کنید.")
            raise GeminiError(
                "مدل متنی تولید نکرد",
                "دوباره تلاش کنید یا سؤال را جور دیگری بپرسید.")
        if candidate.get("finishReason") == "MAX_TOKENS":
            text += "\n\n⚠️ پاسخ به سقف طول رسید و ناقص است."
        return text
