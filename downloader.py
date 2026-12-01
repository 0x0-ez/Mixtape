"""yt-dlp download engine and stream helpers (no Qt imports).

Workers report progress through a thread-safe queue that the UI polls.
"""

import queue
import shutil
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import imageio_ffmpeg
import yt_dlp
from yt_dlp.utils import DownloadError

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}
ARCHIVE_NAME = ".yt-dlp-download-archive.txt"


def is_playlist_url(url):
    """Return True when the URL points at a playlist (contains list=)."""
    return bool(parse_qs(urlsplit(url).query).get("list"))


def validate_youtube_url(url, mode="playlist"):
    """Raise ValueError when the URL is not a usable YouTube link for mode."""
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
    except ValueError as error:
        raise ValueError("Enter a valid YouTube link.") from error

    if parsed.scheme not in {"http", "https"} or host not in YOUTUBE_HOSTS:
        raise ValueError("Enter a link from youtube.com.")

    query = parse_qs(parsed.query)
    path_parts = [part for part in parsed.path.split("/") if part]
    if mode == "playlist":
        if not query.get("list"):
            raise ValueError("The link must include a playlist ID (list=...).")
    elif mode == "video":
        is_video_url = bool(query.get("v")) or (
            host == "youtu.be" and bool(path_parts)
        ) or (
            len(path_parts) > 1
            and path_parts[0] in {"shorts", "embed", "live", "v"}
            and bool(path_parts[1])
        )
        if not is_video_url:
            raise ValueError("Enter a YouTube video link, not a playlist link.")
    else:
        raise ValueError("Choose playlist or single video mode.")


class DownloadWorker:
    """Runs one download in a daemon thread and reports through self.events.

    Event tuples: ("progress", (text, percent)), ("status", text),
    ("complete", None), ("partial", text), ("error", text), ("cancelled", None).
    """

    def __init__(self):
        self.events = queue.Queue()
        self.cancel_requested = threading.Event()
        self.pause_requested = threading.Event()
        self.is_running = False
        self.is_paused = False

    def start(self, url, destination, quality="192", mode="playlist"):
        self.cancel_requested.clear()
        self.pause_requested.clear()
        self.is_paused = False
        self.is_running = True
        threading.Thread(
            target=self._run,
            args=(url, Path(destination), quality, mode),
            daemon=True,
        ).start()

    def pause(self):
        if self.is_running and not self.is_paused and not self.cancel_requested.is_set():
            self.is_paused = True
            self.pause_requested.set()

    def resume(self):
        if self.is_running and self.is_paused and not self.cancel_requested.is_set():
            self.is_paused = False
            self.pause_requested.clear()

    def cancel(self):
        if self.is_running:
            self.cancel_requested.set()
            self.pause_requested.clear()
            self.is_paused = False

    def wait_if_paused(self):
        while self.pause_requested.is_set():
            if self.cancel_requested.is_set():
                raise DownloadError("Download cancelled.")
            self.cancel_requested.wait(0.1)

    def _run(self, url, destination, quality, mode):
        try:
            self._download(url, destination, quality, mode)
        except DownloadError as error:
            if self.cancel_requested.is_set():
                self.events.put(("cancelled", None))
            else:
                self.events.put(("error", str(error)))
        except Exception as error:
            self.events.put(("error", str(error)))
        finally:
            self.is_running = False
            self.is_paused = False

    def _download(self, url, destination, quality, mode):
        destination.mkdir(parents=True, exist_ok=True)
        single_video = mode == "video"
        errors = []
        completed_tracks = [0]
        active_track = [None]
        put = self.events.put

        def track_description(info):
            title = info.get("title") or "Track"
            index = info.get("playlist_index")
            count = info.get("n_entries") or info.get("playlist_count")
            if index is not None and count:
                return f"Track {index}/{count} · {title}"
            if index is not None:
                return f"Track {index} · {title}"
            return title

        def report_progress(data):
            if self.cancel_requested.is_set():
                raise DownloadError("Download cancelled.")
            self.wait_if_paused()
            if self.cancel_requested.is_set():
                raise DownloadError("Download cancelled.")
            info = data.get("info_dict") or {}
            track = track_description(info)
            if data.get("status") == "downloading":
                track_key = info.get("playlist_index") or info.get("id") or track
                new_track = active_track[0] != track_key
                if new_track:
                    active_track[0] = track_key
                    put(("progress", (f"Downloading {track} (0%)", 0)))
                percent = data.get("_percent")
                if percent is None:
                    downloaded = data.get("downloaded_bytes")
                    total = data.get("total_bytes") or data.get("total_bytes_estimate")
                    if downloaded is not None and total:
                        percent = 100 * downloaded / total
                if percent is None:
                    put(("status", f"Downloading {track}..."))
                else:
                    percent = max(0, min(100, float(percent)))
                    overall = round(percent * 0.85)
                    if not (new_track and overall == 0):
                        put(("progress", (f"Downloading {track} · {overall}%", overall)))
            elif data.get("status") == "finished":
                put(("progress", (f"Download complete · Converting {track} (85%)", 85)))

        def report_postprocessor(data):
            self.wait_if_paused()
            if self.cancel_requested.is_set():
                raise DownloadError("Download cancelled.")
            info = data.get("info_dict") or {}
            track = track_description(info)
            if data.get("postprocessor") != "FFmpegExtractAudio":
                return
            if data.get("status") == "started":
                put(("progress", (f"Converting {track} to MP3 (90%)", 90)))
            elif data.get("status") == "finished":
                completed_tracks[0] += 1
                put(("progress", (f"Finished {track} (100%)", 100)))

        class Logger:
            def debug(self, message):
                pass

            def warning(self, message):
                pass

            def error(self, message):
                errors.append(message)

        output_template = (
            str(destination / "%(title)s.%(ext)s")
            if single_video
            else str(destination / "%(playlist_title)s" / "%(playlist_index)03d - %(title)s.%(ext)s")
        )
        options = {
            "format": "bestaudio/best",
            "outtmpl": output_template,
            "noplaylist": single_video,
            "ignoreerrors": True,
            "continuedl": True,
            "nopart": False,
            "nooverwrites": True,
            "download_archive": str(destination / ARCHIVE_NAME),
            "socket_timeout": 5,
            "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
            "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": quality}
            ],
            "progress_hooks": [report_progress],
            "postprocessor_hooks": [report_postprocessor],
            "logger": Logger(),
            "quiet": True,
            "no_warnings": True,
        }

        with yt_dlp.YoutubeDL(options) as downloader:
            result = downloader.download([url])

        if self.cancel_requested.is_set():
            put(("cancelled", None))
        elif (result or errors) and completed_tracks[0]:
            put(("partial", (
                "The video was saved as MP3, but yt-dlp reported a warning."
                if single_video
                else "Some tracks could not be downloaded and were skipped. "
                "The other MP3 files were saved."
            )))
        elif result or errors:
            put(("error", "\n".join(errors) or f"yt-dlp exited with status {result}."))
        else:
            put(("complete", None))


