# Mixtape

Mixtape is a small Windows app that saves YouTube playlists and videos as MP3 files. Paste a link, choose a folder and a quality, and press download.

![Mixtape on Windows 11 with its glass window](screenshots/mixtape.png)

## Features

- Download a whole playlist or a single video as MP3 at 128, 192, 256 or 320 kbps.
- Works with youtube.com, music.youtube.com and youtu.be links.
- Each playlist gets its own folder, with tracks numbered in playlist order.
- Pause, continue or cancel at any time.
- Picks up where it left off: tracks you already have are skipped and unfinished downloads resume.
- Tracks that can't be downloaded are skipped and the rest of the playlist carries on.
- FFmpeg is built in, so there is nothing else to install.
- Dark glass window on Windows 11 that blends into the desktop: no title bar, the windows behind show through blurred, and the buttons stay solid.

## Download

1. Open the [Releases](../../releases) page.
2. Download `Mixtape.exe` from the latest release and run it. There is nothing to install.

Mixtape runs on Windows 10 and 11 (64-bit); the glass effect needs Windows 11. MP3 files are saved to `Music\Playlist MP3` unless you choose another folder.

The executable isn't code-signed, so Windows SmartScreen may show a warning the first time. Select **More info**, then **Run anyway**.

> The glass needs **Transparency effects** turned on in *Settings → Personalization → Colors*.

## Run from source

Install Python 3.10 or newer, then in PowerShell in the project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

## Build the executable

Run `Build Mixtape.bat`. It creates a build environment in `%LOCALAPPDATA%\Mixtape\build-venv`, installs the requirements and PyInstaller, and writes `Mixtape.exe` next to the script. The first build downloads the dependencies, so it needs an internet connection and takes a few minutes.

## Responsible use

Only download or convert content that you own or have permission to use. Follow YouTube's Terms of Service and applicable copyright law. This project is not affiliated with or endorsed by YouTube.

## Credits

Mixtape is built on these open-source projects:

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) downloads the audio.
- [FFmpeg](https://ffmpeg.org/), bundled through [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg), converts it to MP3.

## License

[MIT](LICENSE) © ez
