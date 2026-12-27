@echo off
rem Download GPTTrace v7 model (about 634 MB) from Hugging Face, verify SHA256.
rem Pure ASCII on purpose: cmd.exe reads .bat in the legacy code page.
setlocal EnableExtensions
chcp 65001 >nul
set "ROOT=%~dp0"
set "VPY=%ROOT%.venv\Scripts\python.exe"
if exist "%VPY%" (
    "%VPY%" -X utf8 "%ROOT%download_model.py" "%ROOT%models"
) else (
    py -3 -X utf8 "%ROOT%download_model.py" "%ROOT%models"
)
set "EXITCODE=%ERRORLEVEL%"
if not "%EXITCODE%"=="0" (
    echo.
    echo [ERROR] Download failed or incomplete. Run this file again to resume.
    pause
    exit /b %EXITCODE%
)
echo.
echo Done. Now double-click start.bat.
pause
endlocal
