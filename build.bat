@echo off
setlocal
cd /d "%~dp0"
title Build PDFMaker.exe

echo ============================================
echo  Building PDFMaker.exe
echo ============================================
echo.

rem --- Find Python (py launcher preferred, then python on PATH) ---
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo [ERROR] Python was not found.
    echo Install Python 3.11 or newer from https://www.python.org/downloads/
    echo IMPORTANT: tick "Add python.exe to PATH" during installation,
    echo then double-click build.bat again.
    echo.
    pause
    exit /b 1
)
echo Using Python:
%PY% --version
echo.

rem --- Create a clean build environment (only first time) ---
if not exist ".venv\Scripts\python.exe" (
    echo Creating build environment .venv ...
    %PY% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Could not create the virtual environment.
        pause
        exit /b 1
    )
)

echo Installing dependencies (PyInstaller, Pillow, reportlab, pywebview) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install pyinstaller pillow reportlab pywebview
if errorlevel 1 (
    echo [ERROR] Dependency installation failed. Check your internet connection.
    pause
    exit /b 1
)
echo.

rem --- Build the single-file exe (icon used if present) ---
set "ICON="
if exist "icon.ico" set "ICON=--icon icon.ico"
echo Building dist\PDFMaker.exe ... this can take a minute.
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name PDFMaker --collect-all webview %ICON% pdfmaker.py
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed. See the messages above.
    pause
    exit /b 1
)

echo.
echo ============================================
echo  DONE:  %~dp0dist\PDFMaker.exe
echo ============================================
echo Double-click PDFMaker.exe to run it. It opens in its own app window.
echo You can copy the exe anywhere - it needs no other files.
echo.
pause
endlocal
