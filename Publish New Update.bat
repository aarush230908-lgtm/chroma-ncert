@echo off
title Publish New Chroma NCERT Update
cd /d "%~dp0"
set "PATH=C:\Program Files\Git\cmd;%PATH%"
set /p RELNOTES="What changed in this update? (press Enter for default notes): "
if "%RELNOTES%"=="" (
    python build_release.py --bump patch --git-push --publish
) else (
    python build_release.py --bump patch --notes "%RELNOTES%" --git-push --publish
)
if %ERRORLEVEL% NEQ 0 (
    echo Update build failed!
    pause
    exit /b 1
)
echo.
echo Release package updated in dist\release and pushed to GitHub!
echo GitHub Actions will also publish the release automatically at:
echo   https://github.com/aarush230908-lgtm/chroma-ncert/actions
start "" "%~dp0dist\release"
pause
