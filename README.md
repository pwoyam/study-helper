# Study Helper — دستیار پاسخ امتحانی

یک پنجرهٔ کوچک برای مک و ویندوز: دور سؤال امتحانی روی صفحه کادر بکشید یا آن را
تایپ کنید؛ ایجنت نوع سؤال (تستی، تشریحی، ریاضی، زبان، کدنویسی) را تشخیص می‌دهد
و اول پاسخ مستقیم را می‌دهد.

A small macOS + Windows app: drag a box around an exam question on screen (or
type it) and an agent detects the question type (multiple choice, descriptive,
math, language, code) and answers — direct answer first.

## امکانات جدید / Highlights

- **تراشهٔ نوع سؤال** — ایجنت نوع سؤال را روی صفحه نشان می‌دهد: «تستی»، «ریاضی»،
  «کد»، «زبان» یا «تشریحی» (برای سؤال‌های تصویری، مدل نوع را برمی‌گرداند).
- **کپی سریع** — «کپی پاسخ» فقط خط پاسخ مستقیم را کپی می‌کند؛ «کپی جواب» کل
  پاسخ و توضیح را.
- **پیش‌نمایش تصویر** — بعد از کادرکشی، یک تراشهٔ کوچک از تصویر سؤال کنار
  برچسب نوع سؤال می‌ماند تا بدانید جواب از کدام تصویر آمده است.
- **پنجرهٔ همیشه رو بالا** — با دکمهٔ سنجاق در نوار بالا می‌شود چسبیدن پنجره به
  بالای همهٔ پنجره‌ها را خاموش/روشن کرد (پیش‌فرض: روشن).
- **طراحی الهام‌گرفته از zzodrive** — گوشه‌های نرم، کارت‌های سفید، پنل شیشه‌ای
  و پس‌زمینهٔ گرادیانی ظریف در تم روشن و تیره (مطابق سیستم)، بدون انیمیشن یا
  تایمر سنگین.
- **متن فارسی راست‌به‌چپ + کد/ریاضی چپ‌به‌راست** — هر بلوک جهت خودش را
  خودکار می‌گیرد و placeholder هم راست‌چین است.

## حالت‌های پاسخ / Answer modes

- **فقط جواب** — فقط پاسخ نهایی، بدون توضیح؛ سریع‌ترین حالت.
- **جواب + توضیح** — پاسخ مستقیم در خط اول، بعد توضیح کوتاه چرایی.
- **قدم‌به‌قدم** — پاسخ مستقیم، بعد حل مرحله‌ای قابل بازتولید در امتحان.

اگر مدل مطمئن نباشد یا سؤال خوانا نباشد، با ⚠️ هشدار می‌دهد و حدس بی‌صدا نمی‌زند.
بعد از هر پاسخ می‌توانید سؤال پیگیری بپرسید (زمینه حفظ می‌شود) یا با «سؤال جدید»
از اول شروع کنید. «ساده‌تر بگو»، «کپی پاسخ»، «کپی جواب»، تاریخچه و دکمهٔ سنجاق
(همیشه رو بالا) هم هستند.

## استفاده / Use

1. در اولین اجرا کلید Gemini را وارد کنید (از
   [Google AI Studio](https://aistudio.google.com/apikey) بگیرید). کلید در
   Keychain مک / Credential Manager ویندوز ذخیره می‌شود.
2. میانبر سراسری: **⌘⇧2** در مک، **Ctrl+Shift+2** در ویندوز — صفحه تیره می‌شود،
   دور سؤال کادر بکشید (Esc لغو می‌کند). یا سؤال را تایپ و Enter بزنید.
3. برنامه در نوار منو/سینی سیستم می‌ماند؛ بستن پنجره آن را نمی‌بندد.

تصویر و متن سؤال برای پاسخ به API گوگل (Gemini) فرستاده می‌شوند؛ اطلاعات
خصوصی را انتخاب نکنید. The selected image and typed text are sent to
Google's Gemini API.

## نصب / Install

### Windows
`StudyHelper.exe` را از بخش Releases/Artifacts بگیرید و اجرا کنید؛ نصب لازم
نیست. اگر SmartScreen هشدار داد: **More info → Run anyway** (برنامه امضای
دیجیتال ندارد).

### macOS
`StudyHelper.dmg` را باز کنید و برنامه را به Applications بکشید. برنامه
notarize نشده است: در اولین اجرا در System Settings → Privacy & Security
اجازه بدهید و مجوز Screen Recording را فعال کنید.

### از سورس / From source (Python 3.10+)

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip
    .venv/bin/python main.py                    # Windows: .venv\Scripts\python main.py

در مک برای گرفتن تصویر از ترمینال، مجوز Screen Recording را به Terminal بدهید.
کلید را می‌توانید به‌جای داخل برنامه در فایل `.env` کنار برنامه هم بگذارید
(`GEMINI_API_KEY=...`، نمونه در `.env.example`).

## ساخت نسخهٔ اجرایی / Build

- Windows: `build_windows.bat` → `dist\StudyHelper.exe`
- macOS: `bash build_app.sh` → `dist/StudyHelper.dmg`
- GitHub Actions (`.github/workflows/build.yml`) هر دو را روی
  windows-latest و macos-latest می‌سازد و به‌صورت artifact منتشر می‌کند.

## تست / Tests

    QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests

## ساختار / Layout

- `agent.py` — منطق ایجنت: حالت‌ها، تشخیص نوع سؤال، استخراج تگ نوع از پاسخ مدل،
  استخراج پاسخ مستقیم برای «کپی پاسخ»، ساخت پرامپت و زمینهٔ پیگیری
  (بدون Qt و شبکه، کاملاً تست‌پذیر).
- `answer_window.py` — پنجرهٔ کوچک ۴۰۰×۵۸۰ با طراحی اپلی برگرفته از zzodrive،
  تم روشن/تیره مطابق سیستم، نوار سنجاق (pin)، تراشهٔ نوع سؤال و تراشهٔ تصویر.
- `capture.py` — انتخاب ناحیه از صفحه با اورلی Qt (هر دو سیستم‌عامل).
- `hotkeys.py` — میانبر سراسری: Carbon در مک، RegisterHotKey در ویندوز
  (پیام‌های windows_generic_MSG و windows_dispatcher_MSG).
- `gemini_client.py` / `keystore.py` / `history.py` — کلاینت Gemini، ذخیرهٔ
  امن کلید و تاریخچهٔ محلی با نوع سؤال (تصویرها ذخیره نمی‌شوند).
