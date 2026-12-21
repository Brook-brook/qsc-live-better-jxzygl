@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONPATH="
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto dependencies
py -3 -c "import sys;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto try_python
py -3 -m venv .venv || goto failed
goto dependencies
:try_python
python -c "import sys;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto missing
python -m venv .venv || goto failed

:dependencies
"%PY%" -c "import playwright.sync_api, tzdata, win32crypt, pystray, PIL" >nul 2>&1
if errorlevel 1 (
    echo Installing QSC desk dependencies...
    "%PY%" -m pip install -r requirements.txt || goto failed
)
if defined PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH goto launch
"%PY%" -c "from pathlib import Path;from playwright.sync_api import sync_playwright;p=sync_playwright().start();ok=Path(p.chromium.executable_path).is_file();p.stop();raise SystemExit(not ok)" >nul 2>&1
if errorlevel 1 (
    echo Installing Chromium...
    "%PY%" -m playwright install chromium || goto failed
)
:launch
if /i "%~1"=="--check" goto check
start "" ".venv\Scripts\pythonw.exe" -X utf8 "windows_desk.py" || goto failed
goto done
:check
"%PY%" -X utf8 "windows_desk.py" --check || goto failed
:done
popd
exit /b 0

:missing
echo Python 3.11 or newer is required. Install from https://www.python.org/downloads/windows/
:failed
echo Could not start the QSC desk. See README.md for setup help.
popd
if not defined CI pause
exit /b 1
