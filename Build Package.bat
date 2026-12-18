@echo off
title Build Chroma NCERT Download Package
cd /d "%~dp0"
python build_release.py --bump none
if %ERRORLEVEL% NEQ 0 (
    echo Build failed!
    pause
    exit /b 1
)
echo.
echo Opening dist\release folder...
start "" "%~dp0dist\release"
pause
