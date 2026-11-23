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

echo.
echo [*] Target Folder: "%TARGET%"
echo.
echo Choose mode:
echo [1] Standard Mode (Audit text, Rename _Exclude.pdf, Inject Yellow Sticky Notes)
echo [2] Live Lexis Mode (Connects to open Chrome with Lexis on port 9222)
echo [3] Dry Run (Preview only, no file moves)
echo.
set /p "MODE_CHOICE=Select option [1, 2, or 3, default is 1]: "

if "%MODE_CHOICE%"=="2" (
    echo [*] Running with live Chrome CDP Lexis validation...
    python kycoa_bpm_sorter.py "%TARGET%" --cdp
) else if "%MODE_CHOICE%"=="3" (
    echo [*] Running in Dry Run mode...
    python kycoa_bpm_sorter.py "%TARGET%" --dry-run
) else (
    echo [*] Running standard audit and sorting...
    python kycoa_bpm_sorter.py "%TARGET%"
)

echo.
echo =====================================================================
echo    Processing finished! Check INCLUDED and EXCLUDED folders.
echo =====================================================================
echo.
pause
