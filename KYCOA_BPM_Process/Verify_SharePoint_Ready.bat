@echo off
title KYCOA BPM — Final SharePoint Readiness Verifier
echo ======================================================================
echo   KYCOA BPM — 10-POINT SHAREPOINT READINESS VERIFIER (ZERO TOKENS)
echo ======================================================================
echo.

if "%~1"=="" (
    set /p TARGET_DIR="Drag & drop the batch folder (or MUSE_UPDATES folder) here and press Enter: "
) else (
    set "TARGET_DIR=%~1"
)

set "TARGET_DIR=%TARGET_DIR:"=%"
python "c:\Users\johne\Desktop\My Projects\BPM_Court_Scanner\KYCOA_BPM_Process\muse_bpm_bot.py" verify "%TARGET_DIR%"
echo.
pause
