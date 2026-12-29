"""Shared editing, local preferences and native player controls."""
import io
import json
import os
import random
import threading
import time
import tkinter as tk
from pathlib import Path
from urllib.request import urlopen

from PIL.ImageChops import darker
from PIL import Image, ImageDraw, ImageOps, ImageTk
import mutagen


def editable(field):
    field.configure(exportselection=False)
    menu = tk.Menu(field, tearoff=False, bg="#222222", fg="white", activebackground="#555555")
    field.edit_menu = menu

    def select(event=None):
        field.selection_range(0, "end")
        field.icursor("end")
        return "break"

    def paste(event=None):
        if str(field["state"]) == "normal":
            try:
                text = field.clipboard_get()
                if field.selection_present():
                    field.delete("sel.first", "sel.last")
                field.insert("insert", text.rstrip("\r\n"))
                field.xview("insert")
            except tk.TclError:
                pass
        return "break"

    def action(name):
        field.event_generate("<<" + name + ">>")
        return "break"

    field.bind("<<Paste>>", paste)
    field.bind("<<SelectAll>>", select)
    for label,key in (("Cut","x"),("Copy","c"),("Paste","v"),("SelectAll","a")):
        menu.add_command(label="Select all" if key=="a" else label,
                         command=lambda name=label: action(name))
        for modifier in (("Control","Command") if field.tk.call("tk","windowingsystem")=="aqua" else ("Control",)):
            field.bind(f"<{modifier}-{key}>",lambda e,name=label: action(name))
    if os.name == "nt":
        def physical(event):
            name = {65:"SelectAll",67:"Copy",86:"Paste",88:"Cut"}.get(event.keycode)
            if name and not event.state & 8:
                return action(name)
        field.bind("<Control-KeyPress>", physical)

    def popup(event):
        field.focus_set()
        try:
            menu.tk_popup(event.x_root,event.y_root)
        finally:
            menu.grab_release()
        return "break"
    field.bind("<Button-3>",popup)
    if field.tk.call("tk","windowingsystem")=="aqua":
        field.bind("<Button-2>",popup)
    return field


def storage(name):
    return Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Mixtape" / (name+".json")


def load_items(name):
    try:
        items=json.loads(storage(name).read_text(encoding="utf-8"))
        return [x for x in items if isinstance(x,str)] if isinstance(items,list) else []
    except (OSError,ValueError):
        return []


def save_items(name,items):
    path=storage(name)
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(items,ensure_ascii=False),encoding="utf-8")
    temp.replace(path)


def cover(path, video):
    try:
        if video:
            with urlopen(f"https://i.ytimg.com/vi/{video}/mqdefault.jpg",timeout=3) as response:
                data=response.read(2_000_000)
        else:
            media=mutagen.File(path)
            if getattr(media,"pictures",None):
                data=media.pictures[0].data
            elif hasattr(media.tags,"getall"):
                data=media.tags.getall("APIC")[0].data
            else:
                data=media.tags["covr"][0]
        with Image.open(io.BytesIO(data)) as image:
            if image.width*image.height>16000000:
                return None
            return rounded(image)
    except Exception:
        return None


def rounded(image):
    result=ImageOps.fit(image.convert("RGBA"),(36,36),method=Image.Resampling.LANCZOS)
    mask=Image.new("L",result.size)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,35,35),8,fill=255)
    result.putalpha(darker(result.getchannel("A"),mask))
    return result


