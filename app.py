import queue
from controls import editable, load_items, save_items
from tkinterdnd2 import TkinterDnD
from streams import StreamPanel
import re
from math import exp, sin
from time import monotonic
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont, ImageTk, ImageFilter
import os
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import parse_qs, urlsplit

import imageio_ffmpeg
import yt_dlp
from yt_dlp.utils import DownloadError


X_PROFILE = "https://x.com/TI2y0"
ICON_ASSET = "image/pulse.ico"
UI_FONT = "Segoe UI"
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}


def resource_path(relative_path):
    bundle_dir = getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)
    return Path(bundle_dir) / relative_path


def pulse_mark(size):
    # Five rounded levels form an M in negative space.
    shape = Image.new("L", (256, 256))
    pen = ImageDraw.Draw(shape)
    pen.rounded_rectangle((4, 4, 251, 251), 61, fill=255)
    for i, top in enumerate((112, 54, 93, 54, 112)):
        x = 33 + 41*i
        pen.rounded_rectangle((x, top, x+25, 200-abs(i-2)*9), 12, fill=0)
    colors = Image.new("RGB", (3, 1))
    colors.putdata([(255, 100, 187), (198, 94, 255), (83, 166, 255)])
    mark = colors.resize(shape.size)
    mark.putalpha(shape)
    return mark.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=4)
def wordmark(height):
    face = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "seguibl.ttf"
    try:
        font = ImageFont.truetype(str(face), 180)
    except OSError:
        font = ImageFont.load_default(180)
    mask = Image.new("L", (1400, 260))
    ImageDraw.Draw(mask).text((60, 0), "MIXTAPE", font=font, fill=255)
    mask = mask.transform(mask.size, Image.Transform.AFFINE, (1, .21, -40, 0, 1, 0))
    mask = mask.crop(mask.getbbox())
    mask = mask.resize((round(height*6.5), height), Image.Resampling.LANCZOS)
    colors = Image.new("RGB", (5, 1))
    colors.putdata([(255,255,255), (249,240,255), (255,162,216), (193,143,255), (111,196,255)])
    letters = colors.resize(mask.size)
    letters.putalpha(mask)
    return letters


