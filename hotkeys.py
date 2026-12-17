"""One global hotkey via the macOS Carbon API (layout independent)."""
from quickmachotkey import mask, quickHotKey
from quickmachotkey.constants import cmdKey, kVK_ANSI_2, shiftKey


def register_hotkey(on_capture):
    """Register ⌘⇧2. Keep the returned handler referenced."""

    @quickHotKey(virtualKey=kVK_ANSI_2, modifierMask=mask(cmdKey, shiftKey))
    def capture():
        on_capture()

    return capture
