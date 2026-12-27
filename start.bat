@echo off
rem AI Image Detector - start backend from .venv and open browser.
rem Pure ASCII on purpose: cmd.exe reads .bat in the legacy code page.
setlocal EnableExtensions
chcp 65001 >nul
set "ROOT=%~dp0"
cd /d "%ROOT%"
set "VPY=%ROOT%.venv\Scripts\python.exe"

if not exist "%VPY%" (
    echo [ERROR] .venv not found. Run setup_venv.bat first.
    pause
    exit /b 1
)
if exist "%ROOT%models\gpttrace-img-v7.onnx" (
    echo Pixel model: GPTTrace v7 ^(main^)
) else if exist "%ROOT%models\commfor-model-384.onnx" (
    echo Pixel model: CommFor-384 ^(fallback^). For GPTTrace v7, run download_model.bat first.
) else (
    echo [ERROR] No model file found. Run download_model.bat or setup_venv.bat first.
    pause
    exit /b 1
)

set "AI_DETECTOR_MODEL_DIR=%ROOT%models"
set "AI_DETECTOR_PORT=8765"
set "AI_DETECTOR_DEVICE=auto"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONNOUSERSITE=1"

echo Starting AI Image Detector on http://127.0.0.1:8765/
echo Your browser will open automatically when ready.
echo Keep this window open while using it. Press Ctrl+C to stop.
echo.
"%VPY%" -X utf8 "%ROOT%app\launcher.py"
set "EXITCODE=%ERRORLEVEL%"
if not "%EXITCODE%"=="0" (
    echo.
    echo [ERROR] Backend exited with code %EXITCODE%. See messages above.
    pause
    exit /b %EXITCODE%
)
endlocal