class PlaylistMp3App:
    def __init__(self, root):
        self.root = root
        self.root.title("Mixtape")
        self.root.geometry("1040x790")
        self.root.minsize(760, 650)
        self.root.configure(bg="#090e20")
        if resource_path(ICON_ASSET).is_file():
            self.root.iconbitmap(str(resource_path(ICON_ASSET)))

        self.colors = {
            "background": "#090e20", "panel": "#141833", "input": "#090d20",
            "text": "#f5f5ff", "muted": "#b5bdd8", "accent": "#ce368d",
            "accent_hover": "#ef50ac", "border": "#34395e", "blue": "#ff73c6",
        }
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
        self.format_var = tk.StringVar(value="MP3")
        self.quality_var = tk.StringVar(value="192 kbps")
        self.status_var = tk.StringVar(
            value="Paste a YouTube playlist link to get started."
        )

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(
            "MC3.Horizontal.TProgressbar",
            troughcolor="#333456",
            background="#ff63bc",
            bordercolor="#333456",
            lightcolor="#ff63bc",
            darkcolor="#ff63bc",
            thickness=8,
        )
        style.configure(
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
        style.map(
            "MC3.TCombobox",
            fieldbackground=[("readonly", self.colors["input"])],
            foreground=[("readonly", self.colors["text"])],
            selectbackground=[("readonly", self.colors["input"])],
            selectforeground=[("readonly", self.colors["text"])],
        )

        nav = tk.Frame(root, bg="#080c1c", height=46)
        nav.pack(fill="x")
        nav.pack_propagate(False)
        badge = Image.new("RGBA", (129, 28))
        badge.alpha_composite(pulse_mark(28))
        badge.alpha_composite(wordmark(14), (35, 7))
        self.badge = ImageTk.PhotoImage(badge)
        self.mono_badge = ImageTk.PhotoImage(badge.convert("LA").convert("RGBA"))
        self.nav_logo = tk.Label(nav, image=self.badge, bg=nav["bg"])
        self.nav_logo.pack(side="left", padx=24)
        self.motion_start = monotonic()
        self.tabs = {}
        for name in ("Converter", "Player"):
            tab = tk.Button(nav, text=name.upper(), font=(UI_FONT,-12,"bold"),
                            command=lambda n=name: self.select_tab(n), relief="flat",
                            bg=nav["bg"], fg="#c0c6df", activebackground="#342447",
                            activeforeground="white", cursor="hand2", padx=9, bd=0)
            tab.pack(side="left", fill="y")
            self.tabs[name] = tab
        self.tabs["Converter"].configure(bg="#302244", fg="#ff9fd7")
        self.nav_line = tk.Frame(nav, bg="#ff67bf", height=2)
        self.nav_line.place(x=0, rely=1, relwidth=1, anchor="sw")
        self.x_button = tk.Button(nav, text="𝕏    @TI2y0   ↗", command=self.open_x,
            bg="#272045", activebackground="#45336b", activeforeground="white",
            fg="#ffd5ed", font=(UI_FONT, -13, "bold"), cursor="hand2", relief="flat",
            borderwidth=0, padx=16, pady=5)
        self.x_button.pack(side="right", padx=24)
        self.streams = StreamPanel(root, resource_path("build/player/Player.exe"))
        root.bind("<Destroy>", lambda e: self.streams.close_helper()
                  if e.widget is root and self.streams.proc else None)
        self.converter = page = tk.Frame(root, bg=self.colors["background"])
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        self.hero_canvas = tk.Canvas(page, height=1, highlightthickness=0, bg='#090e20')
        self.hero_canvas.grid(row=0, column=0, sticky="nsew")
        self.hero_canvas.bind("<Configure>", self.draw_hero)

        card = tk.Frame(page, bg=self.colors["panel"], padx=24, pady=14, highlightthickness=1, highlightbackground="#393763")
        card.grid(row=2, column=0, sticky="ew", padx=42, pady=(10, 8))
        card.columnconfigure(0, weight=1)
        self.make_label(card, "SOURCE").grid(row=0, column=0, sticky="w")
        self.make_label(card, "QUALITY").grid(row=0, column=1, sticky="w")
        self.make_label(card, "FORMAT").grid(row=0,column=0,sticky="e",padx=(0,55))
        self.format_box=ttk.Combobox(card,textvariable=self.format_var,state="readonly",
            width=8,values=("MP3","M4A","WAV"),style="MC3.TCombobox",font=(UI_FONT,10))
        self.format_box.grid(row=1,column=0,sticky="e",padx=(0,10),pady=(5,12))
        self.format_box.bind("<<ComboboxSelected>>",lambda e:self.format_changed())
        modes = tk.Frame(card, bg=self.colors["panel"])
        modes.grid(row=1, column=0, sticky="w", pady=(5, 12))
        self.mode_buttons = (
            self.make_mode_button(modes, "Playlist", "playlist"),
            self.make_mode_button(modes, "Single video", "video"),
        )
        for button in self.mode_buttons:
            button.pack(side="left", padx=(0, 6))
        self.quality_box = ttk.Combobox(
            card, textvariable=self.quality_var, state="readonly", width=13,
            values=("128 kbps", "192 kbps", "256 kbps", "320 kbps"),
            style="MC3.TCombobox", font=(UI_FONT, 10),
        )
        self.quality_box.grid(row=1, column=1, sticky="ew", pady=(5, 12))
        self.make_label(card, "YOUTUBE LINK").grid(row=2, column=0, sticky="w")
        self.url_entry = self.make_entry(card, self.url_var)
        self.url_entry.grid(row=3, column=0, sticky="nsew", pady=5, padx=(0, 10))
        self.paste_button = self.make_button(card, "Paste link", self.paste_link, True)
        self.paste_button.grid(row=3, column=1, sticky="ew", pady=5)
        self.mode_hint = tk.Label(card, bg=self.colors["panel"], fg=self.colors["muted"], font=(UI_FONT, 9))
        self.mode_hint.grid(row=4, column=0, columnspan=2, sticky="w", pady=(0, 10))
        self.make_label(card, "SAVE TO").grid(row=5, column=0, sticky="w")
        self.folder_entry = self.make_entry(card, self.folder_var)
        self.folder_entry.grid(row=6, column=0, sticky="nsew", pady=5, padx=(0, 10))
        self.browse_button = self.make_button(card, "Browse…", self.choose_folder, True)
        self.browse_button.grid(row=6, column=1, sticky="ew", pady=5)
        actions = tk.Frame(self.hero_canvas, bg="#090e20")
        actions.place(x=42, rely=1, y=-22, anchor="sw")
        self.open_folder_button = self.make_button(actions, "▣   OPEN FOLDER", self.open_folder, True)
        self.open_folder_button.pack(side="right", padx=(10, 0))
        self.start_button = self.make_button(actions, "", self.start_download)
        self.pause_button = self.make_button(actions, "Pause", self.pause_download, True)
        self.continue_button = self.make_button(actions, "Resume", self.continue_download, True)
        self.cancel_button = self.make_button(actions, "Cancel", self.cancel_download, True)
        self.start_button.pack(fill="x")
        for sequence in ("<Enter>", "<Leave>"):
            self.start_button.unbind(sequence)
        self.start_button.configure(bg="#090e20", activebackground="#090e20")
        self.start_button.bind("<Configure>", self.paint_action)
        self.update_mode_labels()
        self.url_entry.focus_set()
        self.url_entry.bind("<Return>", lambda e: self.start_download())

        status = tk.Frame(page, bg="#292345", padx=16, pady=9)
        status.grid(row=1, column=0, sticky="ew", padx=42)
        status.columnconfigure(0, weight=1)
        self.status_label = tk.Label(status, textvariable=self.status_var, anchor="w",
            width=1, bg=status["bg"], fg=self.colors["text"], font=(UI_FONT, 10, "bold"))
        self.status_label.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.progress = ttk.Progressbar(status, maximum=100, style="MC3.Horizontal.TProgressbar")
        self.progress.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(7, 0))
        tk.Frame(status, bg="#ff6bc0").place(x=-16, y=-9, width=3, relheight=1, height=18)
        self.percent=tk.Label(status,bg=status["bg"],fg="white",font=(UI_FONT,10,"bold"))
        self.status_label.grid_configure(columnspan=1)
        self.percent.grid(row=0,column=1)
        self.recent_frame=tk.Frame(page,bg=self.colors["panel"])
        self.recent_frame.grid(row=3,column=0,sticky="ew",padx=42,pady=(0,10))
        self.recent=[p for p in load_items("recent") if Path(p).suffix.lower() in {".mp3",".m4a",".wav"}][:20]
        self.show_recent()
        self.root.protocol("WM_DELETE_WINDOW", self.close_window)
        self.root.after(100, self.process_events)
        self.animate_brand()

    def format_changed(self):
        wav=self.format_var.get()=="WAV"
        if wav:
            self.last_quality=self.quality_var.get() if self.quality_var.get()!="PCM" else getattr(self,"last_quality","192 kbps")
            self.quality_var.set("PCM")
        elif self.quality_var.get()=="PCM":
            self.quality_var.set(self.last_quality)
        self.quality_box.configure(state="disabled" if wav else "readonly")
        self.draw_hero()

    def show_recent(self,offset=0):
        box=self.recent_frame
        for child in box.winfo_children():
            child.destroy()
        box.columnconfigure(0,weight=1)
        self.make_label(box,"RECENT DOWNLOADS").grid(row=0,column=0,sticky="w",padx=12)
        if not self.recent:
            tk.Label(box,text="Completed files appear here.",bg=box["bg"],fg="#babed4").grid(row=0,column=1,padx=12)
            return
        def small(parent,text,command):
            return tk.Button(parent,text=text,command=command,bg="#22294c",fg="white",bd=0,
                activebackground="#463661",activeforeground="white",cursor="hand2",padx=10,pady=3)
        nav=tk.Frame(box,bg=box["bg"])
        nav.grid(row=0,column=1,sticky="e",padx=10)
        if offset:
            small(nav,"‹",lambda:self.show_recent(offset-2)).pack(side="left")
        if offset+2<len(self.recent):
            small(nav,"›",lambda:self.show_recent(offset+2)).pack(side="left")
        for i,path in enumerate(self.recent[offset:offset+2],1):
            tk.Label(box,text=Path(path).name,bg=box["bg"],fg="#cdd2ef",width=1,anchor="w").grid(
                row=i,column=0,sticky="ew",padx=12)
            small(box,"▶  Play in Mixtape",lambda p=path:self.play_recent(p)).grid(row=i,column=1,padx=10,pady=2)

    def play_recent(self,path):
        if not Path(path).is_file():
            self.status_var.set("That file was moved or deleted.")
            return
        self.select_tab("Player")
        self.streams.open_local(path)

    def select_tab(self, name):
        mono = name == "Player"
        background = "#101010" if mono else "#080c1c"
        self.nav_logo.master.configure(bg=background)
        self.nav_logo.configure(bg=background, image=self.mono_badge if mono else self.badge)
        self.nav_line.configure(bg="#aaaaaa" if mono else "#ff67bf")
        self.x_button.configure(bg="#282828" if mono else "#272045",
                                fg="white" if mono else "#ffd5ed",
                                activebackground="#404040" if mono else "#45336b")
        for key, button in self.tabs.items():
            button.configure(bg=("#333333" if mono else "#302244") if name == key else background,
                             fg=("white" if mono else "#ff9fd7") if name == key else
                                ("#cccccc" if mono else "#c0c6df"),
                             activebackground="#444444" if mono else "#342447")
        if name == "Converter":
            self.streams.stop()
            self.streams.pack_forget()
            self.converter.pack(fill="both", expand=True)
        else:
            self.converter.pack_forget()
            self.streams.pack(fill="both", expand=True)
            self.streams.entry.focus_set()

    def paste_link(self):
        try:
            self.url_var.set(self.root.clipboard_get().strip())
        except tk.TclError:
            self.status_var.set("Copy a YouTube link first.")
        self.url_entry.focus_set()

    @staticmethod
    @lru_cache(maxsize=1)
    def backdrop():
        # Layer curved specular highlights over a low-resolution color field.
        image = Image.new("RGB", (640, 200))
        pixels = []
        for j in range(200):
            y = j / 200
            for i in range(640):
                x = i / 640
                d = x - .46 - .12*y - .19*y*y
                pink = exp(-((x-.72)/.22)**2 - ((y+.05)/.8)**2)
                blue = exp(-((x-1)/.23)**2 - ((y-.38)/.62)**2)
                rim = sum(power*exp(-((d-offset)/width)**2) for offset, width, power in
                          ((0,.005,.7),(.028,.019,.5),(-.038,.003,.33),(.105,.003,.25)))
                light = rim * (.32 + exp(-((y-.53)/.16)**2))
                fade = min(1, (1-y)*3)
                pixels.append(tuple(min(255, int(base+fade*v)) for base,v in zip(
                    (9,14,32), (238*pink+175*light, 54*pink+66*blue+140*light,
                                82*pink+135*blue+210*light))))
        image.putdata(pixels)
        return image

    def draw_hero(self, event=None):
        w, h = self.hero_canvas.winfo_width(), self.hero_canvas.winfo_height()
        image = self.backdrop().resize((w,h), Image.Resampling.BICUBIC)
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        def font(name, size):
            try:
                return ImageFont.truetype(str(fonts / name), size)
            except OSError:
                return ImageFont.load_default(size)
        size = max(22, min(78, (h-148)*2//3, w//13))
        self.letters = wordmark(round(size*.61))
        y = max(4, (h-140-size)//2)
        mark = pulse_mark(size)
        glow = mark.getchannel("A").filter(ImageFilter.GaussianBlur(10))
        if h>=175:
            image.paste("#17142f", (42,y,42+size,y+size), glow)
            image.paste(mark, (42,y), mark)
        self.logo_position = (56+size, y+(size-self.letters.height)//2)
        draw = ImageDraw.Draw(image)
        title = "CONVERTING" if self.is_running else "READY TO CONVERT"
        draw.text((42,h-140), title, font=font("seguibl.ttf", 29), fill="#faf6ff")
        if not self.is_running:
            face = font("seguibl.ttf", 29)
            draw.text((42+draw.textlength("READY TO ", font=face), h-140),
                      "CONVERT", font=face, fill="#ffbce0")
        draw.text((43,h-102), f"YouTube to {self.format_var.get()}   /   Playlists and single videos",
                  font=font("segoeui.ttf", 15), fill="#c8cce1")
        self.hero_photo = ImageTk.PhotoImage(image)
        self.hero_canvas.delete("all")
        self.hero_canvas.create_image(0,0,image=self.hero_photo,anchor="nw")

        self.logo_photo = ImageTk.PhotoImage(self.letters)
        if h>=175:
            self.hero_canvas.create_image(*self.logo_position, image=self.logo_photo, anchor="nw")
        self.bars = []
        for i in range(43):
            color = f"#{255-i*2:02x}{175+i:02x}ff"
            self.bars.append(self.hero_canvas.create_line(0,0,0,0,fill=color,
                width=max(3,min(6,w//220)), capstyle="round"))
        self.wave_center = (w*.76, h*.48, min(w*.008, 11), min(h*.18, 70))
        self.shining = False
        self.render_motion(monotonic()-self.motion_start)

    def render_motion(self, elapsed):
        cx, cy, spacing, amplitude = self.wave_center
        phase = elapsed * (5 if self.is_running else 2)
        for i, bar in enumerate(self.bars):
            dx = i-21
            wave = .55 + .25*sin(phase+i*.56) + .2*sin(phase*1.4-i*.91)
            level = 2 + amplitude*exp(-(dx/14)**2)*wave
            x = cx+dx*spacing
            self.hero_canvas.coords(bar, x, cy-level, x, cy+level)
        # Only repaint the small text layer while the highlight crosses it.
        t = elapsed % 5
        if t < 1.45:
            frame = self.letters.copy()
            x = int((frame.width+110)*t/1.45)-55
            stripe = Image.new("L", frame.size)
            pen = ImageDraw.Draw(stripe)
            pen.polygon([(x,0),(x+24,0),(x+4,frame.height),(x-20,frame.height)], fill=220)
            frame.paste("white", (0,0,*frame.size), stripe.filter(ImageFilter.GaussianBlur(9)))
            frame.putalpha(self.letters.getchannel("A"))
            self.logo_photo.paste(frame)
            self.shining = True
        elif self.shining:
            self.logo_photo.paste(self.letters)
            self.shining = False

    def animate_brand(self):
        visible = self.hero_canvas.winfo_viewable() and not self.is_paused
        if visible and hasattr(self, "bars"):
            self.render_motion(monotonic()-self.motion_start)
        self.root.after(33 if visible else 250, self.animate_brand)

    def paint_action(self, event):
        if event.width < 2:
            return
        strip = Image.new("RGB", (3,1))
        strip.putdata([(243,83,169),(187,54,163),(58,90,228)])
        gradient = strip.resize((event.width,event.height)).convert("RGBA")
        mask = Image.new("L", gradient.size)
        ImageDraw.Draw(mask).rounded_rectangle((0,0,event.width-1,event.height-1), radius=10, fill=255)
        gradient.putalpha(mask)
        self.action_photo = ImageTk.PhotoImage(gradient)
        self.start_button.configure(image=self.action_photo, compound="center",
                                    width=222, height=42, padx=0, pady=0)

    def make_label(self, parent, text):
        return tk.Label(
            parent,
            text=text,
            bg=self.colors["panel"],
            fg=self.colors["text"],
            font=(UI_FONT, 10, "bold"),
        )

    def make_entry(self, parent, variable):
        return editable(tk.Entry(
            parent,
            textvariable=variable,
            bg=self.colors["input"],
            fg=self.colors["text"],
            disabledbackground="#161933", disabledforeground="#b5bdd8",
            insertbackground=self.colors["text"],
            selectbackground="#2f4960",
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.colors["border"],
            highlightcolor=self.colors["blue"],
            font=(UI_FONT, 10),
        ))

    def make_button(
        self, parent, text, command, secondary=False, state="normal"
    ):
        background = "#22294c" if secondary else self.colors["accent"]
        foreground = self.colors["text"] if secondary else "white"
        hover = self.colors["border"] if secondary else self.colors["accent_hover"]
        button = tk.Button(
            parent,
            text=text,
            command=command,
            state=state,
            bg=background,
            fg=foreground,
            activebackground=hover,
            activeforeground=foreground,
            disabledforeground=self.colors["muted"],
            relief="flat",
            borderwidth=0,
            padx=16,
            pady=9,
            cursor="hand2",
            font=(UI_FONT, 10, "bold"),
        )
        button.bind("<Enter>", lambda _event: button.configure(bg=hover))
        button.bind(
            "<Leave>",
            lambda _event: button.configure(
                bg=background if button["state"] == "normal" else self.colors["input"]
            ),
        )
        return button

    def choose_folder(self):
        folder = filedialog.askdirectory(
            title="Choose where to save audio files",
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

    def open_x(self):
        try:
            if not webbrowser.open_new_tab(X_PROFILE):
                raise OSError("No default browser.")
        except (OSError, webbrowser.Error):
            messagebox.showerror("Could not open X", X_PROFILE, parent=self.root)

    def make_mode_button(self, parent, text, mode):
        return tk.Radiobutton(
            parent,
            text=text,
            variable=self.mode_var,
            value=mode,
            command=self.update_mode_labels,
            indicatoron=False,
            bg=self.colors["input"],
            fg=self.colors["text"],
            selectcolor="#543878",
            activebackground=self.colors["border"],
            activeforeground=self.colors["text"],
            relief="flat",
            borderwidth=0,
            padx=14,
            pady=9,
            cursor="hand2",
            font=(UI_FONT, 9, "bold"),
        )

    def update_mode_labels(self):
        video = self.mode_var.get() == "video"
        self.start_button.configure(text="▶   CONVERT VIDEO" if video else "▶   CONVERT PLAYLIST")
        self.mode_hint.configure(text="Only the linked video will be converted." if video
                                 else "Unavailable tracks are skipped automatically.")
        self.status_var.set("Paste a YouTube video link." if video else "Paste a YouTube playlist link.")

    def start_download(self):
        if self.is_running:
            return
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
                "Choose an absolute folder path for the audio files.",
                parent=self.root,
            )
            return

        self.cancel_requested.clear()
        self.pause_requested.clear()
        self.is_paused = False
        self.current_download_mode = mode
        self.percent.configure(text="0%")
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
                mode, self.format_var.get().lower(),
            ),
            daemon=True,
        ).start()

    @staticmethod
    def validate_youtube_url(url, mode="playlist"):
        try:
            parsed = urlsplit(url)
            host = (parsed.hostname or "").lower()
            if parsed.username is not None or parsed.port == 0 or any(c.isspace() or c == "\\" for c in url):
                raise ValueError()
        except ValueError as error:
            raise ValueError("Enter a valid YouTube URL.") from error

        if parsed.scheme not in {"http", "https"} or host not in YOUTUBE_HOSTS:
            raise ValueError("Enter a link from youtube.com.")

        query = parse_qs(parsed.query)
        path_parts = [part for part in parsed.path.split("/") if part]
        if mode == "playlist":
            if not re.fullmatch(r"[\w-]+", query.get("list", [""])[0], re.ASCII):
                raise ValueError("The link must include a playlist ID (list=...).")
        elif mode == "video":
            video_id = ""
            if host == "youtu.be" and len(path_parts) == 1:
                video_id = path_parts[0]
            elif path_parts == ["watch"]:
                video_id = query.get("v", [""])[0]
            elif len(path_parts) == 2 and path_parts[0] in {"shorts", "embed", "live", "v"}:
                video_id = path_parts[1]
            if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                raise ValueError("Enter a YouTube video link with a valid 11-character ID.")
        else:
            raise ValueError("Choose playlist or single video mode.")

    def download_media(self, url, destination, quality="192", mode="playlist", codec="mp3"):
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
                if data.get("postprocessor") not in {"ExtractAudio", "FFmpegExtractAudio"}:
                    return
                if data.get("status") == "started":
                    self.events.put(
                        ("progress", (f"Converting {track} to {codec.upper()} (90%)", 90))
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
                "download_archive": str(destination / (".yt-dlp-download-archive.txt" if codec=="mp3" else f".yt-dlp-{codec}-archive.txt")),
                "post_hooks": [lambda path:self.events.put(("saved",str(path)))],
                "socket_timeout": 5,
                "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
                "postprocessors": [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": codec,
                        **({"preferredquality": quality} if codec!="wav" else {}),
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
                    "The video was saved as audio, but yt-dlp reported a warning."
                    if single_video
                    else "Some tracks could not be downloaded and were skipped. "
                    "The other audio files were saved."
                )
                self.events.put(
                    ("partial", partial_message)
                )
            elif result or errors:
                detail = "\n".join(errors) or f"yt-dlp exited with status {result}."
                self.events.put(("error", detail))
            else:
                self.events.put(("complete" if completed_tracks[0] else "skipped", None))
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
            self.pause_button.pack_forget()
            self.continue_button.pack(side="left", fill="x", expand=True)
            self.set_button_state(self.pause_button, "disabled")
            self.set_button_state(self.continue_button, "normal")
            self.status_var.set("Download paused. Select Resume to resume.")

    def continue_download(self):
        if self.is_running and self.is_paused and not self.cancel_requested.is_set():
            self.is_paused = False
            self.pause_requested.clear()
            self.continue_button.pack_forget()
            self.pause_button.pack(side="left", fill="x", expand=True)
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
                if event == "saved":
                    if Path(detail).is_file() and Path(detail).suffix.lower() in {".mp3",".m4a",".wav"}:
                        self.recent=([detail]+[p for p in self.recent if p!=detail])[:20]
                        try:
                            save_items("recent",self.recent)
                        except OSError:
                            pass
                        self.show_recent()
                elif event == "status":
                    if not self.is_paused and not self.cancel_requested.is_set():
                        self.status_var.set(detail)
                elif event == "progress":
                    if not self.is_paused and not self.cancel_requested.is_set():
                        status, value = detail
                        self.status_var.set(status)
                        self.progress.configure(value=value)
                        count=re.search(r"Track (\d+/\d+)",status)
                        self.percent.configure(text=(count[1]+"   " if count else "")+f"{value}%")
                else:
                    self.is_running = False
                    self.set_controls_running(False)
                    if event == "complete":
                        self.progress.configure(value=100)
                        self.percent.configure(text="100%")
                        self.status_var.set(
                            f"Video saved as {self.format_var.get()}."
                            if self.current_download_mode == "video"
                            else f"Playlist saved as {self.format_var.get()}."
                        )
                        messagebox.showinfo(
                            "Download complete",
                            self.status_var.get(),
                            parent=self.root,
                        )
                    elif event == "skipped":
                        self.progress.configure(value=0)
                        self.status_var.set("No new tracks converted. Check the folder for previous downloads.")
                    elif event == "partial":
                        self.status_var.set(
                            f"Video saved as {self.format_var.get()} with a warning."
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
        self.draw_hero()
        state = "disabled" if running else "normal"
        self.paste_button.configure(state=state)
        if running:
            self.start_button.pack_forget()
            self.pause_button.pack(side="left", fill="x", expand=True)
            self.cancel_button.pack(side="right", padx=(8, 0))
        else:
            self.pause_button.pack_forget()
            self.continue_button.pack_forget()
            self.cancel_button.pack_forget()
            self.start_button.pack(fill="x")
        self.url_entry.configure(state=state)
        self.folder_entry.configure(state=state)
        self.format_box.configure(state="disabled" if running else "readonly")
        self.quality_box.configure(state="disabled" if running or self.format_var.get()=="WAV" else "readonly")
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
            button.configure(bg=self.colors["input"])
        elif button is self.start_button:
            button.configure(bg="#090e20")
        else:
            button.configure(bg="#22294c")

    def close_window(self):
        self.streams.stop()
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
    window = TkinterDnD.Tk()
    PlaylistMp3App(window)
    window.mainloop()
