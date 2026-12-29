@echo off
setlocal
cd /d "%~dp0"

set "BUILD_ENV=%LOCALAPPDATA%\Mixtape\build-venv"
if not exist "%BUILD_ENV%\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        echo Python 3 was not found. Install Python 3 from https://www.python.org/downloads/
        pause
        exit /b 1
    )
    py -3.12 -m venv "%BUILD_ENV%"
    if errorlevel 1 (
        echo Could not create the build environment.
        pause
        exit /b 1
    )
)

"%BUILD_ENV%\Scripts\python.exe" -c "import sys,struct; sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 (
    echo Use 64-bit Python 3.12 for the Mixtape build environment.
    exit /b 1
)
"%BUILD_ENV%\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller==6.22.3
if errorlevel 1 (
    echo Could not install the build dependencies. Check your internet connection.
    pause
    exit /b 1
)

"%BUILD_ENV%\Scripts\python.exe" -m pip check
if errorlevel 1 exit /b 1
powershell.exe -NoProfile -File "%~dp0build-player.ps1"
if errorlevel 1 exit /b 1
"%BUILD_ENV%\Scripts\python.exe" -m PyInstaller --add-data "%~dp0build\player;build\player" --noconfirm --clean --onefile --windowed --name "mixtape" --icon "%~dp0image\pulse.ico" --add-data "%~dp0image\pulse.ico;image" --collect-all tkinterdnd2 --collect-all yt_dlp --collect-all imageio_ffmpeg --distpath "." --workpath "build\pyinstaller-release" --specpath "build" app.py
if errorlevel 1 (
    echo The executable build failed.
    pause
    exit /b 1
)

echo.
echo Build complete: "%~dp0mixtape.exe"
if /I not "%~1"=="--no-pause" pause
