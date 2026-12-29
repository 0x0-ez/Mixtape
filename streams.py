import html
from concurrent.futures import Future
import yt_dlp
from math import isfinite
from tkinter import filedialog
from PIL import Image, ImageTk, ImageOps
from controls import PlayerControls, editable, rounded
from orbit import Orbit
from collections import deque
import re
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit


def youtube_list(link):
    url = urlsplit(link)
    if url.hostname not in {"youtube.com","www.youtube.com","m.youtube.com","music.youtube.com","youtu.be"}:
        return None
    key = parse_qs(url.query).get("list", [""])[0]
    if re.fullmatch(r"[A-Za-z0-9_-]+", key):
        return "https://www.youtube.com/playlist?list=" + key


def read_queue(url, token, result):
    try:
        options = {"extract_flat": "in_playlist", "lazy_playlist": True,
                   "quiet": True, "no_warnings": True, "socket_timeout": 8,
                   "extractor_retries": 1, "skip_download": True}
        tracks = []
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=False)
            for item in info.get("entries") or ():
                if token.is_set():
                    return
                if not item or item.get("title") in ("[Deleted video]", "[Private video]") or item.get("availability") in ("private", "premium_only", "subscriber_only"):
                    continue
                key = item.get("id") or ""
                if re.fullmatch(r"[A-Za-z0-9_-]{11}", key):
                    tracks.append(("https://www.youtube.com/watch?v="+key, item.get("title") or key))
        if not tracks:
            raise ValueError("No accessible tracks in this playlist.")
        result.set_result(tracks)
    except Exception as error:
        result.set_exception(error)


def prepare_youtube(url, cancelled, progress, result):
    """Prepare one audio-only stream in a private, disposable directory."""
    def hook(data):
        if cancelled.is_set():
            raise yt_dlp.utils.DownloadCancelled()
        total = data.get("total_bytes") or data.get("total_bytes_estimate")
        if total:
            progress.append(min(100, int(100 * data.get("downloaded_bytes", 0) / total)))

    def check(info, *, incomplete=False):
        if cancelled.is_set():
            raise yt_dlp.utils.DownloadCancelled()
        if info.get("is_live") or info.get("is_upcoming"):
            raise ValueError("Choose a recorded track, not a live stream.")

    folder = None
    try:
        folder = tempfile.TemporaryDirectory(prefix="MixtapeAudio-", ignore_cleanup_errors=True)
        options = {
            "format": "bestaudio[ext=m4a][vcodec=none]/bestaudio[ext=webm][vcodec=none]",
            "outtmpl": str(Path(folder.name) / "track.%(ext)s"),
            "noplaylist": True, "quiet": True, "no_warnings": True,
            "socket_timeout": 8, "retries": 1, "extractor_retries": 1,
            "progress_hooks": [hook], "match_filter": check,
        }
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=True)
        path = next((Path(folder.name) / name for name in ("track.m4a", "track.webm")
                     if (Path(folder.name) / name).is_file()), None)
        if not info or path is None or not path.stat().st_size:
            raise ValueError("No playable audio-only stream was available.")
        if not cancelled.is_set():
            result.set_result((folder, path, info.get("title") or "YouTube audio"))
            folder = None  # Playback now owns cleanup.
    except Exception as error:
        if not cancelled.is_set():
            result.set_exception(error)
    finally:
        if folder:
            folder.cleanup()


def cleanup_after_exit(proc, profile, audio=None):
    proc.wait()
    # WebView2 releases its cache after the controller exits.
    for delay in (2.5, 1, 2, 4):
        time.sleep(delay)
        if audio:
            audio.cleanup()
        profile.cleanup()
        if not Path(profile.name).exists() and (not audio or not Path(audio.name).exists()):
            break


