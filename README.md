# Mixtape

A Windows desktop playlist-to-MP3 app.

## Responsible use

Only download or convert content that you own or have permission to use. Follow YouTube's Terms of Service and applicable copyright law. This project is not affiliated with or endorsed by YouTube.

## Run from source

1. Install Python 3.10 or newer.
2. Open PowerShell in this folder and run:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe app.py
   ```

## Build the Windows executable

Run `Build Mixtape.bat`. It creates a separate build environment in `%LOCALAPPDATA%\Mixtape\build-venv`, installs the requirements and PyInstaller, then writes `Mixtape.exe` into this folder.

For GitHub, keep source files in the repository. If the executable exceeds GitHub's 100 MB file limit, upload it as a GitHub Release asset instead of committing it to the repository.

## Project files

- `app.py`: main PySide6 window (frameless glass UI, unified link input, PLAY LINK)
- `downloader.py`: yt-dlp download engine, stream resolver, and loopback audio proxy
- `player.py`: PySide6 QMediaPlayer widget (transport, seek, volume, queue, artwork)
- `styles_glass.py`: Windows 11 DWM glass helper and QSS stylesheet
- `requirements.txt`: runtime dependencies (yt-dlp, imageio-ffmpeg, PySide6)
- `Build Mixtape.bat`: Windows EXE build script

The icon in `image/` is included for this private copy. Do not publish those assets unless you have permission to redistribute them. No open-source license has been selected for this project yet.
