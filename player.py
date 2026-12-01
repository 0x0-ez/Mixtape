"""Self-contained audio player widget built on PySide6 QMediaPlayer."""

import threading
from pathlib import Path

from PySide6.QtCore import Qt, QRect, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from downloader import fetch_thumbnail

ACCENT = "#b3121a"
ACCENT_HOVER = "#cf1f28"
PANEL = "#181818"
BUTTON = "#333333"
TROUGH = "#2c2c2c"
TEXT = "#ffffff"
MUTED = "#c4c4c4"

STYLE = f"""
QFrame#playerPanel {{ background: {PANEL}; border-radius: 10px; }}
QLabel {{ color: {TEXT}; background: transparent; }}
QLabel#time {{ color: {MUTED}; font-family: 'Segoe UI'; font-size: 11px; }}
QLabel#track {{ font-family: 'Segoe UI Semibold'; font-size: 13px; }}
QPushButton {{ background: {BUTTON}; color: {TEXT}; border: none; border-radius: 6px;
              padding: 6px 12px; font-family: 'Segoe UI'; }}
QPushButton:hover {{ background: #474747; }}
QPushButton#primary {{ background: {ACCENT}; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QSlider::groove:horizontal {{ height: 6px; background: {TROUGH}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 12px; height: 12px;
                             margin: -4px 0; border-radius: 6px; }}
QListWidget {{ background: #111111; color: {TEXT}; border: 1px solid #2e2e2e;
              border-radius: 6px; font-family: 'Segoe UI'; }}
QListWidget::item {{ padding: 5px 8px; }}
QListWidget::item:selected {{ background: {ACCENT}; }}
"""


def is_remote(source):
    return source.startswith(("http://", "https://"))


