# Mixtape v2.0.0

A lightweight Windows desktop utility for streaming YouTube audio and archiving playlists to MP3, wrapped in a native Windows 11 frosted-glass interface.

<img width="1000" height="760" alt="preview" src="https://github.com/user-attachments/assets/2c2ca49e-42a7-43c4-a8a8-d7df01e7ea2d" />


## Overview

Mixtape combines a fast batch MP3 downloader with an integrated audio player in a single standalone window. Paste any YouTube or YouTube Music URL—whether it is a single track or a 200-song playlist—to either stream it immediately with album artwork or save the entire collection locally with automatic resume support.

## Key Capabilities

- **Smart URL Detection:** One input field handles both single videos and full playlists automatically, switching between track and playlist modes on the fly.
- **Integrated Audio Player:** Stream directly from YouTube without downloading first. Includes track thumbnail artwork, real-time timeline scrubbing, volume control, and an interactive queue to jump between songs.
- **Resilient Batch Downloads:** Export audio at `128`, `192`, `256`, or `320 kbps`. Interrupted downloads can be paused, resumed, or re-run without re-downloading existing tracks, and unavailable videos are skipped automatically.
- **Native Windows 11 Glass Window:** Built with PySide6 and Win32 DWM blur composition for a borderless translucent surface that can be dragged from anywhere on the window.
- **Zero External Setup:** Bundles FFmpeg and all runtime libraries inside the release executable—no separate Python, VLC, or codec installations required.

## Installation & Usage

1. Open the **Releases** tab on the right and download the latest `Mixtape.exe`.
2. Launch `Mixtape.exe` *(if Windows Defender SmartScreen prompts on first run, select **More info** → **Run anyway**)*.
3. Paste a YouTube link into **01 YOUTUBE LINK**:
   - Click **PLAY LINK** inside the player card to load the queue and start streaming immediately.
   - Choose an output folder and bitrate (`128`–`320 kbps`), then click **+ DOWNLOAD PLAYLIST** or **+ DOWNLOAD TRACK** to save MP3 files locally.

## Development Setup

If you prefer running from source or modifying the UI:

1. Ensure **Python 3.10+** is installed on Windows.
2. Clone the repository and set up a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

### Building the Standalone Executable

Run `Build Mixtape.bat` from the project root. The script provisions an isolated build environment under `%LOCALAPPDATA%\Mixtape\build-venv`, pulls the required packages and PyInstaller, and compiles a self-contained `Mixtape.exe`.

## Architecture

- `app.py` — Main PySide6 application window, unified URL detection, window drag handling, and download orchestration.
- `downloader.py` — `yt-dlp` extraction pipeline, MP3 transcoding worker, and a local loopback HTTP proxy for authenticated audio streaming and range seeking.
- `player.py` — `QMediaPlayer` playback engine, asynchronous thumbnail loader, seekable timeline, and playlist queue widget.
- `styles_glass.py` — Win32 DWM acrylic/blur window attributes and dark glass QSS theme.
- `Build Mixtape.bat` — Automated PyInstaller packaging script.
