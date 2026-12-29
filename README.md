<div align="center">

# MIXTAPE

**A Windows audio player with a live spectrum visualizer and MP3, M4A and WAV export.**

[Get started](#get-started) · [Supported sources](#supported-sources) · [Build from source](#build-from-source) · [Troubleshooting](#troubleshooting)

</div>

| Player | Converter |
| :--- | :--- |
| [![Monochrome player with a glowing, bass-reactive ring and a seek bar](image/player.png)](image/player.png) | [![Neon converter with source, bitrate and destination controls](image/converter.png)](image/converter.png) |
| Play a track, browse a queue, or scrub through a mix. | Save a single video or a numbered playlist in your preferred format. |

## Get started

**Windows x64** · [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)

If you have the packaged **Mixtape.exe**, launch it directly. Python is only required to [build or run the source](#build-from-source).

### Listen

1. Select **Player**. Choose **Open audio…** for a local file, or paste a full link and press **Enter**.
2. Click the timeline to jump, or drag to preview a timestamp and release to seek. Adjust **Volume** while the track plays.
3. For a YouTube playlist, use **Previous** and **Next**, or double-click any track in the queue. A link with both a video and playlist ID starts at the linked video when available.

Drop an MP3, WAV, M4A or OGG file onto **Player** to play it. Outside text fields, press **Space** to play or pause, **← / →** to seek five seconds, and **↑ / ↓** to adjust volume. The transport buttons jump ten seconds. Choose **0.75×–1.5×** for native audio or set **Sleep** to pause after 15, 30 or 60 minutes.

With two or more YouTube tracks, search filters the sidebar without changing playback order. Shuffle keeps the current track first. Repeat cycles through Off, All and One. Hover over a row and click **×** to remove it from the session. **Save playlist** bookmarks the original link, not queue edits. Reopen it from **Saved**.

**Stop** ends playback and clears the queue. Switching to **Converter** also stops the player.

### Convert

1. Select **Converter**, then **Single video** or **Playlist**.
2. Paste a YouTube link. Choose **MP3** or **M4A** and a bitrate, or **WAV** for uncompressed PCM. Increasing the bitrate cannot recover missing detail.
3. Choose a destination and start conversion. Follow the track count and progress, then select **Play in Mixtape** under **Recent Downloads** or **Open folder** to locate the files. Playlist tracks are numbered in a folder named after the playlist.

## Supported sources

| Source | Player | Audio export |
| :--- | :--- | :---: |
| Local audio | MP3, WAV, FLAC, OGG, M4A and AAC, subject to codec support | — |
| Direct HTTPS links | URLs ending in a supported audio extension | — |
| YouTube | Recorded videos, Shorts and playlists, audio only | Yes |
| Spotify | Tracks, albums, playlists, episodes and shows via Spotify Embed | — |
| SoundCloud | Tracks and sets via the SoundCloud widget | — |

Spotify and SoundCloud use their own embedded queues rather than the native sidebar and speed selector. These services control availability, preview length and seeking. Use full service URLs rather than shortened share links. Network sources require internet access.

### How the visualizer works

Select **White Neon** to cycle through white, cyan and pink accents. The ring responds to **20–150 Hz** bass energy. A fast attack pushes the upper spikes outward on a kick, then lets them settle between beats. The remaining frequencies form a mirrored, logarithmic spectrum. When a source does not expose its spectrum, Mixtape uses the player's audio level instead.

### What stays on disk

- **Player** prepares temporary YouTube audio one track at a time. After playback, Mixtape attempts to remove the temporary audio and private WebView2 profile. It never deletes the local audio file you opened.
- **Converter** keeps exports and a separate download archive per format in the destination to avoid duplicates.
- **Local preferences** in `%LOCALAPPDATA%\Mixtape` include saved URLs (`playlists.json`) and up to 20 recent export paths (`recent.json`).

## Build from source

Use **64-bit Python 3.12** with the Windows Python launcher, Windows PowerShell, the .NET Framework 4.x C# compiler and WebView2. Extract the source archive before building. The first build downloads dependencies.

**Build the executable:** Run [Build Mixtape.bat](Build%20Mixtape.bat). The script uses an isolated environment under `%LOCALAPPDATA%\Mixtape\build-venv`, checks Python dependencies, compiles the playback helper and writes `mixtape.exe` to the project root.

<details>
<summary><strong>Run from source and test</strong></summary>

From PowerShell in the project root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\build-player.ps1
.\.venv\Scripts\python.exe app.py
```

Run the test suite in a Windows desktop session:

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

Tests use local audio and simulated service responses. They do not establish live service availability.

</details>

<details>
<summary><strong>Project structure</strong></summary>

| Component | Responsibility |
| :--- | :--- |
| [app.py](app.py) | Desktop shell, converter and background jobs |
| [streams.py](streams.py) | Playback, queues, audio analysis and controls |
| [controls.py](controls.py) | Editing, shortcuts, queue controls, artwork and preferences |
| [orbit.py](orbit.py) | Audio-reactive visualizer and particle rendering |
| [Player.cs](Player.cs) | WebView2 playback host and Windows audio metering |
| [build-player.ps1](build-player.ps1) | WebView2 and NAudio dependencies, C# compilation |
| [requirements.txt](requirements.txt) | Tested Python package versions |
| [test_app.py](test_app.py) | Offline regression tests |

</details>

## Troubleshooting

| Symptom | What to check |
| :--- | :--- |
| Player helper missing | From source, run `.\build-player.ps1` before launching. For a packaged build, check the WebView2 Runtime. |
| No new exports | Check the selected folder and download history. To export another copy, choose a new folder. |
| Playlist link rejected | Use the full URL. YouTube playlists need a `list=` parameter; SoundCloud sets use `/sets/`. |
| A track stops at a preview or won't seek | Check the service's own player. Availability and controls vary by source. |

---

**Mixtape** by [@TI2y0](https://x.com/TI2y0) · Independent of YouTube, Spotify and SoundCloud.

Only download or convert material you own or have permission to use. Follow the applicable service terms and copyright law.
