import ctypes
import queue
import os
import sys
import threading
import tkinter as tk
import webbrowser
from ctypes import wintypes
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk
from urllib.parse import parse_qs, urlsplit

import imageio_ffmpeg
import yt_dlp
from yt_dlp.utils import DownloadError


APP_NAME = "Mixtape"
DEVELOPER_X = "https://x.com/TI2y0"
ICON_ASSET = "image/app.ico"
UI_FONT = "Segoe UI"
TITLE_FONTS = ("Segoe UI Black", "Segoe UI Variable Display", "Segoe UI")
ICON_FONTS = ("Segoe Fluent Icons", "Segoe MDL2 Assets")
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}

# The original dark design, used when the glass effect is unsupported.
SOLID_COLORS = {
    "background": "#000000",
    "panel": "#000000",
    "input": "#111111",
    "input_disabled": "SystemButtonFace",
    "button": "#111111",
    "text": "#ffffff",
    "muted": "#d0d0d0",
    "text_disabled": "SystemDisabledText",
    "accent": "#5f0000",
    "accent_hover": "#7a1a1a",
    "hover": "#2e2e2e",
    "border": "#2e2e2e",
    "focus": "#ffffff",
    "trough": "#181818",
    "caption_hover": "#2e2e2e",
    "close_hover": "#c42b1c",
}

# Colours for the glass window. Tk paints without an alpha channel, so every
# pixel is added on top of the dark blurred glass: pure black is fully
# see-through and any other colour lightens the glass by its own value. The
# buttons are made solid (see GlassBackdrop.make_solid), so their colours are
# shown exactly as written.
GLASS_COLORS = {
    "background": "#000000",
    "panel": "#181818",
    "input": "#2a2a2a",
    "input_disabled": "#1e1e1e",
    "button": "#333333",
    "text": "#ffffff",
    "muted": "#c4c4c4",
    "text_disabled": "#959595",
    "accent": "#b3121a",
    "accent_hover": "#cf1f28",
    "hover": "#474747",
    "border": "#3c3c3c",
    "focus": "#ffffff",
    "trough": "#2c2c2c",
    "caption_hover": "#2e2e2e",
    "close_hover": "#c42b1c",
}

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38  # Windows 11 build 22621 and newer.
DWMWCP_ROUND = 2
DWMSBT_NONE = 1
WCA_ACCENT_POLICY = 19
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
GLASS_TINT = 0x80101010  # ABGR
GWL_EXSTYLE = -20
GWLP_WNDPROC = -4
WS_EX_LAYERED = 0x00080000
LWA_ALPHA = 0x2
WM_NCCALCSIZE = 0x0083
WM_NCLBUTTONDOWN = 0x00A1
HTCAPTION = 2
SM_CYFRAME = 33
SM_CXPADDEDBORDER = 92
SWP_FRAME_CHANGED_ONLY = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(
    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


def resource_path(relative_path):
    bundle_dir = getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)
    return Path(bundle_dir) / relative_path


def windows_build():
    """The real Windows build number (not affected by compatibility shims)."""
    if sys.platform != "win32":
        return 0

    class OSVERSIONINFOW(ctypes.Structure):
        _fields_ = [
            ("dwOSVersionInfoSize", wintypes.DWORD),
            ("dwMajorVersion", wintypes.DWORD),
            ("dwMinorVersion", wintypes.DWORD),
            ("dwBuildNumber", wintypes.DWORD),
            ("dwPlatformId", wintypes.DWORD),
            ("szCSDVersion", wintypes.WCHAR * 128),
        ]

    try:
        info = OSVERSIONINFOW(dwOSVersionInfoSize=ctypes.sizeof(OSVERSIONINFOW))
        if ctypes.WinDLL("ntdll").RtlGetVersion(ctypes.byref(info)) == 0:
            return info.dwBuildNumber
    except Exception:
        pass
    try:
        return sys.getwindowsversion().build
    except Exception:
        return 0


_WIN32 = None


