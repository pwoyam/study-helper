"""One global hotkey: ⌘⇧2 on macOS, Ctrl+Shift+2 on Windows.

register_hotkey returns a handler object; keep it referenced for as long as
the hotkey should stay alive. Raises ImportError/OSError when unavailable.
"""
import sys

HOTKEY_LABEL = "⌘ ⇧ 2" if sys.platform == "darwin" else "Ctrl + Shift + 2"


def register_hotkey(on_capture):
    if sys.platform == "darwin":
        return _register_macos(on_capture)
    if sys.platform.startswith("win"):
        return _register_windows(on_capture)
    raise ImportError(f"global hotkey not supported on {sys.platform}")


def _register_macos(on_capture):
    from quickmachotkey import mask, quickHotKey
    from quickmachotkey.constants import cmdKey, kVK_ANSI_2, shiftKey

    @quickHotKey(virtualKey=kVK_ANSI_2, modifierMask=mask(cmdKey, shiftKey))
    def capture():
        on_capture()

    return capture


def _register_windows(on_capture):
    """RegisterHotKey + a Qt native-event filter for WM_HOTKEY.

    No extra dependency: ctypes talks to user32 directly. The filter runs
    on the GUI thread, so on_capture may touch widgets.
    """
    import ctypes
    from ctypes import wintypes

    from PySide6 import QtCore

    WM_HOTKEY = 0x0312
    MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0002, 0x0004, 0x4000
    VK_2 = 0x32
    HOTKEY_ID = 1

    user32 = ctypes.windll.user32
    if not user32.RegisterHotKey(
            None, HOTKEY_ID, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_2):
        raise OSError("Ctrl+Shift+2 is already taken by another app")

    class _Filter(QtCore.QAbstractNativeEventFilter):
        def nativeEventFilter(self, event_type, message):
            # A hotkey registered with hWnd=NULL arrives as a thread message
            # (Qt may label it "windows_dispatcher_MSG") or, on some Qt
            # builds, as "windows_generic_MSG". Accept both.
            if event_type in (b"windows_generic_MSG",
                              b"windows_dispatcher_MSG"):
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    on_capture()
                    return True, 0
            return False, 0

    app = QtCore.QCoreApplication.instance()
    if app is None:
        user32.UnregisterHotKey(None, HOTKEY_ID)
        raise OSError("no Qt application for the Windows hotkey filter")
    event_filter = _Filter()
    app.installNativeEventFilter(event_filter)

    class _Handler:
        def unregister(self):
            app.removeNativeEventFilter(event_filter)
            user32.UnregisterHotKey(None, HOTKEY_ID)

    return _Handler()
