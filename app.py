"""Mixtape: YouTube to MP3 downloader and player (PySide6, Windows 11 glass)."""

import os
import queue
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, QObject, Signal, QThread
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QAbstractScrollArea, QLineEdit, QListWidget, QProgressBar, QPushButton,
    QSlider, QVBoxLayout, QWidget,
)

from downloader import (
    DownloadWorker, is_playlist_url, resolve_playlist_entries,
    resolve_stream_url, start_stream_proxy, validate_youtube_url,
)
from player import PlayerWidget
from styles_glass import APP_QSS, apply_win11_glass

DEFAULT_FOLDER = Path.home() / "Music" / "Playlist MP3"
ICON_PATH = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "image" / "app.ico"


def resolve_track_for_player(watch_url):
    """Runs on the player's background thread: watch URL -> (stream URL, thumbnail, title)."""
    title, _duration, direct, thumb, headers = resolve_stream_url(watch_url)
    return start_stream_proxy(direct, headers), thumb, title


class Resolver(QObject):
    """Runs yt-dlp lookups in a QThread and reports back on the UI thread."""

    done = Signal(object, object)  # (kind, result) or (kind, error text)
    failed = Signal(str)

    def __init__(self, kind, url):
        super().__init__()
        self.kind = kind
        self.url = url

    def run(self):
        try:
            if self.kind == "playlist":
                result = resolve_playlist_entries(self.url)
            else:
                result = resolve_stream_url(self.url)
            self.done.emit(self.kind, result)
        except Exception as error:
            self.failed.emit(str(error))