def win32():
    """user32 and dwmapi with argument types set, or None when unavailable."""
    global _WIN32
    if _WIN32 is None:
        try:
            user32 = ctypes.WinDLL("user32")
            dwmapi = ctypes.WinDLL("dwmapi")
            user32.GetParent.argtypes = [wintypes.HWND]
            user32.GetParent.restype = wintypes.HWND
            get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
            get_long.argtypes = [wintypes.HWND, ctypes.c_int]
            get_long.restype = ctypes.c_ssize_t
            set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
            set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
            set_long.restype = ctypes.c_ssize_t
            user32.CallWindowProcW.argtypes = [
                ctypes.c_ssize_t,
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            ]
            user32.CallWindowProcW.restype = LRESULT
            user32.SetLayeredWindowAttributes.argtypes = [
                wintypes.HWND,
                wintypes.DWORD,
                ctypes.c_ubyte,
                wintypes.DWORD,
            ]
            user32.SetWindowPos.argtypes = [
                wintypes.HWND,
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            user32.SendMessageW.argtypes = [
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            ]
            user32.SendMessageW.restype = LRESULT
            user32.PostMessageW.argtypes = [
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            ]
            user32.IsZoomed.argtypes = [wintypes.HWND]
            user32.SetWindowCompositionAttribute.argtypes = [
                wintypes.HWND,
                ctypes.POINTER(WINDOWCOMPOSITIONATTRIBDATA),
            ]
            user32.SetWindowCompositionAttribute.restype = wintypes.BOOL
            dwmapi.DwmSetWindowAttribute.argtypes = [
                wintypes.HWND,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
            _WIN32 = (user32, dwmapi, get_long, set_long)
        except Exception:
            _WIN32 = False
    return _WIN32 or None


def set_dwm_attribute(hwnd, attribute, value):
    data = ctypes.c_int(value)
    result = win32()[1].DwmSetWindowAttribute(
        hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data)
    )
    return result == 0


def window_handle(root):
    """Tk's widget window sits inside a wrapper; the wrapper is the real top-level window."""
    return win32()[0].GetParent(root.winfo_id())


class ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint),
        ("AnimationId", ctypes.c_int),
    ]


class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


class NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


class GlassBackdrop:
    """Dark blurred glass behind the whole Tk window, on Windows 11 only.

    Windows' documented Acrylic backdrop (DWMWA_SYSTEMBACKDROP_TYPE) adds a
    fixed, light luminosity layer that washes Tk's colours out, so the glass
    uses the accent policy of SetWindowCompositionAttribute instead: it blurs
    the windows behind, keeps their colours, holds the brightness dark and
    stays glass while the window is inactive. Best effort: on any failure
    apply() returns False and the app keeps the solid design.
    """

    def __init__(self, root):
        self.root = root
        self.build = windows_build()
        self.supported = self.build >= 22000 and win32() is not None

    def apply(self):
        try:
            hwnd = window_handle(self.root)
            if not hwnd:
                return False
            # Dark window frame, so it suits the dark glass and the white text.
            set_dwm_attribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, 1)
            if self.build >= 22621:
                # No system backdrop under the glass.
                set_dwm_attribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_NONE)
            accent = ACCENT_POLICY(ACCENT_ENABLE_ACRYLICBLURBEHIND, 2, GLASS_TINT, 0)
            data = WINDOWCOMPOSITIONATTRIBDATA(
                WCA_ACCENT_POLICY,
                ctypes.cast(ctypes.byref(accent), ctypes.c_void_p),
                ctypes.sizeof(accent),
            )
            return bool(win32()[0].SetWindowCompositionAttribute(hwnd, ctypes.byref(data)))
        except Exception:
            return False

    @staticmethod
    def make_solid(widget):
        """Draw a widget fully opaque on top of the glass.

        Every Tk widget is its own child window; a layered child window with
        alpha 255 is composed as a solid surface instead of being added onto
        the glass.
        """
        try:
            user32, _dwmapi, get_long, set_long = win32()
            hwnd = widget.winfo_id()
            set_long(hwnd, GWL_EXSTYLE, get_long(hwnd, GWL_EXSTYLE) | WS_EX_LAYERED)
            return bool(user32.SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA))
        except Exception:
            return False


