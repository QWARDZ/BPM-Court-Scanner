@echo off
title Kentucky Court of Appeals BPM Sorter & Sticky Note Tool
color 0A
cd /d "%~dp0"

echo =====================================================================
echo    KENTUCKY COURT OF APPEALS (KYCOA) BPM AUTO-SORTER
echo    Reed Elsevier / LexisNexis Briefs, Pleadings and Motions
echo =====================================================================
echo.

:: 1. Check Python installation
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in your system PATH!
    echo Please install Python 3.10+ from python.org and check "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

:: 2. Check and install PyMuPDF if missing
python -c "import pymupdf" >nul 2>&1
if %errorlevel% neq 0 (
    echo [*] PyMuPDF not detected. Installing dependencies...
    pip install pymupdf
    echo.
)

:: 3. Determine target folder
set "TARGET=%~1"
if "%TARGET%"=="" (
    echo Drag and drop your monthly folder here, or paste its full path:
    set /p "TARGET=> "
)

:: Strip surrounding quotes if present
set "TARGET=%TARGET:"=%"

if "%TARGET%"=="" (
    echo [ERROR] No folder path provided. Exiting.
    echo.
    pause
    exit /b 1
)

if not exist "%TARGET%" (
    echo [ERROR] Specified path does not exist: "%TARGET%"
    echo.
    pause
    exit /b 1
)

:: 4. Intern Name (used for "<Name> - With pages for deletion" folder)
echo.
set "INTERN_NAME=Edward"
set /p "INTERN_NAME=Enter your name for team folder [default: Edward]: "
if "%INTERN_NAME%"=="" set "INTERN_NAME=Edward"

echo.
echo [*] Target Folder: "%TARGET%"
echo [*] Intern Name  : "%INTERN_NAME%"
echo.
echo Choose mode:
echo [1] Standard Mode (Audit, Quality/Readability Check, Hold pages for team leads)
echo [2] Auto-Delete Pages Mode (Automatically cleans Medical/Bank/Westlaw appendix pages)
echo [3] Live Lexis Mode (Connects to open Chrome with Lexis on port 9222)
echo [4] Dry Run (Preview only, no file moves)
echo.
set /p "MODE_CHOICE=Select option [1, 2, 3, or 4, default is 1]: "

if "%MODE_CHOICE%"=="2" (
    echo [*] Running with Auto-Delete Pages enabled...
    python kycoa_bpm_sorter.py "%TARGET%" --intern-name "%INTERN_NAME%" --auto-delete-pages
) else if "%MODE_CHOICE%"=="3" (
    echo [*] Running with live Chrome CDP Lexis validation...
    python kycoa_bpm_sorter.py "%TARGET%" --intern-name "%INTERN_NAME%" --cdp
) else if "%MODE_CHOICE%"=="4" (
    echo [*] Running in Dry Run mode...
    python kycoa_bpm_sorter.py "%TARGET%" --intern-name "%INTERN_NAME%" --dry-run
) else (
    echo [*] Running standard audit and sorting...
    python kycoa_bpm_sorter.py "%TARGET%" --intern-name "%INTERN_NAME%"
)

echo.
echo =====================================================================
echo    Processing finished! Check INCLUDED, EXCLUDED, and review folders.
echo =====================================================================
echo.
pause
