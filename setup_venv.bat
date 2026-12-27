@echo off
rem Create .venv and install dependencies inside it. Pure ASCII on purpose.
setlocal EnableExtensions
chcp 65001 >nul
set "ROOT=%~dp0"
cd /d "%ROOT%"
where py >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python launcher ^(py^) not found. Install Python 3.11 or 3.12 from python.org first.
    pause
    exit /b 1
)
if not exist "%ROOT%.venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv ...
    py -3 -m venv "%ROOT%.venv"
    if errorlevel 1 ( echo [ERROR] venv creation failed. & pause & exit /b 1 )
)
echo Installing dependencies into .venv ...
"%ROOT%.venv\Scripts\python.exe" -m pip install --upgrade pip
"%ROOT%.venv\Scripts\python.exe" -m pip install -r "%ROOT%requirements.txt"
if errorlevel 1 ( echo [ERROR] pip install failed. Check network and retry. & pause & exit /b 1 )
echo.
echo Done. Next: double-click download_model.bat, then start.bat.
pause
endlocal