class CustomFrame:
    """Hands the title bar area to the app, so the glass and the UI fill the window.

    The window keeps its normal frame, so the taskbar, minimise, snapping and
    resizing from the sides and bottom still work. WM_NCCALCSIZE simply stops
    Windows from reserving space for the title bar; the app draws its own
    title and window buttons. Best effort: on failure apply() returns False and
    the normal title bar stays.
    """

    def __init__(self, root):
        self.root = root
        self.hwnd = None
        self._old_proc = None
        self._proc = WNDPROC(self._window_proc)  # keep a reference while the window lives

    def apply(self):
        api = win32()
        if api is None:
            return False
        user32, _dwmapi, _get_long, set_long = api
        try:
            hwnd = window_handle(self.root)
            if not hwnd:
                return False
            self.border = user32.GetSystemMetrics(SM_CYFRAME) + user32.GetSystemMetrics(
                SM_CXPADDEDBORDER
            )
            self.hwnd = hwnd
            proc_address = ctypes.cast(self._proc, ctypes.c_void_p).value
            self._old_proc = set_long(hwnd, GWLP_WNDPROC, proc_address)
            if not self._old_proc:
                return False
            set_dwm_attribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
            user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_FRAME_CHANGED_ONLY)
            return True
        except Exception:
            return False

    def _window_proc(self, hwnd, message, wparam, lparam):
        user32 = win32()[0]
        params = None
        if message == WM_NCCALCSIZE and wparam:
            try:
                params = ctypes.cast(
                    ctypes.c_void_p(lparam), ctypes.POINTER(NCCALCSIZE_PARAMS)
                ).contents
                top = params.rgrc[0].top
            except Exception:
                params = None
        result = user32.CallWindowProcW(self._old_proc, hwnd, message, wparam, lparam)
        if params is not None:
            # Keep the client area up to the top edge instead of below a title
            # bar. A maximised window hangs its frame off screen, so leave that.
            params.rgrc[0].top = top + (self.border if user32.IsZoomed(hwnd) else 0)
        return result

    def drag(self):
        """Move the window like its title bar (with Windows snapping).

        The message is posted, not sent: Windows' move loop must start from
        Tk's own event loop. Started inside a Python callback, Tk would call
        back into Python during the move without a thread state and Python
        would abort the whole app.
        """
        user32 = win32()[0]
        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        user32.ReleaseCapture()
        position = ((point.y & 0xFFFF) << 16) | (point.x & 0xFFFF)
        user32.PostMessageW(self.hwnd, WM_NCLBUTTONDOWN, HTCAPTION, position)


def pick_font(root, families, fallback):
    available = set(tkfont.families(root))
    return next((family for family in families if family in available), fallback)


class MixtapeApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("1000x700")
        self.root.minsize(780, 640)
        self.root.resizable(True, True)
        try:
            self.root.iconbitmap(str(resource_path(ICON_ASSET)))
        except tk.TclError:
            pass  # Missing or unreadable icon: keep the default Tk icon.

        self.glass = GlassBackdrop(root)
        self.glass_on = self.glass.supported
        self.frame = CustomFrame(root)
        self.frame_on = False
        self.colors = dict(GLASS_COLORS if self.glass_on else SOLID_COLORS)
        self.themed_widgets = []
        self.buttons = []
        self.themed(self.root, bg="background")

        self.events = queue.Queue()
        self.cancel_requested = threading.Event()
        self.pause_requested = threading.Event()
        self.is_running = False
        self.is_paused = False
        self.close_when_finished = False

        self.url_var = tk.StringVar()
        self.mode_var = tk.StringVar(value="playlist")
        self.current_download_mode = "playlist"
        self.folder_var = tk.StringVar(
            value=str(Path.home() / "Music" / "Playlist MP3")
        )
        self.quality_var = tk.StringVar(value="192 kbps")
        self.status_var = tk.StringVar(
            value="Paste a YouTube playlist link to get started."
        )

        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self.configure_styles()

        page = self.themed(tk.Frame(root, padx=32, pady=16), bg="background")
        page.place(x=24, y=24, relwidth=1, relheight=1, width=-48, height=-48)
        page.columnconfigure(0, weight=1)

        top_bar = self.themed(tk.Frame(page), bg="background")
        top_bar.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        self.title_label = self.themed(
            tk.Label(
                top_bar,
                text=APP_NAME,
                font=(pick_font(root, TITLE_FONTS, UI_FONT), 30, "bold"),
            ),
            bg="background",
            fg="text",
        )
        self.title_label.pack(side="left")
        self.drag_widgets = {self.root, page, top_bar, self.title_label}

        card = self.themed(
            tk.Frame(page, padx=22, pady=14, highlightthickness=1),
            bg="panel",
            highlightbackground="border",
        )
        card.grid(row=1, column=0, sticky="ew")
        card.columnconfigure(0, weight=1)

        self.make_label(card, "01   DOWNLOAD TYPE").grid(
            row=0, column=0, sticky="w"
        )
        mode_row = self.themed(tk.Frame(card), bg="panel")
        mode_row.grid(row=1, column=0, sticky="w", pady=(6, 10))
        self.mode_buttons = (
            self.make_mode_button(mode_row, "PLAYLIST", "playlist"),
            self.make_mode_button(mode_row, "SINGLE VIDEO", "video"),
        )
        self.mode_buttons[0].pack(side="left")
        self.mode_buttons[1].pack(side="left", padx=(8, 0))

        self.make_label(card, "02   YOUTUBE LINK").grid(
            row=2, column=0, sticky="w"
        )
        self.url_entry = self.make_entry(card, self.url_var)
        self.url_entry.grid(row=3, column=0, sticky="ew", pady=(6, 10))

        self.make_label(card, "03   OUTPUT FOLDER").grid(
            row=4, column=0, sticky="w"
        )
        destination_row = self.themed(tk.Frame(card), bg="panel")
        destination_row.grid(row=5, column=0, sticky="ew", pady=(6, 10))
        destination_row.columnconfigure(0, weight=1)
        self.folder_entry = self.make_entry(destination_row, self.folder_var)
        self.folder_entry.grid(row=0, column=0, sticky="ew")
        self.browse_button = self.make_button(
            destination_row, "BROWSE", command=self.choose_folder, secondary=True
        )
        self.browse_button.grid(row=0, column=1, padx=(10, 0))

        options_row = self.themed(tk.Frame(card), bg="panel")
        options_row.grid(row=6, column=0, sticky="ew", pady=(0, 10))
        self.make_label(options_row, "04   MP3 QUALITY").pack(anchor="w")
        self.quality_box = ttk.Combobox(
            options_row,
            textvariable=self.quality_var,
            values=("128 kbps", "192 kbps", "256 kbps", "320 kbps"),
            state="readonly",
            width=14,
            style="MC3.TCombobox",
        )
        self.quality_box.pack(anchor="w", pady=(8, 0))

        self.mode_hint = self.themed(
            tk.Label(
                options_row,
                text="Tracks unavailable to download are skipped; other tracks continue.",
                font=(UI_FONT, 9),
            ),
            bg="panel",
            fg="muted",
        )
        self.mode_hint.pack(anchor="w", pady=(8, 0))

        button_row = self.themed(tk.Frame(card), bg="panel")
        button_row.grid(row=7, column=0, sticky="ew", pady=(10, 0))
        self.start_button = self.make_button(
            button_row,
            "✦   DOWNLOAD PLAYLIST",
            command=self.start_download,
        )
        self.start_button.pack(side="left", fill="x", expand=True)
        self.pause_button = self.make_button(
            button_row,
            "PAUSE",
            command=self.pause_download,
            secondary=True,
            state="disabled",
        )
        self.pause_button.pack(side="left", padx=(10, 0))
        self.continue_button = self.make_button(
            button_row,
            "CONTINUE",
            command=self.continue_download,
            secondary=True,
            state="disabled",
        )
        self.continue_button.pack(side="left", padx=(10, 0))
        self.open_folder_button = self.make_button(
            button_row, "OPEN FOLDER", command=self.open_folder, secondary=True
        )
        self.open_folder_button.pack(side="left", padx=(10, 0))
        self.cancel_button = self.make_button(
            button_row,
            "CANCEL",
            command=self.cancel_download,
            secondary=True,
            state="disabled",
        )
        self.cancel_button.pack(side="left", padx=(10, 0))

        status_panel = self.themed(tk.Frame(page), bg="background")
        status_panel.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        status_panel.columnconfigure(0, weight=1)
        self.status_label = self.themed(
            tk.Label(
                status_panel,
                textvariable=self.status_var,
                font=(UI_FONT, 10),
                anchor="w",
                wraplength=820,
            ),
            bg="background",
            fg="text",
        )
        self.status_label.grid(row=0, column=0, sticky="ew")
        self.progress = ttk.Progressbar(
            status_panel,
            mode="determinate",
            maximum=100,
            style="MC3.Horizontal.TProgressbar",
        )
        self.progress.grid(row=1, column=0, sticky="ew", pady=(8, 0))

        footer = self.themed(tk.Frame(page), bg="background")
        footer.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        footer.columnconfigure(0, weight=1)
        self.themed(
            tk.Label(footer, text="Made by ez  ·  @qhc_", font=(UI_FONT, 10)),
            bg="background",
            fg="text",
        ).grid(row=0, column=0, sticky="w")
        self.x_link = self.themed(
            tk.Label(
                footer,
                text="Developer on X  ↗",
                font=(UI_FONT, 10, "bold", "underline"),
                cursor="hand2",
            ),
            bg="background",
            fg="text",
        )
        self.x_link.grid(row=0, column=1, sticky="e")
        self.x_link.bind("<Button-1>", lambda _event: self.open_developer_x())
        self.x_link.bind(
            "<Enter>", lambda _event: self.x_link.configure(fg=self.colors["text"])
        )
        self.x_link.bind(
            "<Leave>", lambda _event: self.x_link.configure(fg=self.colors["text"])
        )

        self.caption = self.themed(tk.Frame(root), bg="background")
        icon_font = pick_font(root, ICON_FONTS, None)
        if icon_font:
            glyphs, caption_font = ("", "", ""), (icon_font, 8)
            self.maximize_glyphs = ("", "")
        else:
            glyphs, caption_font = ("—", "□", "✕"), (UI_FONT, 11)
            self.maximize_glyphs = ("□", "❐")
        self.caption_buttons = []
        for glyph, command, hover in (
            (glyphs[0], self.root.iconify, "caption_hover"),
            (glyphs[1], self.toggle_maximize, "caption_hover"),
            (glyphs[2], self.close_window, "close_hover"),
        ):
            button = self.themed(
                tk.Label(self.caption, text=glyph, font=caption_font, padx=18, pady=9),
                bg="background",
                fg="text",
            )
            button.pack(side="left")
            button.bind(
                "<Enter>", lambda _event, b=button, h=hover: b.configure(bg=self.colors[h])
            )
            button.bind(
                "<Leave>", lambda _event, b=button: b.configure(bg=self.colors["background"])
            )
            button.bind(
                "<ButtonRelease-1>", lambda event, c=command: self.caption_click(event, c)
            )
            self.caption_buttons.append(button)
        self.maximize_button = self.caption_buttons[1]

        self.root.protocol("WM_DELETE_WINDOW", self.close_window)
        self.root.bind("<Configure>", self.resize_layout)
        self.root.bind("<Button-1>", self.start_drag, add="+")
        self.root.bind("<Double-Button-1>", self.title_double_click, add="+")
        self.root.after(100, self.process_events)

        # Windows can only style the real window once Tk has created and drawn it.
        self.root.update_idletasks()
        if self.glass_on and not self.glass.apply():
            self.use_solid_design()
        if self.glass_on:
            for button in self.buttons + list(self.mode_buttons):
                self.glass.make_solid(button)
        self.frame_on = self.frame.apply()
        if self.frame_on:
            self.caption.place(relx=1, x=0, y=0, anchor="ne")
            self.caption.lift()
        # Fit the window to its content, so nothing is ever cut off.
        self.root.update_idletasks()
        needed = page.winfo_reqheight() + 48
        self.root.minsize(780, needed)
        self.root.geometry(f"1000x{needed + 32}")

    def themed(self, widget, **roles):
        """Colour a widget from the palette and remember it for theme switches."""
        self.themed_widgets.append((widget, roles))
        widget.configure(**{option: self.colors[role] for option, role in roles.items()})
        return widget

    def configure_styles(self):
        self.style.configure(
            "MC3.Horizontal.TProgressbar",
            troughcolor=self.colors["trough"],
            background="#ffffff",
            bordercolor=self.colors["input"],
            lightcolor="#ffffff",
            darkcolor="#ffffff",
            thickness=8,
        )
        self.style.configure(
            "MC3.TCombobox",
            fieldbackground=self.colors["input"],
            background=self.colors["panel"],
            foreground=self.colors["text"],
            arrowcolor=self.colors["text"],
            bordercolor=self.colors["border"],
            lightcolor=self.colors["border"],
            darkcolor=self.colors["border"],
            padding=(10, 8),
            font=(UI_FONT, 10),
        )
        self.style.map(
            "MC3.TCombobox",
            fieldbackground=[("readonly", self.colors["input"])],
            foreground=[("readonly", self.colors["text"])],
            selectbackground=[("readonly", self.colors["input"])],
            selectforeground=[("readonly", self.colors["text"])],
        )

    def use_solid_design(self):
        """The glass could not be applied: fall back to the original dark design."""
        self.glass_on = False
        self.colors = dict(SOLID_COLORS)
        for widget, roles in self.themed_widgets:
            widget.configure(
                **{option: self.colors[role] for option, role in roles.items()}
            )
        for button in self.buttons:
            self.set_button_state(button, button["state"])
        self.configure_styles()

    def resize_layout(self, event):
        if event.widget is self.root:
            self.status_label.configure(wraplength=max(360, event.width - 80))
            if self.frame_on:
                zoomed = self.root.state() == "zoomed"
                self.maximize_button.configure(text=self.maximize_glyphs[zoomed])

    def start_drag(self, event):
        if self.frame_on and event.widget in self.drag_widgets:
            self.frame.drag()

    def title_double_click(self, event):
        if self.frame_on and event.widget in self.drag_widgets:
            self.toggle_maximize()

    def toggle_maximize(self):
        self.root.state("normal" if self.root.state() == "zoomed" else "zoomed")

    @staticmethod
    def caption_click(event, command):
        widget = event.widget
        if 0 <= event.x < widget.winfo_width() and 0 <= event.y < widget.winfo_height():
            command()

    def make_label(self, parent, text):
        return self.themed(
            tk.Label(parent, text=text, font=(UI_FONT, 10, "bold")),
            bg="panel",
            fg="text",
        )

    def make_entry(self, parent, variable):
        return self.themed(
            tk.Entry(
                parent,
                textvariable=variable,
                selectbackground="#2f4960",
                relief="flat",
                highlightthickness=1,
                font=(UI_FONT, 10),
            ),
            bg="input",
            fg="text",
            insertbackground="text",
            highlightbackground="border",
            highlightcolor="focus",
            disabledbackground="input_disabled",
            disabledforeground="text_disabled",
        )

    def make_button(
        self, parent, text, command, secondary=False, state="normal"
    ):
        background = "button" if secondary else "accent"
        hover = "hover" if secondary else "accent_hover"
        button = self.themed(
            tk.Button(
                parent,
                text=text,
                command=command,
                state=state,
                bg=self.colors[background],
                relief="flat",
                borderwidth=0,
                padx=16,
                pady=12,
                cursor="hand2",
                font=(UI_FONT, 10, "bold"),
            ),
            fg="text",
            activebackground=hover,
            activeforeground="text",
            disabledforeground="muted",
        )
        button.bind("<Enter>", lambda _event: button.configure(bg=self.colors[hover]))
        button.bind(
            "<Leave>",
            lambda _event: button.configure(
                bg=self.colors[background]
                if button["state"] == "normal"
                else self.colors["button"]
            ),
        )
        self.buttons.append(button)
        return button

    def choose_folder(self):
        folder = filedialog.askdirectory(
            title="Choose where to save MP3 files",
            initialdir=self.folder_var.get() or str(Path.home()),
        )
        if folder:
            self.folder_var.set(folder)

    def open_folder(self):
        folder = Path(self.folder_var.get().strip()).expanduser()
        if not folder.is_absolute():
            messagebox.showerror(
                "Invalid folder",
                "Choose an absolute folder path first.",
                parent=self.root,
            )
            return
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(folder)
        except OSError as error:
            messagebox.showerror("Could not open folder", str(error), parent=self.root)

    def open_developer_x(self):
        try:
            if not webbrowser.open_new_tab(DEVELOPER_X):
                raise OSError("No browser could open the X profile.")
        except OSError as error:
            messagebox.showerror(
                "Could not open X",
                f"Open this link in your browser:\n{DEVELOPER_X}\n\n{error}",
                parent=self.root,
            )

    def make_mode_button(self, parent, text, mode):
        return self.themed(
            tk.Radiobutton(
                parent,
                text=text,
                variable=self.mode_var,
                value=mode,
                command=self.update_mode_labels,
                indicatoron=False,
                relief="flat",
                borderwidth=0,
                padx=14,
                pady=9,
                cursor="hand2",
                font=(UI_FONT, 9, "bold"),
            ),
            bg="button",
            fg="text",
            selectcolor="accent",
            activebackground="hover",
            activeforeground="text",
            disabledforeground="text_disabled",
        )

    def update_mode_labels(self):
        if self.mode_var.get() == "video":
            self.start_button.configure(text="✦   DOWNLOAD SINGLE VIDEO")
            self.mode_hint.configure(
                text="Only the linked video will be downloaded, not its playlist."
            )
        else:
            self.start_button.configure(text="✦   DOWNLOAD PLAYLIST")
            self.mode_hint.configure(
                text="Tracks unavailable to download are skipped; other tracks continue."
            )

    def start_download(self):
        url = self.url_var.get().strip()
        mode = self.mode_var.get()
        try:
            self.validate_youtube_url(url, mode)
        except ValueError as error:
            messagebox.showerror("Invalid YouTube link", str(error), parent=self.root)
            return

        destination = Path(self.folder_var.get().strip()).expanduser()
        if not destination.is_absolute():
            messagebox.showerror(
                "Invalid folder",
                "Choose an absolute folder path for the MP3 files.",
                parent=self.root,
            )
            return

        self.cancel_requested.clear()
        self.pause_requested.clear()
        self.is_paused = False
        self.current_download_mode = mode
        self.is_running = True
        self.set_controls_running(True)
        self.status_var.set(
            "Starting video download..."
            if mode == "video"
            else "Starting playlist download..."
        )
        self.progress.configure(value=0)
        threading.Thread(
            target=self.download_media,
            args=(
                url,
                destination,
                self.quality_var.get().split()[0],
                mode,
            ),
            daemon=True,
        ).start()

    @staticmethod
    def validate_youtube_url(url, mode="playlist"):
        try:
            parsed = urlsplit(url)
            host = (parsed.hostname or "").lower()
        except ValueError as error:
            raise ValueError("Enter a valid YouTube playlist URL.") from error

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

    def download_media(self, url, destination, quality="192", mode="playlist"):
        try:
            destination.mkdir(parents=True, exist_ok=True)
            single_video = mode == "video"
            errors = []
            completed_tracks = [0]
            active_track = [None]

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
                        self.events.put(
                            ("progress", (f"Downloading {track} (0%)", 0))
                        )
                    percent = data.get("_percent")
                    if percent is None:
                        downloaded = data.get("downloaded_bytes")
                        total = data.get("total_bytes") or data.get("total_bytes_estimate")
                        if downloaded is not None and total:
                            percent = 100 * downloaded / total
                    if percent is None:
                        self.events.put(("status", f"Downloading {track}..."))
                    else:
                        percent = max(0, min(100, float(percent)))
                        overall = round(percent * 0.85)
                        if not (new_track and overall == 0):
                            self.events.put(
                                (
                                    "progress",
                                    (f"Downloading {track} · {overall}%", overall),
                                )
                            )
                elif data.get("status") == "finished":
                    self.events.put(
                        (
                            "progress",
                            (f"Download complete · Converting {track} (85%)", 85),
                        )
                    )

            def report_postprocessor(data):
                self.wait_if_paused()
                if self.cancel_requested.is_set():
                    raise DownloadError("Download cancelled.")
                info = data.get("info_dict") or {}
                track = track_description(info)
                if data.get("postprocessor") != "FFmpegExtractAudio":
                    return
                if data.get("status") == "started":
                    self.events.put(
                        ("progress", (f"Converting {track} to MP3 (90%)", 90))
                    )
                elif data.get("status") == "finished":
                    completed_tracks[0] += 1
                    self.events.put(("progress", (f"Finished {track} (100%)", 100)))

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
                else str(
                    destination
                    / "%(playlist_title)s"
                    / "%(playlist_index)03d - %(title)s.%(ext)s"
                )
            )
            options = {
                "format": "bestaudio/best",
                "outtmpl": output_template,
                "noplaylist": single_video,
                "ignoreerrors": True,
                "continuedl": True,
                "nopart": False,
                "nooverwrites": True,
                "download_archive": str(destination / ".yt-dlp-download-archive.txt"),
                "socket_timeout": 5,
                "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
                "postprocessors": [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": quality,
                    }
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
                self.events.put(("cancelled", None))
            elif (result or errors) and completed_tracks[0]:
                partial_message = (
                    "The video was saved as MP3, but yt-dlp reported a warning."
                    if single_video
                    else "Some tracks could not be downloaded and were skipped. "
                    "The other MP3 files were saved."
                )
                self.events.put(
                    ("partial", partial_message)
                )
            elif result or errors:
                detail = "\n".join(errors) or f"yt-dlp exited with status {result}."
                self.events.put(("error", detail))
            else:
                self.events.put(("complete", None))
        except DownloadError as error:
            if self.cancel_requested.is_set():
                self.events.put(("cancelled", None))
            else:
                self.events.put(("error", str(error)))
        except Exception as error:
            self.events.put(("error", str(error)))

    def cancel_download(self):
        if self.is_running:
            self.cancel_requested.set()
            self.pause_requested.clear()
            self.is_paused = False
            self.set_button_state(self.pause_button, "disabled")
            self.set_button_state(self.continue_button, "disabled")
            self.cancel_button.configure(state="disabled")
            self.status_var.set("Cancelling download...")

    def pause_download(self):
        if self.is_running and not self.is_paused and not self.cancel_requested.is_set():
            self.is_paused = True
            self.pause_requested.set()
            self.set_button_state(self.pause_button, "disabled")
            self.set_button_state(self.continue_button, "normal")
            self.status_var.set("Download paused. Select Continue to resume.")

    def continue_download(self):
        if self.is_running and self.is_paused and not self.cancel_requested.is_set():
            self.is_paused = False
            self.pause_requested.clear()
            self.set_button_state(self.pause_button, "normal")
            self.set_button_state(self.continue_button, "disabled")
            self.status_var.set("Resuming download...")

    def wait_if_paused(self):
        while self.pause_requested.is_set():
            if self.cancel_requested.is_set():
                raise DownloadError("Download cancelled.")
            self.cancel_requested.wait(0.1)

    def process_events(self):
        try:
            while True:
                event, detail = self.events.get_nowait()
                if event == "status":
                    if not self.is_paused and not self.cancel_requested.is_set():
                        self.status_var.set(detail)
                elif event == "progress":
                    if not self.is_paused and not self.cancel_requested.is_set():
                        status, value = detail
                        self.status_var.set(status)
                        self.progress.configure(value=value)
                else:
                    self.is_running = False
                    self.set_controls_running(False)
                    if event == "complete":
                        self.progress.configure(value=100)
                        self.status_var.set(
                            "Video saved as MP3."
                            if self.current_download_mode == "video"
                            else "Playlist saved as MP3."
                        )
                        messagebox.showinfo(
                            "Download complete",
                            "The playlist has been saved as MP3 files.",
                            parent=self.root,
                        )
                    elif event == "partial":
                        self.status_var.set(
                            "Video saved as MP3 with a warning."
                            if self.current_download_mode == "video"
                            else "Playlist saved with some tracks skipped."
                        )
                        messagebox.showinfo(
                            "Video saved with a warning"
                            if self.current_download_mode == "video"
                            else "Playlist partially downloaded",
                            detail,
                            parent=self.root,
                        )
                    elif event == "cancelled":
                        self.status_var.set("Download cancelled.")
                    else:
                        self.status_var.set("The download did not complete.")
                        messagebox.showerror(
                            "Download failed", detail, parent=self.root
                        )
                    if self.close_when_finished:
                        self.root.destroy()
                        return
        except queue.Empty:
            pass
        self.root.after(100, self.process_events)

    def set_controls_running(self, running):
        state = "disabled" if running else "normal"
        self.url_entry.configure(state=state)
        self.folder_entry.configure(state=state)
        self.quality_box.configure(state="disabled" if running else "readonly")
        for button in self.mode_buttons:
            button.configure(state=state)
        self.set_button_state(self.browse_button, state)
        self.set_button_state(self.start_button, state)
        self.set_button_state(self.open_folder_button, state)
        self.set_button_state(
            self.pause_button,
            "normal" if running and not self.is_paused else "disabled",
        )
        self.set_button_state(
            self.continue_button,
            "normal" if running and self.is_paused else "disabled",
        )
        self.set_button_state(
            self.cancel_button,
            "normal" if running and not self.cancel_requested.is_set() else "disabled",
        )

    def set_button_state(self, button, state):
        button.configure(state=state)
        if state == "disabled":
            button.configure(bg=self.colors["button"])
        elif button is self.start_button:
            button.configure(bg=self.colors["accent"])
        else:
            button.configure(bg=self.colors["button"])

    def close_window(self):
        if self.is_running:
            self.close_when_finished = True
            self.cancel_requested.set()
            self.pause_requested.clear()
            self.is_paused = False
            self.set_button_state(self.pause_button, "disabled")
            self.set_button_state(self.continue_button, "disabled")
            self.set_button_state(self.cancel_button, "disabled")
            self.status_var.set("Cancelling download before closing...")
            return
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    MixtapeApp(window)
    window.mainloop()
