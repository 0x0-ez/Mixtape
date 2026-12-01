@echo off
setlocal
cd /d "%~dp0"

for %%F in ("image\app.ico") do (
    if not exist "%%~F" (
        echo Missing %%~F. Put it back in the image folder and run this script again.
        pause
        exit /b 1
    )
)

set "BUILD_ENV=%LOCALAPPDATA%\Mixtape\build-venv"
if not exist "%BUILD_ENV%\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        echo Python 3 was not found. Install Python 3 from https://www.python.org/downloads/
        pause
        exit /b 1
    )
    py -3 -m venv "%BUILD_ENV%"
    if errorlevel 1 (
        echo Could not create the build environment.
        pause
        exit /b 1
    )
)

"%BUILD_ENV%\Scripts\python.exe" -m pip install --upgrade -r requirements.txt pyinstaller
if errorlevel 1 (
    echo Could not install the build dependencies. Check your internet connection.
    pause
    exit /b 1
)

"%BUILD_ENV%\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name "Mixtape" --icon "%~dp0image\app.ico" --add-data "%~dp0image\app.ico;image" --collect-all yt_dlp --collect-all imageio_ffmpeg --collect-all PySide6 --distpath "." --workpath "build\pyinstaller-release" --specpath "build" app.py
if errorlevel 1 (
    echo The executable build failed.
    pause
    exit /b 1
)

echo.
echo Build complete: "%~dp0Mixtape.exe"
pause
