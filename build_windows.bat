@echo off
rem Builds dist\StudyHelper.exe (single file, no console window).
setlocal
cd /d "%~dp0"
if not exist .venv py -3 -m venv .venv
.venv\Scripts\python -m pip install -q -r requirements.txt -r requirements-build.txt
if not exist build mkdir build
set QT_QPA_PLATFORM=offscreen
.venv\Scripts\python assets\make_icon.py build\icon.ico
.venv\Scripts\pyinstaller --noconfirm study_helper.spec
echo.
echo Done: dist\StudyHelper.exe