def player_source(link, tab):
    url = urlsplit(link)
    host = url.hostname
    if (url.scheme not in ("http", "https") or not host or url.username is not None
            or any(c.isspace() or c == "\\" for c in link) or url.port == 0):
        raise ValueError("Paste a valid web link.")
    if host == "open.spotify.com" and tab != "SoundCloud":
        match = re.fullmatch(r"/(?:intl-[a-z]+/)?(?:embed/)?(track|album|playlist|episode|show)/([a-zA-Z0-9]{22})/?", url.path)
        if match:
            return "https://open.spotify.com/embed/%s/%s" % match.groups(), "Spotify"
    elif host in {"soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"} and tab != "Spotify":
        if len(url.path.strip("/").split("/")) >= 2:
            return "https://w.soundcloud.com/player/?color=%23ffffff&show_playcount=false&url=" + quote(link, safe=""), "SoundCloud"
    elif tab == "Player":
        if host in {"youtube.com", "music.youtube.com", "m.youtube.com", "www.youtube.com", "youtu.be"}:
            path = url.path.strip("/")
            if host == "youtu.be":
                key = path
            elif path == "watch":
                key = parse_qs(url.query).get("v", [""])[0]
            elif path.partition("/")[0] in {"shorts", "embed", "live", "v"}:
                key = path.partition("/")[2]
            else:
                key = ""
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", key):
                return "https://www.youtube.com/watch?v=" + key, "YouTube"
            playlist = youtube_list(link)
            if playlist:
                return playlist, "YouTube playlist"
            raise ValueError("Paste a YouTube video or playlist link.")
        elif url.scheme == "https" and url.path.lower().endswith((".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac")):
            return link, "Audio"
    raise ValueError("Use a full track or playlist URL, not a shortened share link.")


def document(source, kind, volume=80):
    src = html.escape(source, quote=True)
    script = """<script>
    const report = state => chrome.webview.postMessage(state);
    let player, wanted = 'play', seek = () => {}, changeVolume = () => {};
    const clock = (s,d) => report('time:'+s+','+d);
    function apply() { if(player) Promise.resolve(player[wanted]()).catch(()=>report('error')); }
    chrome.webview.addEventListener('message', ({data})=>{
        if(data.startsWith('seek:')) seek(Number(data.slice(5)));
        else if(data==='play'||data==='pause'){wanted=data;apply()}
        else if(data.startsWith('rate:')) {if(player instanceof HTMLMediaElement)player.playbackRate=Number(data.slice(5))}
        else changeVolume(Number(data)/100);
    });
    function ready(p){player=p; apply()}
    </script>"""
    if kind == "Audio":
        body = f'<audio data-src="{src}"></audio>' + """<script>
        let audio=document.querySelector('audio'), ctx, analyser, bins, bands;
        let slider=INITIAL_VOLUME;
        changeVolume = v => { slider=v; audio.volume=v*v; };
        seek = s => {
            if(Number.isFinite(audio.duration)) audio.currentTime=Math.max(0,Math.min(s,audio.duration));
        };
        function load(useFFT) {
            const url=audio.dataset.src;
            if(useFFT) audio.crossOrigin='anonymous';
            changeVolume(slider);
            audio.onplaying=()=>report('playing');
            audio.onpause=()=>report('paused');
            audio.onended=()=>report('ended');
            audio.onerror=()=>{
                if(!useFFT) return report('error');
                const old=audio;
                audio=old.cloneNode(false);
                audio.removeAttribute('crossorigin');
                old.replaceWith(audio);
                load(false);
            };
            audio.onloadedmetadata=()=>{
                clock(audio.currentTime,audio.duration);
                if(!useFFT) return;
                ctx=new AudioContext();
                analyser=ctx.createAnalyser();
                analyser.fftSize=2048;
                analyser.smoothingTimeConstant=0.75;
                ctx.createMediaElementSource(audio).connect(analyser).connect(ctx.destination);
                ctx.resume();
                bins=new Uint8Array(analyser.frequencyBinCount);
                const hz=ctx.sampleRate/analyser.fftSize;
                const low=Math.ceil(20/hz), high=Math.floor(150/hz)+1;
                const end=Math.min(bins.length,Math.ceil(18000/hz));
                const edge=i=>Math.floor(high*Math.pow(end/high,i/91));
                bands=Array.from({length:91},(_,i)=>[edge(i),Math.max(edge(i)+1,edge(i+1))]);
                const mean=(l,h)=>{
                    let sum=0;
                    for(let i=l;i<h;i++) sum+=bins[i];
                    return sum/(h-l);
                };
                setInterval(()=>{
                    if(audio.paused) return;
                    analyser.getByteFrequencyData(bins);
                    const bass=mean(low,high)/255;
                    const kick=bass<.16 ? 0 : Math.pow(bass,2.5);
                    report('fft:'+Math.round(kick*10000)+','+bands.map(([l,h])=>Math.round(mean(l,h))).join(','));
                },30);
            };
            audio.src=url;
            player=audio;
            if(wanted==='play') audio.play().catch(()=>{if(!useFFT)report('error')});
        }
        load(true);
        setInterval(()=>clock(audio.currentTime,audio.duration),100);
        </script>""".replace("INITIAL_VOLUME",str(volume/100))
    elif kind == "SoundCloud":
        body = f"""<iframe id="sound" src="{src}" allow="autoplay"></iframe>
            <script src="https://w.soundcloud.com/player/api.js"></script><script>
            const sc=SC.Widget('sound'), events=SC.Widget.Events;
            let duration=0;
            seek=s=>sc.seekTo(s*1000);
            sc.bind(events.READY,()=>{{sc.getDuration(d=>{{duration=d;clock(0,d/1000)}});ready(sc)}});
            sc.bind(events.PLAY_PROGRESS,e=>clock(e.currentPosition/1000,duration/1000));
            sc.bind(events.PLAY,()=>{{sc.getDuration(d=>{{duration=d}});report('playing')}});
            sc.bind(events.PAUSE,()=>report('paused'));
            sc.bind(events.ERROR,()=>report('error'));</script>"""
    elif kind == "Spotify":
        uri = "spotify:" + ":".join(source.split("/")[-2:])
        body = """<div id="spotify"></div><script>
            window.onSpotifyIframeApiReady=api=>api.createController(
              document.getElementById('spotify'),{uri:'URI',width:'100%',height:HEIGHT},p=>{
              seek=s=>p.seek(s);
              p.addListener('playback_update', ({data})=>{
                clock(data.position/1000,data.duration/1000);
                report(data.isPaused?'paused':'playing');
              });
              p.addListener('ready',()=>ready(p))});
            </script><script src="https://open.spotify.com/embed/iframe-api/v1" async></script>""".replace("URI",uri).replace("HEIGHT", "352" if "/playlist/" in source or "/album/" in source else "80")
    else:
        raise ValueError("Video links require a visible video player. Choose an audio file or stream.")
    return ('<!doctype html><style>body{margin:0;background:#000000}iframe{display:block;border:0;width:100%;height:100vh!important}</style>'
            +script+body).replace("\n"," ")


