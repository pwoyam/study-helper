# PyInstaller spec: one windowed app for macOS and Windows.
# Build:  pyinstaller --noconfirm study_helper.spec
import sys
from pathlib import Path

root = Path(SPECPATH)
icon = None
for candidate in ("build/icon.icns", "build/icon.ico", "build/icon.png"):
    if (root / candidate).exists():
        icon = str(root / candidate)
        break

hidden = ["keyring.backends.macOS", "keyring.backends.Windows",
          "keyring.backends.SecretService", "keyring.backends.chainer"]
if sys.platform == "darwin":
    hidden += ["quickmachotkey", "quickmachotkey.constants"]

a = Analysis(
    ["main.py"],
    pathex=[str(root)],
    binaries=[],
    datas=[],
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "PIL"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="StudyHelper",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=icon,
)
if sys.platform == "darwin":
    app = BUNDLE(
        exe,
        name="Study Helper.app",
        icon=icon,
        bundle_identifier="com.pwoyam.studyhelper",
        info_plist={
            "NSHighResolutionCapable": True,
            "LSUIElement": False,
        },
    )
