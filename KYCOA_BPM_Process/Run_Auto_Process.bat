@echo off
title KYCOA BPM Auto-Processor (Conservative Zero-Leak)
color 0B
echo ============================================================================
echo        KYCOA BPM ALL-IN-ONE AUTO-PROCESSOR (ZERO-LEAK EDITION)
echo ============================================================================
echo.

REM 1. Verify Chrome Remote Debugging Port 9222 is open
powershell -NoProfile -Command "try { $null = Invoke-RestMethod -Uri 'http://127.0.0.1:9222/json/list' -TimeoutSec 2; exit 0 } catch { exit 1 }"
if %errorlevel% neq 0 (
    echo [!] Chrome Debug Port 9222 is not open yet.
    echo [*] Launching Chrome Debug on port 9222 to Lexis Advance...
    start "" chrome.exe --remote-debugging-port=9222 --user-data-dir="%USERPROFILE%\ChromeDebug" "https://advance.lexis.com"
    echo.
    echo Please sign in to Lexis Advance in the opened Chrome window,
    echo then press ENTER here when ready...
    pause >nul
)

echo.
set /p BATCH_DIR="Paste or drag-and-drop Target Batch Folder Path: "
REM Strip surrounding quotes if present
set BATCH_DIR=%BATCH_DIR:"=%

if "%BATCH_DIR%"=="" (
    echo [!] No folder path entered. Exiting.
    pause
    exit /b 1
)

echo.
python "%~dp0bpm_auto_process.py" "%BATCH_DIR%"
echo.
echo ============================================================================
echo Next Step: Send ONLY FOR_DELETION/ and NEEDS_REVIEW/ (if any) to Muse QA!
echo ============================================================================
pause