def resolve_playlist_entries(url):
    """Return [(title, watch_url)] for a playlist or video, without downloading.

    Blocking call: run it in a background thread.
    """
    options = {"extract_flat": "in_playlist", "quiet": True, "no_warnings": True,
               "noplaylist": not is_playlist_url(url), "skip_download": True}
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)
    entries = info.get("entries") if info.get("_type") == "playlist" else [info]
    tracks = []
    for entry in entries or []:
        if not entry:
            continue
        watch = entry.get("url") or entry.get("webpage_url") or ""
        if watch and not watch.startswith("http"):
            watch = f"https://www.youtube.com/watch?v={watch}"
        if not watch and entry.get("id"):
            watch = f"https://www.youtube.com/watch?v={entry['id']}"
        tracks.append((entry.get("title") or "Track", watch))
    return tracks


def resolve_stream_url(watch_url):
    """Return (title, duration, direct_audio_url, thumbnail_url, http_headers).

    Blocking call: run it in a background thread.
    """
    options = {"format": "bestaudio[ext=m4a]/bestaudio[protocol^=http]/bestaudio",
               "quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True}
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(watch_url, download=False)
    return (info.get("title") or "Track", info.get("duration") or 0, info["url"],
            info.get("thumbnail") or "", dict(info.get("http_headers") or {}))


class _StreamProxyHandler(BaseHTTPRequestHandler):
    """Relays one upstream audio URL to a local player, forwarding Range requests."""

    def do_GET(self):
        self._relay()

    def do_HEAD(self):
        self._relay(head=True)

    def _relay(self, head=False):
        headers = dict(self.server.upstream_headers)
        if "Range" in self.headers:
            headers["Range"] = self.headers["Range"]
        request = urllib.request.Request(self.server.upstream_url, headers=headers,
                                         method="HEAD" if head else "GET")
        try:
            with urllib.request.urlopen(request, timeout=30) as upstream:
                self.send_response(upstream.status)
                for name in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                    if upstream.headers.get(name):
                        self.send_header(name, upstream.headers[name])
                self.end_headers()
                if not head:
                    shutil.copyfileobj(upstream, self.wfile, 64 * 1024)
        except urllib.error.HTTPError as error:
            self.send_error(error.code)
        except (urllib.error.URLError, OSError):
            self.send_error(502)

    def log_message(self, *_args):
        """Keep the console quiet."""


def start_stream_proxy(upstream_url, http_headers):
    """Serve upstream_url on 127.0.0.1 in a daemon thread and return its local URL."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StreamProxyHandler)
    server.upstream_url = upstream_url
    server.upstream_headers = http_headers
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/audio"


def fetch_thumbnail(thumbnail_url, timeout=15):
    """Return the raw image bytes for a thumbnail URL, or b"" on failure."""
    if not thumbnail_url:
        return b""
    try:
        with urllib.request.urlopen(thumbnail_url, timeout=timeout) as response:
            return response.read()
    except (urllib.error.URLError, OSError):
        return b""
