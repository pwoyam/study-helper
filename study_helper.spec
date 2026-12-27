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

hidden = [
    "socksio",
    "keyring.backends.macOS", "keyring.backends.Windows",
    "keyring.backends.SecretService", "keyring.backends.chainer",
    "keyring.backends.libsecret", "keyring.backends.fail",
    "keyring.backends.null",
]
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

if sys.platform == "darwin":
    # Standard .app bundle (onedir): fast start, proper bundle layout.
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="StudyHelper",
        debug=False,
        strip=False,
        upx=False,
        console=False,
        icon=icon,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="StudyHelper",
    )
    app = BUNDLE(
        coll,
        name="Study Helper.app",
        icon=icon,
        bundle_identifier="com.pwoyam.studyhelper",
        info_plist={
            "NSHighResolutionCapable": True,
            "LSUIElement": False,
            "CFBundleShortVersionString": "2.0.0",
            "CFBundleVersion": "2.0.0",
        },
    )
else:
    # Single-file windowed .exe for Windows.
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
