"""Windows 11 dark glass helper and the app stylesheet (no window logic here)."""

import ctypes
import sys
from ctypes import wintypes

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
DWMWA_SYSTEMBACKDROP_TYPE = 38  # Windows 11 build 22621 and newer.
DWMSBT_NONE = 1
WCA_ACCENT_POLICY = 19
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
GLASS_TINT = 0x80101010  # ABGR: a dark translucent tint over the blur.
MIN_GLASS_BUILD = 22000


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


def windows_build():
    """The real Windows build number, or 0 when it cannot be read."""
    if sys.platform != "win32":
        return 0
    try:
        return sys.getwindowsversion().build
    except Exception:
        return 0


def apply_win11_glass(hwnd):
    """Apply the dark blur-behind glass to a native window handle.

    Returns True when the glass was applied. On Windows 10, other platforms,
    or any failure it returns False, and the caller keeps the solid colours
    from SOLID_COLORS.
    """
    if not hwnd or windows_build() < MIN_GLASS_BUILD:
        return False
    try:
        user32 = ctypes.WinDLL("user32")
        dwmapi = ctypes.WinDLL("dwmapi")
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

        def set_dwm(attribute, value):
            data = ctypes.c_int(value)
            return dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data)
            ) == 0

        # Dark window frame to suit the dark glass and white text.
        set_dwm(DWMWA_USE_IMMERSIVE_DARK_MODE, 1)
        if windows_build() >= 22621:
            # No system backdrop under the glass; the accent policy blurs instead.
            set_dwm(DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_NONE)

        accent = ACCENT_POLICY(ACCENT_ENABLE_ACRYLICBLURBEHIND, 2, GLASS_TINT, 0)
        data = WINDOWCOMPOSITIONATTRIBDATA(
            WCA_ACCENT_POLICY,
            ctypes.cast(ctypes.byref(accent), ctypes.c_void_p),
            ctypes.sizeof(accent),
        )
        return bool(user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data)))
    except Exception:
        return False


_C = GLASS_COLORS

APP_QSS = f"""
QWidget {{
    color: {_C['text']};
    font-family: 'Segoe UI';
    font-size: 10pt;
    background: transparent;
}}
QWidget#root {{ background-color: rgba(18, 18, 22, 1); }}
QFrame#card {{ background: {_C['panel']}; border-radius: 12px; }}
QWidget#titlebar {{ background-color: rgba(18, 18, 22, 0.01); }}
QLabel#title {{ font-family: 'Segoe UI Black'; font-size: 26pt; }}
QLabel#step {{ color: {_C['muted']}; font-size: 9pt; font-weight: bold; }}
QLabel#status {{ color: {_C['muted']}; }}
QLabel#footer {{ color: {_C['muted']}; font-size: 9pt; }}
QLabel#link {{ color: {_C['accent_hover']}; font-size: 9pt; }}
QLineEdit, QComboBox {{
    background: {_C['input']}; border: 1px solid {_C['border']};
    border-radius: 6px; padding: 7px 10px; selection-background-color: {_C['accent']};
}}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid {_C['focus']}; }}
QLineEdit:disabled, QComboBox:disabled {{
    background: {_C['input_disabled']}; color: {_C['text_disabled']};
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {_C['input']}; border: 1px solid {_C['border']};
    selection-background-color: {_C['accent']};
}}
QPushButton {{
    background: {_C['button']}; color: {_C['text']}; border: none;
    border-radius: 6px; padding: 8px 14px; font-weight: bold;
}}
QPushButton:hover {{ background: {_C['hover']}; }}
QPushButton:disabled {{ color: {_C['text_disabled']}; background: {_C['input_disabled']}; }}
QPushButton#primary {{ background: {_C['accent']}; }}
QPushButton#primary:hover {{ background: {_C['accent_hover']}; }}
QPushButton#caption {{ background: transparent; padding: 4px 10px; }}
QPushButton#caption:hover {{ background: {_C['caption_hover']}; }}
QPushButton#close {{ background: transparent; padding: 4px 12px; }}
QPushButton#close:hover {{ background: {_C['close_hover']}; }}
QProgressBar {{
    background: {_C['trough']}; border: none; border-radius: 4px; height: 8px;
    text-align: center; color: transparent;
}}
QProgressBar::chunk {{ background: {_C['accent']}; border-radius: 4px; }}
QFrame#playerCard {{ background: {_C['panel']}; border-radius: 12px; }}
QLabel#artwork {{
    background: #111111; color: {_C['muted']}; border: 1px solid {_C['border']};
    border-radius: 12px; font-size: 30pt;
}}
QLabel#track {{ font-family: 'Segoe UI Semibold'; font-size: 13pt; }}
"""