class TitleBar(QWidget):
    """Draggable header: drag anywhere on it to move the frameless window."""

    def __init__(self, window):
        super().__init__(window)
        self.window_ref = window
        self._drag_pos = None
        self.setObjectName("titlebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        bar = QHBoxLayout(self)
        bar.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Mixtape")
        title.setObjectName("title")
        title.setAttribute(Qt.WA_TransparentForMouseEvents)
        bar.addWidget(title)
        bar.addStretch()
        self.buttons = []
        for text, name, handler in (("—", "caption", window.showMinimized),
                                    ("✕", "close", window.close)):
            button = QPushButton(text)
            button.setObjectName(name)
            button.clicked.connect(handler)
            bar.addWidget(button)
            self.buttons.append(button)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.window_ref.pos()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.window_ref.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None



class MixtapeWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Mixtape")
        self.resize(1000, 760)
        self.setMinimumWidth(780)
        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(APP_QSS)
        self._drag_offset = None
        QApplication.instance().installEventFilter(self)

        self.worker = DownloadWorker()
        self.thread = None
        self.resolver = None
        self.last_folder = None
        self.downloaded = []

        self._build_ui()
        self.player.resolve_track = resolve_track_for_player
        self.poll = QTimer(self, interval=100)
        self.poll.timeout.connect(self._poll_worker)
        self.poll.start()

    def eventFilter(self, obj, event):
        """App-wide drag: left-press in the top band (not on a button) moves the window."""
        kind = event.type()
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            if not self._is_interactive(obj):
                self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        elif kind == QEvent.MouseMove and self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        elif kind == QEvent.MouseButtonRelease:
            self._drag_offset = None
        return super().eventFilter(obj, event)

    def _is_interactive(self, obj):
        """True if the clicked widget or any parent is a control that should keep its own clicks."""
        w = obj
        while isinstance(w, QWidget):
            if w is self:
                return False
            if isinstance(w, (QPushButton, QLineEdit, QSlider, QListWidget, QAbstractScrollArea)):
                return True
            if isinstance(w, QLabel) and w.openExternalLinks():
                return True
            w = w.parentWidget()
        return False

    # ---- layout ----
    def _build_ui(self):
        self.player = PlayerWidget()
        self.player.play_link_button.clicked.connect(self._play_link)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 12, 20, 16)
        root.setSpacing(12)

        root.addWidget(TitleBar(self))

        card = QFrame()
        card.setObjectName("card")
        form = QVBoxLayout(card)
        form.setContentsMargins(18, 16, 18, 16)
        form.setSpacing(8)

        form.addWidget(self._step("01  YOUTUBE LINK"))
        self.link_input = QLineEdit()
        self.link_input.setPlaceholderText("Paste a YouTube video or playlist link")
        self.link_input.textChanged.connect(self._update_action_label)
        form.addWidget(self.link_input)

        form.addWidget(self._step("02  OUTPUT FOLDER"))
        folder_row = QHBoxLayout()
        self.folder_input = QLineEdit(str(DEFAULT_FOLDER))
        folder_row.addWidget(self.folder_input, 1)
        browse = QPushButton("BROWSE")
        browse.clicked.connect(self._browse)
        folder_row.addWidget(browse)
        form.addLayout(folder_row)

        form.addWidget(self._step("03  MP3 QUALITY"))
        self.quality = QComboBox()
        for kbps in ("128", "192", "256", "320"):
            self.quality.addItem(f"{kbps} kbps", kbps)
        self.quality.setCurrentIndex(1)
        form.addWidget(self.quality)

        buttons = QHBoxLayout()
        self.action_button = QPushButton("+ DOWNLOAD TRACK")
        self.action_button.setObjectName("primary")
        self.action_button.clicked.connect(self._start_download)
        self.pause_button = QPushButton("PAUSE")
        self.pause_button.clicked.connect(self._pause)
        self.continue_button = QPushButton("CONTINUE")
        self.continue_button.clicked.connect(self._continue)
        self.cancel_button = QPushButton("CANCEL")
        self.cancel_button.clicked.connect(self._cancel)
        open_button = QPushButton("OPEN FOLDER")
        open_button.clicked.connect(self._open_folder)
        for button in (self.action_button, self.pause_button,
                       self.continue_button, self.cancel_button, open_button):
            buttons.addWidget(button)
        form.addLayout(buttons)
        self._set_download_controls(False)

        self.status = QLabel("Paste a YouTube link to get started.")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        form.addWidget(self.status)
        form.addWidget(self.progress)
        root.addWidget(card)

        player_card = QFrame()
        player_card.setObjectName("playerCard")
        player_layout = QVBoxLayout(player_card)
        player_layout.setContentsMargins(16, 16, 16, 16)
        player_layout.addWidget(self.player)
        root.addWidget(player_card, 1)

        footer = QHBoxLayout()
        made = QLabel("Made by ez · @qhc_")
        made.setObjectName("footer")
        footer.addWidget(made)
        footer.addStretch()
        link = QLabel('<a style="color:#cf1f28;text-decoration:none" '
                      'href="https://x.com/TI2y0">Developer on X ↗</a>')
        link.setObjectName("link")
        link.setOpenExternalLinks(True)
        footer.addWidget(link)
        root.addLayout(footer)
        self._update_action_label()

    @staticmethod
    def _step(text):
        label = QLabel(text)
        label.setObjectName("step")
        return label

    # ---- glass ----
    def showEvent(self, event):
        super().showEvent(event)
        apply_win11_glass(int(self.winId()))

    # ---- helpers ----
    def _set_status(self, text):
        self.status.setText(text)

    def _set_download_controls(self, running):
        self.pause_button.setEnabled(running and not self.worker.is_paused)
        self.continue_button.setEnabled(running and self.worker.is_paused)
        self.cancel_button.setEnabled(running)
        self.action_button.setEnabled(not running)
        self.player.play_link_button.setEnabled(not running)

    def _update_action_label(self):
        url = self.link_input.text().strip()
        playlist = bool(url) and is_playlist_url(url)
        self.action_button.setText("+ DOWNLOAD PLAYLIST" if playlist else "+ DOWNLOAD TRACK")

    def _mode(self):
        return "playlist" if is_playlist_url(self.link_input.text().strip()) else "video"

    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose output folder", self.folder_input.text())
        if folder:
            self.folder_input.setText(folder)

    def _open_folder(self):
        folder = Path(self.last_folder or self.folder_input.text())
        if folder.exists():
            os.startfile(folder)
        else:
            self._set_status("That folder does not exist yet.")

    # ---- download ----
    def _start_download(self):
        url = self.link_input.text().strip()
        mode = self._mode()
        try:
            validate_youtube_url(url, mode)
        except ValueError as error:
            self._set_status(str(error))
            return
        folder = Path(self.folder_input.text().strip() or DEFAULT_FOLDER)
        self.last_folder = str(folder)
        self.downloaded = []
        self.progress.setValue(0)
        self._set_status("Starting download…")
        self.worker.start(url, folder, self.quality.currentData(), mode)
        self._set_download_controls(True)

    def _pause(self):
        self.worker.pause()
        self._set_status("Paused.")
        self._set_download_controls(True)

    def _continue(self):
        self.worker.resume()
        self._set_status("Resuming…")
        self._set_download_controls(True)

    def _cancel(self):
        self.worker.cancel()
        self._set_status("Cancelling…")

    def _poll_worker(self):
        while True:
            try:
                kind, payload = self.worker.events.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                text, percent = payload
                self._set_status(text)
                self.progress.setValue(int(percent))
            elif kind == "status":
                self._set_status(payload)
            elif kind == "complete":
                self._set_status("Download complete.")
                self.progress.setValue(100)
                self._finish_download()
            elif kind == "partial":
                self._set_status(payload)
                self._finish_download()
            elif kind == "error":
                self._set_status(f"Error: {payload}")
                self._finish_download()
            elif kind == "cancelled":
                self._set_status("Download cancelled.")
                self._finish_download()
        if not self.worker.is_running:
            self._set_download_controls(False)

    def _finish_download(self):
        self._set_download_controls(False)
        folder = Path(self.last_folder or self.folder_input.text())
        tracks = sorted(folder.rglob("*.mp3"), key=lambda p: str(p).lower())
        if tracks:
            queue = [(path.stem, str(path)) for path in tracks]
            self.player.set_queue(queue)

    # ---- streaming ----
    def _play_link(self):
        url = self.link_input.text().strip()
        mode = self._mode()
        try:
            validate_youtube_url(url, mode)
        except ValueError as error:
            self._set_status(str(error))
            return
        self._set_status("Resolving stream…")
        self._run_resolver("playlist" if mode == "playlist" else "video", url)

    def _run_resolver(self, kind, url):
        self.thread = QThread(self)
        self.resolver = Resolver(kind, url)
        self.resolver.moveToThread(self.thread)
        self.thread.started.connect(self.resolver.run)
        self.resolver.done.connect(self._on_resolved)
        self.resolver.failed.connect(self._on_resolve_failed)
        self.resolver.done.connect(self.thread.quit)
        self.resolver.failed.connect(self.thread.quit)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.start()

    def _on_resolved(self, kind, result):
        if kind == "playlist":
            tracks = [(title, watch) for title, watch in result if watch]
            if not tracks:
                self._set_status("No tracks found in that playlist.")
                return
            self.player.set_queue(tracks)
            self._set_status(f"Streaming {len(tracks)} tracks.")
        else:
            title, _duration, direct, thumb, headers = result
            proxy = start_stream_proxy(direct, headers)
            self.player.set_queue([(title, proxy)])
            self.player.set_artwork_async(thumb)
            self._set_status(f"Streaming: {title}")

    def _on_resolve_failed(self, message):
        self._set_status(f"Could not resolve link: {message}")

    def closeEvent(self, event):
        self.worker.cancel()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    if ICON_PATH.exists():
        from PySide6.QtGui import QIcon
        app.setWindowIcon(QIcon(str(ICON_PATH)))
    window = MixtapeWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