def format_time(milliseconds):
    """Format milliseconds as MM:SS (hours are folded into minutes)."""
    total = max(0, int(milliseconds // 1000))
    return f"{total // 60:02d}:{total % 60:02d}"


class ClickSlider(QSlider):
    """Horizontal slider that jumps to the clicked point instead of paging."""

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.orientation() == Qt.Horizontal:
            value = self.minimum() + (self.maximum() - self.minimum()) * event.position().x() / max(1, self.width())
            self.setValue(int(value))
            self.sliderMoved.emit(self.value())
            event.accept()
        super().mousePressEvent(event)


class PlayerWidget(QWidget):
    """Queue, transport controls, seek bar, and volume for local or remote audio.

    Tracks are (title, source) pairs. source is a local file path or an http URL.
    Call set_queue() to load tracks, or play_index() to jump to one.
    """

    _artwork_ready = Signal(bytes)
    _track_ready = Signal(int, int, object)  # token, index, (stream_url, thumbnail, title)
    _track_failed = Signal(int, int, str)    # token, index, message
    track_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tracks = []
        self.index = -1
        self._seeking = False
        # Set by the app: watch_url -> (stream_url, thumbnail_url, title). Runs off the UI thread.
        self.resolve_track = None
        self._token = 0
        self._retried = False

        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.8)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)

        self.setStyleSheet(STYLE)
        self._build_ui()
        self._connect()

    def _build_ui(self):
        panel = QFrame(self)
        panel.setObjectName("playerPanel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(panel)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.artwork = QLabel("♪")
        self.artwork.setObjectName("artwork")
        self.artwork.setFixedSize(100, 100)
        self.artwork.setAlignment(Qt.AlignCenter)
        top.addWidget(self.artwork)

        info = QVBoxLayout()
        self.title_label = QLabel("Nothing playing")
        self.title_label.setObjectName("track")
        self.title_label.setWordWrap(False)
        info.addWidget(self.title_label)

        seek_row = QHBoxLayout()
        self.elapsed_label = QLabel("00:00")
        self.elapsed_label.setObjectName("time")
        self.seek = ClickSlider(Qt.Horizontal)
        self.seek.setRange(0, 0)
        self.total_label = QLabel("00:00")
        self.total_label.setObjectName("time")
        seek_row.addWidget(self.elapsed_label)
        seek_row.addWidget(self.seek, 1)
        seek_row.addWidget(self.total_label)
        info.addLayout(seek_row)

        controls = QHBoxLayout()
        self.prev_button = QPushButton("⏮ PREV")
        self.play_button = QPushButton("▶ PLAY")
        self.play_button.setObjectName("primary")
        self.next_button = QPushButton("NEXT ⏭")
        controls.addWidget(self.prev_button)
        controls.addWidget(self.play_button)
        controls.addWidget(self.next_button)
        self.play_link_button = QPushButton("PLAY LINK")
        controls.addWidget(self.play_link_button)
        controls.addStretch(1)
        controls.addWidget(QLabel("VOL"))
        self.volume = ClickSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(80)
        self.volume.setFixedWidth(140)
        self.volume_label = QLabel("80%")
        controls.addWidget(self.volume)
        controls.addWidget(self.volume_label)
        info.addLayout(controls)
        top.addLayout(info, 1)
        layout.addLayout(top)

        self.queue = QListWidget()
        self.queue.setMinimumHeight(110)
        layout.addWidget(self.queue)


    def _connect(self):
        self.play_button.clicked.connect(self.toggle_play)
        self.prev_button.clicked.connect(self.previous)
        self.next_button.clicked.connect(self.next)
        self.queue.itemClicked.connect(self._on_queue_clicked)
        self.seek.sliderMoved.connect(self._on_seek_moved)
        self.seek.sliderReleased.connect(self._on_seek_released)
        self.seek.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.volume.valueChanged.connect(self._on_volume)
        self.player.positionChanged.connect(self._on_position)
        self._artwork_ready.connect(self._show_artwork)
        self._track_ready.connect(self._on_track_ready)
        self._track_failed.connect(self._on_track_failed)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.mediaStatusChanged.connect(self._on_media_status)
        self.player.errorOccurred.connect(self._on_error)

    # Queue management

    def set_queue(self, tracks, start=0):
        """Replace the queue with (title, source) tracks and start at index."""
        self.tracks = list(tracks)
        self.queue.clear()
        for number, (title, _source) in enumerate(self.tracks, 1):
            self.queue.addItem(QListWidgetItem(f"{number:03d}  {title}"))
        if self.tracks:
            self.play_index(start)
        else:
            self.stop()
            self.index = -1
            self.title_label.setText("Nothing playing")

    def play_index(self, index):
        if not (0 <= index < len(self.tracks)):
            return
        self.index = index
        self._token += 1
        self._retried = False
        title, source = self.tracks[index]
        self.queue.setCurrentRow(index)
        self.title_label.setText(title)
        self.track_changed.emit(index)
        if is_remote(source) and self.resolve_track is not None:
            self._load_remote(index, source)
        else:
            self._set_media(QUrl.fromLocalFile(str(Path(source))))

    def _set_media(self, url):
        self.player.setSource(url)
        self.player.play()

    def _load_remote(self, index, watch_url):
        """Resolve a YouTube watch URL to a stream in a background thread, then play it."""
        self.title_label.setText(f"Loading {self.tracks[index][0]}…")
        token = self._token
        resolver = self.resolve_track

        def work():
            try:
                stream, thumb, title = resolver(watch_url)
            except Exception as error:
                self._track_failed.emit(token, index, str(error))
                return
            self._track_ready.emit(token, index, (stream, thumb, title))

        threading.Thread(target=work, daemon=True).start()

    def _on_track_ready(self, token, index, payload):
        if token != self._token:
            return  # the user moved on while this was resolving
        stream, thumb, title = payload
        if title and self.tracks[index][0] != title:
            self.tracks[index] = (title, self.tracks[index][1])
            self.queue.item(index).setText(f"{index + 1:03d}  {title}")
        self.title_label.setText(title or self.tracks[index][0])
        self.set_artwork_async(thumb)
        self._set_media(QUrl(stream))

    def _on_track_failed(self, token, index, message):
        if token == self._token:
            self.title_label.setText(f"Could not load track: {message}")

    def next(self):
        if self.tracks:
            self.play_index((self.index + 1) % len(self.tracks))

    def previous(self):
        if not self.tracks:
            return
        if self.player.position() > 3000:
            self.player.setPosition(0)
        else:
            self.play_index((self.index - 1) % len(self.tracks))

    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        elif self.index >= 0:
            self.player.play()
        elif self.tracks:
            self.play_index(0)

    def stop(self):
        self._token += 1
        self.player.stop()

    # Slots

    def _on_queue_clicked(self, item):
        self.play_index(self.queue.row(item))

    def _on_seek_moved(self, value):
        self.elapsed_label.setText(format_time(value))

    def _on_seek_released(self):
        self.player.setPosition(self.seek.value())
        self._seeking = False

    def set_artwork_async(self, thumbnail_url):
        """Load a thumbnail in a background thread; show the music icon if it fails."""
        self.artwork.setPixmap(QPixmap())
        self.artwork.setText("♪")
        if not thumbnail_url:
            return
        self._artwork_thread = threading.Thread(
            target=lambda: self._artwork_ready.emit(fetch_thumbnail(thumbnail_url)), daemon=True)
        self._artwork_thread.start()

    def _show_artwork(self, data):
        image = QImage.fromData(data) if data else QImage()
        if image.isNull():
            return
        size = 100
        scaled = QPixmap.fromImage(image).scaled(
            size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        rounded = QPixmap(size, size)
        rounded.fill(Qt.transparent)
        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0, 0, size, size, 12, 12)
        painter.setClipPath(path)
        painter.drawPixmap(QRect(0, 0, size, size), scaled)
        painter.end()
        self.artwork.setPixmap(rounded)

    def _on_position(self, position):
        if not self._seeking:
            self.seek.setValue(position)
            self.elapsed_label.setText(format_time(position))

    def _on_duration(self, duration):
        self.seek.setRange(0, duration)
        self.total_label.setText(format_time(duration))

    def _on_volume(self, value):
        self.audio.setVolume(value / 100)
        self.volume_label.setText(f"{value}%")

    def _on_state(self, state):
        self.play_button.setText("❚❚ PAUSE" if state == QMediaPlayer.PlayingState else "▶ PLAY")

    def _on_media_status(self, status):
        if status == QMediaPlayer.EndOfMedia and self.tracks:
            self.next()

    def _on_error(self, error, message=""):
        if error == QMediaPlayer.NoError:
            return
        # Stream URLs expire; re-resolve the current YouTube track once before giving up.
        if self.index >= 0 and is_remote(self.tracks[self.index][1]) and not self._retried:
            self._retried = True
            self._load_remote(self.index, self.tracks[self.index][1])
            return
        self.title_label.setText(f"Playback error: {message or 'unable to play this track'}")