class StreamPanel(PlayerControls, tk.Frame):
    def __init__(self, root, exe):
        super().__init__(root, bg="#000000", padx=34, pady=14)
        self.exe = exe
        self.proc = None
        self.pending = None
        self.tracks = []
        self.index = 0
        self.levels = deque(maxlen=32)
        self.history = deque([0.0]*32, maxlen=32)
        self.impulse = self.punch = self.bass_floor = 0
        self.spectrum = None
        self.position = self.duration = self.await_seek = 0
        self.dragging = False
        self.tab = "Player"
        self.events = deque(maxlen=12)
        self.playing = False
        self.local = None
        self.active = None
        self.volume = tk.IntVar(value=80)
        header=tk.Frame(self,bg="black")
        header.pack(fill="x")
        self.title = tk.Label(header, bg=self["bg"], fg="#ffffff", font=("Segoe UI Black", 23))
        self.title.pack(side="left")
        self.note = tk.Label(self, bg=self["bg"], fg="#c6c6c6", justify="left", wraplength=655)
        self.note.pack(anchor="w", pady=(4,16))
        row = tk.Frame(self, bg="#171717")
        row.pack(fill="x")
        self.entry = tk.Entry(row, width=1, bg="#171717", fg="white", insertbackground="white",
                              relief="flat", font=("Segoe UI", 11))
        editable(self.entry)
        self.entry.pack(side="left", fill="x", expand=True, padx=12)
        self.entry.bind("<Return>", lambda e: self.play())
        def button(parent, label, callback, color="#303030"):
            return tk.Button(parent, text=label, command=callback, bg=color, fg="white",
                             activebackground="#474747", activeforeground="white", relief="flat",
                             cursor="hand2", font=("Segoe UI", 10, "bold"), padx=9, pady=8)
        button(row, "Paste", self.paste).pack(side="left")
        button(row, "Open audio…", self.choose_audio, "#333333").pack(side="left")
        controls = tk.Frame(self, bg=self["bg"])
        controls.pack(fill="x", side="bottom", pady=8)
        button(controls,"−10s",lambda:self.skip(-10)).pack(side="left",padx=(0,5))
        self.toggle = button(controls, "▶   Play", self.play, "#505050")
        self.toggle.configure(width=8)
        self.toggle.pack(side="left", padx=(0,8))
        button(controls, "■   Stop", self.stop).pack(side="left")
        button(controls,"+10s",lambda:self.skip(10)).pack(side="left",padx=5)
        tk.Label(controls,text="VOL",bg=self["bg"],fg="#cccccc",
                 font=("Segoe UI",9,"bold")).pack(side="left",padx=(18,6))
        self.slider = tk.Canvas(controls, width=155, height=26, bg=self["bg"],
                                highlightthickness=0, cursor="hand2", takefocus=True)
        self.slider.bind("<Configure>", lambda e: self.paint_volume())
        for event in ("<Button-1>", "<B1-Motion>"):
            self.slider.bind(event, self.volume_input)
        self.slider.pack(side="left")
        tk.Label(controls,textvariable=self.volume,bg=self["bg"],fg="white",width=4).pack(side="left")
        self.rate=button(controls,"1x ▾",self.show_speed)
        self.rate.pack(side="left",padx=4)
        track=tk.Frame(self,bg="black")
        track.pack(fill="x",side="bottom",pady=4)
        self.external = button(track, "", self.open_service)
        icon=Path(__file__).parent/"image"/"pulse.ico"
        try:
            with Image.open(icon) as artwork:
                self.fallback=ImageTk.PhotoImage(rounded(artwork),master=self)
        except (OSError,ValueError):
            self.fallback=ImageTk.PhotoImage(rounded(Image.new("RGB",(36,36),"#444444")),master=self)
        self.art=tk.Label(track,image=self.fallback,bg="black")
        self.art.pack(side="left",padx=(0,10))
        self.status = tk.Label(track,width=1, bg=self["bg"], fg="#eeeeee", anchor="w", wraplength=650)
        self.status.pack(fill="x",expand=True,side="left")
        self.seek = tk.Canvas(self, height=26, highlightthickness=0, bg=self["bg"])
        self.seek.pack(fill="x", side="bottom")
        self.seek.bind("<Configure>", lambda e: self.paint_seek())
        self.seek.bind("<Button-1>", self.scrub)
        self.seek.bind("<B1-Motion>", self.scrub)
        self.seek.bind("<ButtonRelease-1>", self.commit_seek)
        self.stage = tk.Frame(self, bg="black")
        self.stage.pack(fill="both", expand=True, pady=8)
        self.host = tk.Frame(self.stage, bg="#000000", height=1)
        self.host.pack(fill="x", side="bottom")
        self.queue_panel = tk.Frame(self.stage, bg="#141414", width=310)
        self.queue_panel.pack_propagate(False)
        self.setup_queue(button)
        self.listbox = tk.Listbox(self.queue_panel, bg="#141414", fg="white", selectbackground="#444444",
                                 borderwidth=0, highlightthickness=0, exportselection=False, font=("Segoe UI",10))
        scroll = tk.Scrollbar(self.queue_panel, command=self.listbox.yview)
        scroll.pack(side="right",fill="y")
        self.listbox.configure(yscrollcommand=lambda lo,hi:(scroll.set(lo,hi),self.remove_button.place_forget()))
        self.listbox.pack(fill="both",expand=True,padx=5)
        self.install_rows()
        self.meter = tk.Canvas(self.stage, height=1, width=1, bg="#000000", highlightthickness=0)
        self.meter.pack(fill="both", expand=True)
        self.meter.bind("<Configure>", self.build_ring)
        self.setup_tools(header,button)
        self.after(33, self.draw_levels)
        self.title.configure(text="AUDIO PLAYER")
        self.note.configure(text="Tracks & playlists: YouTube, Spotify, SoundCloud   /   Direct audio links   /   Local files")
        self.status.configure(text="Private playback   /   No songs saved to your library.")
        self.link = tk.StringVar()
        self.entry.configure(textvariable=self.link)
        self.link.trace_add("write", self.update_service)

    @staticmethod
    def stamp(seconds):
        minutes, seconds = divmod(int(seconds), 60)
        return f"{minutes:02}:{seconds:02}"

    def paint_seek(self):
        c = self.seek
        c.delete("all")
        w = max(130, c.winfo_width())
        end = w-62
        c.configure(cursor="hand2" if self.duration else "arrow")
        c.create_text(0,13,anchor="w",text=self.stamp(self.position),fill="#cccccc")
        c.create_text(w,13,anchor="e",text=self.stamp(self.duration) if self.duration else "--:--",fill="#cccccc")
        c.create_line(62,13,end,13,width=5,capstyle="round",fill="#383838")
        if self.duration:
            x = 62+(end-62)*self.position/self.duration
            c.create_line(62,13,x,13,width=5,capstyle="round",fill="#eeeeee")
            c.create_oval(x-6,7,x+6,19,fill="#cccccc" if self.dragging else "#ffffff",outline="")

    def scrub(self, event):
        if self.duration:
            self.dragging = True
            self.position = self.duration*min(1,max(0,(event.x-62)/max(1,self.seek.winfo_width()-124)))
            self.paint_seek()

    def commit_seek(self, event):
        if self.dragging:
            self.scrub(event)
            self.dragging = False
            self.await_seek = time.monotonic()+.8
            self.send(f"seek:{self.position:.4f}")
            self.paint_seek()

    def clock_update(self, position, duration):
        if self.dragging:
            return
        if not isfinite(duration) or duration <= 0:
            self.position = self.duration = 0
        elif isfinite(position):
            if time.monotonic() < self.await_seek and abs(position-self.position) > .35:
                return
            self.await_seek = 0
            self.duration = duration
            self.position = min(duration,max(0,position))
        self.paint_seek()

    def update_service(self, *_):
        self.bookmark.configure(text="★ Saved" if self.link.get().strip() in self.saved else "☆ Save playlist")
        self.external.pack_forget()
        try:
            _, kind = player_source(self.link.get().strip(), self.tab)
        except ValueError:
            return
        if kind in ("Spotify", "SoundCloud"):
            self.external.configure(text=f"Open {kind}  ↗")
            self.external.pack(side="right")

    def read_levels(self, proc):
        levels, events = self.levels, self.events
        with proc.stdout:
            for raw in proc.stdout:
                if self.proc is not proc:
                    break
                try:
                    levels.append(int(raw))
                except ValueError:
                    events.append(raw.strip())

    def build_ring(self, event):
        self.orbit = Orbit(event.width, event.height)
        self.meter.delete("all")
        self.frame = self.meter.create_image(event.width/2,event.height/2)
        self.paint_levels()

    def update_bass(self, target):
        target = min(1, max(0,target))
        transient = max(0, target-self.bass_floor)
        self.bass_floor += (target-self.bass_floor)*.22
        hit = min(1, transient*4 + target*.32)
        self.punch += (hit-self.punch)*(.94 if hit>self.punch else .13)
        self.impulse += (target-self.impulse)*(.88 if target>self.impulse else .14)

    def draw_levels(self):
        while self.events:
            state = self.events.popleft()
            if state.startswith((b"time:", b"fft:")):
                try:
                    data = list(map(float, state.split(b":",1)[1].split(b",")))
                except ValueError:
                    continue
                if state.startswith(b"time:") and len(data)==2:
                    self.clock_update(*data)
                elif len(data)==92 and all(isfinite(x) for x in data):
                    self.spectrum = (data[0]/10000, [x/255 for x in data[1:]])
                continue
            if state == b"error":
                if len(self.tracks)>1:
                    self.remove_at(self.index)
                    break
                self.stop()
                self.status.configure(text="Unable to play this audio. Check the link or choose another file.")
                break
            self.playing = state == b"playing"
            if self.playing and self.sleep_expired:
                self.send("pause")
            self.toggle.configure(text="Ⅱ   Pause" if self.playing else "▶   Play")
        if (self.proc or self.punch>.002 or self.impulse>.002) and self.winfo_viewable():
            value = self.levels[-1] if self.playing and self.levels and self.volume.get() else 0
            level = .13 if value < 0 else min(1, (value/10000)**.45)
            if self.spectrum and (not self.playing or not self.volume.get()):
                self.spectrum = (0, [0]*91)
            target = self.spectrum[0] if self.spectrum else level
            self.update_bass(target)
            self.history.appendleft(max(level, self.history[0]*.77))
            self.paint_levels()
        self.after(33 if self.proc or self.impulse>.002 or self.punch>.002 else 120, self.draw_levels)

    def paint_levels(self):
        if not hasattr(self,"orbit"):
            return
        bands = self.spectrum[1] if self.spectrum else [self.history[i//3] for i in range(91)]
        image = self.orbit.render(bands,self.impulse,self.punch,time.monotonic()*2)
        if self.accent:
            image=ImageOps.colorize(image,"black","white",mid=("#000000","#12ccff","#ff299b")[self.accent])
        self.visual = ImageTk.PhotoImage(image, master=self.meter)
        self.meter.itemconfigure(self.frame,image=self.visual)

    def choose_audio(self):
        path = filedialog.askopenfilename(filetypes=[("Audio","*.mp3 *.wav *.flac *.ogg *.m4a *.aac")])
        if path:
            self.open_local(path)

    def send(self, command):
        if self.proc:
            try:
                self.proc.stdin.write((str(command)+"\n").encode())
                self.proc.stdin.flush()
            except (OSError, ValueError):
                self.stop()

    def paint_volume(self):
        c = self.slider
        c.delete("all")
        end = max(9, c.winfo_width()-8)
        x = 8+(end-8)*self.volume.get()/100
        c.create_line(8,13,end,13,width=5,capstyle="round",fill="#383838")
        c.create_line(8,13,x,13,width=5,capstyle="round",fill="#eeeeee")
        c.create_oval(x-6,7,x+6,19,fill="#ffffff",outline="")

    def volume_input(self, event):
        self.slider.focus_set()
        self.set_volume(round(100*(event.x-8)/max(1,self.slider.winfo_width()-16)))

    def set_volume(self, value):
        self.volume.set(max(0,min(100,value)))
        self.paint_volume()
        self.send(self.volume.get())

    def paste(self):
        try:
            value = self.clipboard_get().strip()
            self.entry.delete(0,"end")
            self.entry.insert(0,value)
        except tk.TclError:
            self.status.configure(text="Copy a link first.")

    def open_service(self):
        try:
            link = self.entry.get().strip()
            player_source(link, self.tab)
            if not webbrowser.open_new_tab(link):
                raise ValueError("No browser available.")
        except (OSError, ValueError, webbrowser.Error) as error:
            self.status.configure(text=str(error))

    def stop(self, keep_queue=False):
        if not keep_queue:
            self.tracks = []
            self.order = []
            self.visible = []
            self.shuffle = False
            self.repeat = 0
            self.index = 0
            self.search.set("")
            self.queue_panel.pack_forget()
            self.listbox.delete(0,"end")
        if self.pending:
            self.pending.set()
            self.pending = None
        self.close_helper()
        if not keep_queue:
            self.active = None
        self.playing = False
        self.events = deque(maxlen=12)
        self.toggle.configure(text="▶   Play", state="normal")
        self.host.pack_forget()
        self.host.configure(height=1)
        self.host.pack(fill="x", side="bottom", before=self.meter)
        self.position = self.duration = self.await_seek = 0
        self.sleep_expired = False
        self.artwork()
        self.rate.configure(state="normal",text=self.speed+" ▾")
        self.dragging = False
        self.spectrum = None
        self.paint_seek()
        self.levels = deque(maxlen=32)
        self.history = deque([0.0]*32, maxlen=32)
        self.paint_levels()
        self.status.configure(text="Player closed. No playback files kept in your library.")

    def close_helper(self):
        proc,self.proc=self.proc,None
        if proc:
            try:
                proc.stdin.close()
            except OSError:
                pass  # The playback host already exited.

    def play(self):
        try:
            link = self.entry.get().strip()
            self.focus_set()
            self.sleep_expired=False
            if self.pending and self.active == link:
                return
            if self.exe and not Path(self.exe).is_file():
                raise ValueError("Player helper missing. Run build-player.ps1, then reopen Mixtape.")
            if self.proc and self.active == link:
                self.send("pause" if self.playing else "play")
                return
            local = self.local and link == self.local
            if local and not Path(link).is_file():
                raise ValueError("File not found. Choose an audio file again.")
            source, kind = ("https://mixtape.example/media", "Audio") if local else player_source(link, self.tab)
            self.stop()
            self.active = link
            playlist = youtube_list(link) if kind.startswith("YouTube") else None
            if playlist:
                result = Future()
                self.pending = threading.Event()
                self.toggle.configure(text="Loading", state="disabled")
                self.status.configure(text="Reading YouTube playlist…")
                threading.Thread(target=read_queue,args=(playlist,self.pending,result),daemon=True).start()
                self.poll_queue(self.pending,result,source)
                return
            if kind == "YouTube":
                self.prepare_track(source)
                return
            self.start_player(source, kind, link if local else None)
        except (OSError, ValueError) as error:
            self.status.configure(text=str(error))

    def poll_queue(self, token, result, source):
        if token is not self.pending:
            return
        if not result.done():
            self.after(100,self.poll_queue,token,result,source)
            return
        try:
            self.tracks = result.result()
        except Exception as error:
            self.stop()
            self.status.configure(text=f"YouTube: {str(error)[:180]}")
            return
        self.order=list(range(len(self.tracks)))
        self.jump(next((i for i,(url,_) in enumerate(self.tracks) if url==source),0))

    def jump(self, index):
        if not 0 <= index < len(self.tracks):
            return
        self.stop(keep_queue=True)
        self.index = index
        self.refresh_queue(True)
        self.prepare_track(self.tracks[index][0])

    def prepare_track(self, source):
        self.pending = threading.Event()
        result, progress = Future(), deque(maxlen=1)
        self.toggle.configure(text="Loading", state="disabled")
        self.status.configure(text="Preparing temporary YouTube audio…")
        threading.Thread(target=prepare_youtube,
            args=(source, self.pending, progress, result), daemon=False).start()
        self.poll_audio(self.pending, progress, result)

    def poll_audio(self, token, progress, result):
        if token is not self.pending:
            return
        if not result.done():
            if progress:
                self.status.configure(text=f"Preparing audio   /   {progress[-1]}%")
            self.after(100, self.poll_audio, token, progress, result)
            return
        self.pending = None
        self.toggle.configure(text="▶   Play", state="normal")
        try:
            folder, path, title = result.result()
        except Exception as error:
            if len(self.tracks)>1:
                failed=self.index
                self.tracks.pop(failed)
                pos=self.order.index(failed)
                self.order=[n-(n>failed) for n in self.order if n!=failed]
                if pos<len(self.order) or self.repeat==1:
                    self.jump(self.order[pos%len(self.order)])
                    return
            self.stop()
            self.status.configure(text=f"YouTube: {str(error)[:180]}")
            return
        if self.tracks:
            title = self.track_label(title)
        self.start_player("https://mixtape.example/media", "Audio", str(path), folder, title)

    def start_player(self, source, kind, path=None, audio=None, title=None):
        try:
            markup = document(source, kind, self.volume.get())
            if kind=="Audio":
                markup=markup.replace("player=audio;",f"player=audio;audio.playbackRate={self.speed[:-1]};")
            else:
                self.rate.configure(state="disabled",text="1x")
            if audio:
                video_url=self.tracks[self.index][0] if self.tracks else player_source(self.active,self.tab)[0]
                self.artwork(video=video_url.split("v=")[-1])
            elif path:
                self.artwork(path=path)
            collection = ((kind=="Spotify" and ("/playlist/" in source or "/album/" in source))
                          or (kind=="SoundCloud" and "/sets/" in urlsplit(self.active).path))
            if collection:
                self.host.pack_forget()
                self.host.configure(width=330)
                self.host.pack(side="right",fill="y",before=self.meter)
            else:
                self.host.configure(height=1 if kind=="Audio" else 90)
            profile = tempfile.TemporaryDirectory(prefix="Mixtape-", ignore_cleanup_errors=True)
            proc = subprocess.Popen([str(self.exe), str(self.host.winfo_id()), profile.name]+([path] if path else []),
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
            self.proc = proc
            threading.Thread(target=self.read_levels, args=(proc,), daemon=True).start()
            threading.Thread(target=cleanup_after_exit, args=(proc, profile, audio), daemon=False).start()
            self.watch(proc)
            proc.stdin.write((markup+"\n"+str(self.volume.get())+"\n").encode())
            proc.stdin.flush()
            if collection:
                title = kind+"   /   Select a track in the playlist. Playback availability varies by track."
            self.status.configure(text=title or (Path(path).name if path else kind+"   /   Audio only"))
        except (OSError, ValueError) as error:
            self.stop()
            self.status.configure(text=str(error))

    def watch(self, proc):
        if proc.poll() is None:
            self.after(250, self.watch, proc)
            return
        if self.proc is proc:
            if not proc.returncode and not self.sleep_expired and self.step(1,automatic=True):
                return
            self.stop()
            self.status.configure(text="Playback finished." if not proc.returncode else
                                  "Player unavailable. Check Microsoft Edge WebView2 Runtime.")