class PlayerControls:
    def setup_queue(self,button):
        self.order=[]
        self.visible=[]
        self.shuffle=False
        self.repeat=0
        self.search=tk.StringVar()
        self.search_entry=editable(tk.Entry(self.queue_panel,textvariable=self.search,
            relief="flat",bg="#292929",fg="white",insertbackground="white",font=("Segoe UI",10)))
        tk.Label(self.queue_panel,text="SEARCH QUEUE",bg="#141414",fg="#bbbbbb",
                 font=("Segoe UI",8,"bold")).pack(anchor="w",padx=10,pady=(7,2))
        self.search_entry.pack(fill="x",padx=8,ipady=4)
        self.search.trace_add("write",lambda *_:self.refresh_queue())
        nav=tk.Frame(self.queue_panel,bg="#141414")
        nav.pack(fill="x",padx=6,pady=6)
        self.previous=button(nav,"‹ Prev",lambda:self.step(-1))
        self.next_track=button(nav,"Next ›",lambda:self.step(1))
        self.mix=button(nav,"Shuffle",self.mix_queue)
        self.loop=button(nav,"Repeat: Off",self.cycle_repeat)
        for b in (self.previous,self.next_track,self.mix,self.loop):
            b.configure(padx=4,pady=5,font=("Segoe UI",9,"bold"))
            b.pack(side="left",expand=True,fill="x",padx=1)

    def install_rows(self):
        self.remove_button=tk.Button(self.listbox,text="×",bg="#383838",fg="white",bd=0,
            cursor="hand2",font=("Segoe UI",10,"bold"),command=self.remove_hover)
        self.hover=None
        self.listbox.bind("<Motion>",self.hover_row)
        self.listbox.bind("<Leave>",lambda e:self.after_idle(self.hide_hover))
        self.remove_button.bind("<Leave>",lambda e:self.remove_button.place_forget())
        self.listbox.bind("<MouseWheel>",lambda e:self.remove_button.place_forget())
        self.listbox.bind("<Double-Button-1>",lambda e:self.pick(self.listbox.nearest(e.y)))
        self.listbox.bind("<Return>",lambda e:self.pick(self.listbox.index("active")))
        self.listbox.bind("<Delete>",lambda e:self.remove_at(self.visible[self.listbox.index("active")])
                          if self.visible else None)

    def hide_hover(self):
        if self.winfo_containing(*self.winfo_pointerxy()) is not self.remove_button:
            self.remove_button.place_forget()

    def hover_row(self,event):
        row=self.listbox.nearest(event.y)
        box=self.listbox.bbox(row) if 0<=row<len(self.visible) else None
        if not box or event.y>=box[1]+box[3]:
            self.remove_button.place_forget()
            return
        self.hover=self.visible[row]
        self.remove_button.place(relx=1,x=-24,y=box[1],width=23,height=box[3])

    def remove_hover(self):
        if self.hover is not None:
            self.remove_at(self.hover)

    def pick(self,row):
        if 0<=row<len(self.visible):
            self.jump(self.visible[row])

    def refresh_queue(self,follow=False):
        self.hover=None
        self.remove_button.place_forget()
        self.listbox.delete(0,"end")
        if len(self.tracks)<2:
            self.queue_panel.pack_forget()
            self.visible=[]
            return
        if not self.queue_panel.winfo_manager():
            self.queue_panel.pack(side="right",fill="y",before=self.meter)
        query=self.search.get().casefold().strip()
        self.visible=[i for i in self.order if query in self.tracks[i][1].casefold()]
        for i in self.visible:
            self.listbox.insert("end",f"{i+1:02}   {self.tracks[i][1]}")
        if self.index in self.visible:
            row=self.visible.index(self.index)
            self.listbox.selection_set(row)
            self.listbox.activate(row)
            if follow:
                self.listbox.see(row)
        for btn,active in ((self.mix,self.shuffle),(self.loop,self.repeat)):
            btn.configure(bg="#efefef" if active else "#303030",fg="black" if active else "white")
        self.loop.configure(text=("Repeat: Off","Repeat: All","Repeat: One")[self.repeat])
        self.previous.configure(state="normal" if self.neighbor(-1) is not None else "disabled")
        self.next_track.configure(state="normal" if self.neighbor(1) is not None else "disabled")

    def mix_queue(self):
        self.shuffle=not self.shuffle
        self.order=list(range(len(self.tracks)))
        if self.shuffle and self.tracks:
            self.order.remove(self.index)
            random.shuffle(self.order)
            self.order.insert(0,self.index)
        self.refresh_queue(True)

    def cycle_repeat(self):
        self.repeat=(self.repeat+1)%3
        self.refresh_queue()

    def neighbor(self,direction,automatic=False):
        if self.index not in self.order or len(self.order)<2:
            return None
        if automatic and self.repeat==2:
            return self.index
        pos=self.order.index(self.index)+direction
        if self.repeat==1:
            pos%=len(self.order)
        return self.order[pos] if 0<=pos<len(self.order) else None

    def step(self,direction,automatic=False):
        other=self.neighbor(direction,automatic)
        if other is not None:
            self.jump(other)
            return True
        return False

    def remove_at(self,i):
        if not 0<=i<len(self.tracks):
            return
        pos=self.order.index(i)
        self.tracks.pop(i)
        self.order=[n-(n>i) for n in self.order if n!=i]
        if not self.order:
            self.stop()
            return
        if len(self.order)==1:
            self.repeat=0
            self.shuffle=False
        if i==self.index:
            self.jump(self.order[pos%len(self.order)])
        else:
            self.index-=i<self.index
            self.refresh_queue()
            if self.proc:
                self.status.configure(text=self.track_label(self.tracks[self.index][1]))

    def track_label(self,title):
        return f"{self.index+1}/{len(self.order)}   /   {title}" if self.order else title

    def setup_tools(self,header,button):
        self.accent=0
        self.deadline=None
        self.sleep_expired=False
        self.speed="1x"
        self.saved=load_items("playlists")
        self.bookmark=button(header,"☆ Save playlist",self.save_playlist)
        self.saved_button=button(header,"Saved ▾",self.show_saved)
        self.tint=button(header,"White Neon",self.change_accent)
        self.timer=button(header,"Sleep: Off",self.show_timer)
        for b in (self.timer,self.tint,self.saved_button,self.bookmark):
            b.configure(padx=8,pady=5,font=("Segoe UI",9,"bold"))
            b.pack(side="right",padx=2)
        self.after(500,self.tick)
        root=self.winfo_toplevel()
        self.popup_menu=tk.Menu(self,tearoff=False,bg="#202020",fg="white",activebackground="#484848")
        # Handle playback before Tk's default Space-on-button binding.
        tag="PlayerKeys"+str(self)
        def attach(widget):
            widget.bindtags((tag,)+widget.bindtags())
            for child in widget.winfo_children():
                attach(child)
        attach(self)
        for key in ("space","Left","Right","Up","Down"):
            root.bind_class(tag,"<KeyPress-"+key+">",self.shortcut)
            root.bind("<KeyPress-"+key+">",self.shortcut,add="+")
        self.bind("<Button-1>",lambda e:self.focus_set())
        self.meter.bind("<Button-1>",lambda e:self.focus_set())
        if hasattr(root,"drop_target_register") and root.tk.call("info","commands","tkdnd::drop_target"):
            root.drop_target_register("DND_Files")
            root.dnd_bind("<<Drop>>",self.drop_files)

    def shortcut(self,event):
        if not self.winfo_viewable() or event.state & 0x0c:
            return
        widget=self.focus_get()
        if isinstance(widget,(tk.Entry,tk.Text,tk.Spinbox)) or (widget and widget.winfo_class() in
                ("TEntry","TCombobox","TSpinbox","Menu")):
            return
        if event.keysym=="space":
            self.play()
        elif event.keysym in ("Left","Right"):
            self.skip(5 if event.keysym=="Right" else -5)
        else:
            self.set_volume(self.volume.get()+(5 if event.keysym=="Up" else -5))
        return "break"

    def skip(self,delta):
        if self.duration and not self.dragging:
            self.position=max(0,min(self.duration,self.position+delta))
            self.await_seek=time.monotonic()+.8
            self.send(f"seek:{self.position:.4f}")
            self.paint_seek()

    def drop_files(self,event):
        if self.winfo_viewable():
            for path in self.tk.splitlist(event.data):
                if Path(path).suffix.lower() in {".mp3",".wav",".m4a",".ogg",".aac",".flac"} and Path(path).is_file():
                    self.open_local(path)
                    return "copy"
            self.status.configure(text="Drop a supported audio file.")
        return "refuse_drop"

    def open_local(self,path):
        self.local=str(path)
        self.link.set(self.local)
        if self.proc and self.active==self.local and self.playing:
            return
        self.play()

    def popup(self,button,choices,callback):
        menu=self.popup_menu
        menu.delete(0,"end")
        for title,value in choices:
            menu.add_command(label=title,command=lambda v=value:callback(v))
        try:
            menu.tk_popup(button.winfo_rootx(),button.winfo_rooty()+button.winfo_height())
        finally:
            menu.grab_release()

    def save_playlist(self):
        from streams import player_source, youtube_list
        link=self.link.get().strip()
        try:
            url,kind=player_source(link,self.tab)
            if not (youtube_list(link) or (kind=="Spotify" and "/playlist/" in url)
                    or (kind=="SoundCloud" and "/sets/" in link)):
                raise ValueError()
            items=[link]+[v for v in self.saved if v!=link]
            save_items("playlists",items)
            self.saved=items
            self.bookmark.configure(text="★ Saved")
        except ValueError:
            self.status.configure(text="Paste a full playlist URL to bookmark it.")
        except OSError:
            self.status.configure(text="Could not save playlists on this device.")

    def show_saved(self):
        if not self.saved:
            self.status.configure(text="No favorites yet. Paste a playlist and select ☆ Save playlist.")
            return
        self.popup(self.saved_button,[(url.split("://")[-1][:72],url) for url in self.saved],self.load_saved)

    def load_saved(self,url):
        self.link.set(url)
        if self.active!=url or not self.playing:
            self.play()

    def show_timer(self):
        self.popup(self.timer,[(f"{n} min" if n else "Off",n) for n in (0,15,30,60)],self.set_timer)

    def set_timer(self,minutes):
        self.deadline=time.monotonic()+minutes*60 if minutes else None
        self.sleep_expired=False
        self.timer.configure(text=f"Sleep {minutes}:00" if minutes else "Sleep: Off")

    def tick(self):
        if self.deadline:
            left=max(0,round(self.deadline-time.monotonic()))
            self.timer.configure(text="Sleep "+self.stamp(left))
            if time.monotonic()>=self.deadline:
                self.set_timer(0)
                if self.pending:
                    self.stop()
                elif self.proc:
                    self.sleep_expired=True
                    self.send("pause")
                self.status.configure(text="Sleep timer ended.")
        self.after(500,self.tick)

    def change_accent(self):
        self.accent=(self.accent+1)%3
        self.tint.configure(text=("White Neon","Cyan Blue","Pink / Magenta")[self.accent],
                            fg=("white","#75eaff","#ff90ce")[self.accent])
        self.paint_levels()

    def show_speed(self):
        self.popup(self.rate,[(x,x) for x in ("0.75x","1x","1.25x","1.5x")],self.set_speed)

    def set_speed(self,speed):
        self.speed=speed
        self.rate.configure(text=speed+" ▾")
        self.send("rate:"+speed[:-1])

    def artwork(self,path=None,video=None):
        self.art_id=object()
        self.art.configure(image=self.fallback)
        if not (path or video):
            return
        token=self.art_id
        result=[]
        def read():
            result.append(cover(path,video))
        def check():
            if token is not self.art_id:
                return
            if not result:
                self.after(100,check)
            elif result[0] is not None:
                self.photo=ImageTk.PhotoImage(result[0],master=self)
                self.art.configure(image=self.photo)
        threading.Thread(target=read,daemon=True).start()
        check()
