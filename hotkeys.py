"""Global hotkeys via the macOS Carbon API (independent of keyboard layout)."""
from quickmachotkey import mask, quickHotKey
from quickmachotkey.constants import controlKey, kVK_ANSI_P, optionKey, shiftKey


def register_hotkeys(on_detailed, on_quick):
    """Register ⌃⌥P and ⌃⌥⇧P. Keep the returned handlers referenced."""

    @quickHotKey(virtualKey=kVK_ANSI_P, modifierMask=mask(controlKey, optionKey))
    def detailed():
        on_detailed()

    @quickHotKey(
        virtualKey=kVK_ANSI_P,
        modifierMask=mask(controlKey, optionKey, shiftKey),
    )
    def quick():
        on_quick()

    return detailed, quick
