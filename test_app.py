import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import app
import streams


class ConverterTests(unittest.TestCase):
    def test_filtered_queue_transitions(self):
        root = app.tk.Tk()
        self.addCleanup(self.close_ui,root)
        p = streams.StreamPanel(root,None)
        p.pack()
        p.tracks = [("a","Mix"),("b","Solo"),("c","Mix"),("d","Final")]
        p.index = 1
        with patch("controls.random.shuffle",side_effect=lambda order: order.reverse()), patch.object(p,"prepare_track") as start:
            p.mix_queue()
            self.assertIsNone(p.neighbor(-1))
            p.search.set("MIX")
            self.assertEqual(p.visible,[2,0])
            p.pick(0)
            start.assert_called_with("c")
            self.assertTrue(p.queue_panel.winfo_manager())
            p.remove_at(1)
            self.assertEqual(p.tracks[p.index][0],"c")
            p.remove_at(p.index)
            start.assert_called_with("a")
            self.assertFalse(p.step(1))
            p.cycle_repeat()
            self.assertEqual(p.neighbor(1),1)
            p.cycle_repeat()
            self.assertEqual(p.neighbor(1,True),p.index)
            p.remove_at(1)
            self.assertFalse(p.queue_panel.winfo_manager())
            self.assertFalse(p.step(-1))

    def test_editing_and_shortcuts(self):
        root = app.TkinterDnD.Tk()
        self.addCleanup(self.close_ui,root)
        ui = app.PlaylistMp3App(root)
        p = ui.streams
        for tab,fields in (("Converter",[ui.url_entry,ui.folder_entry]),("Player",[p.entry,p.search_entry])):
            ui.select_tab(tab)
            p.tracks=[("a","A"),("b","B")]
            p.order=[0,1]
            p.refresh_queue()
            root.update()
            for field in fields:
                field.focus_force()
                root.update()
                with patch.object(field,"clipboard_get",return_value="example"), patch.object(p,"play") as play:
                    field.event_generate("<<SelectAll>>")
                    field.edit_menu.invoke(2)
                    self.assertEqual(field.get(),"example")
                    field.event_generate("<KeyPress>",state=4,keycode=65)
                    field.event_generate("<KeyPress>",state=4,keycode=86)
                    self.assertEqual(field.get(),"example")
                    field.event_generate("<space>")
                    play.assert_not_called()
        p.duration=12
        with patch.object(p,"send"):
            p.skip(30)
            self.assertEqual(p.position,12)
            p.skip(-30)
            self.assertEqual(p.position,0)

    def test_playlist_sources(self):
        source = lambda link: streams.player_source(link, "Player")
        playlist = "https://www.youtube.com/playlist?list=PL123"
        self.assertEqual(source(playlist), (playlist, "YouTube playlist"))
        self.assertEqual(streams.youtube_list("https://youtu.be/abcdefgh_-1?list=PL123"), playlist)
        spotify = source("https://open.spotify.com/playlist/"+"a"*22+"?si=123")
        self.assertIn("spotify:playlist:", streams.document(*spotify))
        self.assertIn("height:352", streams.document(*spotify))
        sound = source("https://soundcloud.com/artist/sets/collection")
        self.assertIn("%2Fsets%2F", streams.document(*sound))

    def test_player_queue(self):
        root = app.tk.Tk()
        self.addCleanup(self.close_ui,root)
        p = streams.StreamPanel(root,None)
        p.pack(fill="both",expand=True)
        result = streams.Future()
        with patch.object(streams.yt_dlp, "YoutubeDL") as factory:
            extract = factory.return_value.__enter__.return_value.extract_info
            extract.return_value = {"entries":[{"id":"a"*11},None,{"id":"b"*11},
                                                {"id":"c"*11,"availability":"private"},{"id":"d"*11}]}
            p.pending = streams.threading.Event()
            streams.read_queue("playlist",p.pending,result)
            extract.assert_called_once_with("playlist",download=False)
        with patch.object(p,"prepare_track") as prepare:
            p.poll_queue(p.pending,result,"https://www.youtube.com/watch?v="+"b"*11)
            self.assertEqual((p.index,len(p.tracks)),(1,3))
            p.previous.invoke()
            self.assertEqual(p.index,0)
            p.next_track.invoke()
            self.assertEqual(p.index,1)
            from unittest.mock import Mock
            p.proc = Mock(returncode=0)
            p.proc.poll.return_value = 0
            p.watch(p.proc)
            self.assertEqual(p.index,2)
            prepare.assert_called_with("https://www.youtube.com/watch?v="+"d"*11)
            p.stop()
            self.assertFalse(p.tracks)

    def test_monochrome_kick(self):
        from types import SimpleNamespace
        env = SimpleNamespace(impulse=0, punch=0, bass_floor=0)
        streams.StreamPanel.update_bass(env, 1)
        self.assertGreater(env.punch, .9)
        streams.StreamPanel.update_bass(env, 0)
        self.assertTrue(.7 < env.punch < .9)
        for width, height in [(692, 212), (242, 350), (1200, 700)]:
            orbit = streams.Orbit(width, height)
            image = orbit.render([1]*91, 1, 1, 1)
            self.assertEqual(image.mode, "L")
            self.assertLessEqual(image.width, width)
            self.assertLessEqual(image.height, height)
            left, top, right, bottom = image.point(lambda p: 255 if p>165 else 0).getbbox()
            self.assertGreater(min(left, top, image.width-right, image.height-bottom), 1)
            self.assertLessEqual(abs(left+right-2*orbit.x), 3)
            self.assertGreater(right-left, 2.7*orbit.r)

    @staticmethod
    def close_ui(root):
        for callback in root.tk.call("after", "info"):
            root.tk.call("after", "cancel", callback)
        root.destroy()

    def test_scrub_and_volume(self):
        root = app.tk.Tk()
        self.addCleanup(self.close_ui, root)
        panel = streams.StreamPanel(root, None)
        panel.pack(fill="both", expand=True)
        root.update()
        panel.clock_update(0, float("nan"))
        self.assertEqual(panel.duration, 0)
        self.assertEqual(panel.stamp(125.6), "02:05")
        panel.clock_update(10, 120)
        with patch.object(panel, "send") as send:
            mid = panel.seek.winfo_width()//2
            panel.seek.event_generate("<Button-1>", x=62)
            panel.seek.event_generate("<B1-Motion>", x=mid)
            panel.clock_update(11, 120)
            self.assertAlmostEqual(panel.position, 60, delta=0.2)
            send.assert_not_called()
            panel.seek.event_generate("<ButtonRelease-1>", x=mid)
            self.assertTrue(send.call_args.args[0].startswith("seek:"))
            panel.clock_update(12, 120)
            self.assertAlmostEqual(panel.position, 60, delta=0.2)
            panel.slider.event_generate("<Button-1>", x=8)
            send.assert_called_with(0)
            panel.slider.event_generate("<B1-Motion>", x=147)
            send.assert_called_with(100)

    def test_youtube_audio_only(self):
        link = "https://www.youtube.com/watch?v=abcdefgh_-1"
        for prefix in ("youtu.be/", "music.youtube.com/watch?v=", "youtube.com/shorts/"):
            url = "https://" + prefix + "abcdefgh_-1" + ("&" if "?" in prefix else "?") + "list=PL1"
            self.assertEqual(streams.player_source(url, "Player"), (link, "YouTube"))
        with patch.object(streams.yt_dlp, "YoutubeDL") as factory:
            def extract(url, download):
                self.assertEqual(url, link)
                opts = factory.call_args.args[0]
                self.assertTrue(opts["noplaylist"])
                self.assertTrue(all("vcodec=none" in fmt for fmt in opts["format"].split("/")))
                opts["progress_hooks"][0]({"downloaded_bytes": 2, "total_bytes": 4})
                Path(opts["outtmpl"] % {"ext": "m4a"}).write_bytes(b"fixture")
                return {"title": "Test"}
            factory.return_value.__enter__.return_value.extract_info.side_effect = extract
            result, progress = streams.Future(), []
            cancel = streams.threading.Event()
            streams.prepare_youtube(link, cancel, progress, result)
            folder, path, title = result.result(timeout=1)
            self.assertEqual((progress, title), ([50], "Test"))
            self.assertTrue(path.exists())
            folder.cleanup()
            cancel.set()
            streams.prepare_youtube(link, cancel, progress, streams.Future())
            self.assertFalse(Path(factory.call_args.args[0]["outtmpl"]).parent.exists())

    def test_audio_controls(self):
        import io
        from types import SimpleNamespace
        pipe = io.BytesIO()
        panel = SimpleNamespace(proc=SimpleNamespace(stdin=pipe))
        for cmd in ("pause", "play", 0, 40):
            streams.StreamPanel.send(panel, cmd)
        self.assertEqual(pipe.getvalue(), b"pause\nplay\n0\n40\n")
        markup = streams.document("https://example.org/test.wav", "Audio")
        self.assertIn("<audio", markup)
        self.assertNotIn("<video", markup)
        self.assertNotIn("\n", markup)
        with self.assertRaises(ValueError):
            streams.document("https://youtu.be/abcdefgh_-1", "YouTube")

    def test_player_links(self):
        source = streams.player_source
        spotify = "https://open.spotify.com/track/" + "a"*22
        self.assertIn("/embed/track/", source(spotify, "Spotify")[0])
        self.assertIn("w.soundcloud.com", source("https://soundcloud.com/user/song", "SoundCloud")[0])
        self.assertEqual(source("https://example.org/sample.mp3?t=1","Player")[1], "Audio")
        self.assertEqual(source("https://youtu.be/abcdefgh_-1","Player")[1], "YouTube")
        for bad in ("javascript:alert(1)", "https://open.spotify.com.evil.org/track/x", "file:///song.mp3"):
            with self.assertRaises(ValueError):
                source(bad, "Player")
        with self.assertRaises(ValueError):
            source(spotify, "SoundCloud")

    def test_links(self):
        validate = app.PlaylistMp3App.validate_youtube_url
        for prefix in ("youtu.be/", "youtube.com/shorts/", "youtube.com/watch?v="):
            validate("https://" + prefix + "abcdefgh_-1", "video")
        validate("https://music.youtube.com/playlist?list=PL123")
        for url in ("youtube.com/watch?v=abc", "youtu.be/x", "example.com/watch?v=abcdefgh_-1",
                    "user@youtube.com/watch?v=abcdefgh_-1", "youtu.be:invalid/abcdefgh_-1"):
            with self.assertRaises(ValueError):
                validate("https://" + url, "video")

    def test_missing_helper(self):
        root = app.tk.Tk()
        self.addCleanup(self.close_ui, root)
        panel = streams.StreamPanel(root, Path("missing-helper/Player.exe"))
        panel.link.set("https://youtu.be/abcdefgh_-1")
        panel.play()
        self.assertIsNone(panel.pending)
        self.assertIn("build-player.ps1", panel.status["text"])

    def test_controls(self):
        root = app.tk.Tk()
        self.addCleanup(self.close_ui, root)
        ui = app.PlaylistMp3App(root)
        self.assertEqual(root.title(), "Mixtape")
        root.update()
        self.assertEqual(list(ui.tabs), ["Converter", "Player"])
        ui.select_tab("Player")
        panel = ui.streams
        panel.link.set("https://open.spotify.com/track/"+"a"*22)
        self.assertIn("Spotify", panel.external["text"])
        panel.link.set("https://soundcloud.com/user/song")
        self.assertIn("SoundCloud", panel.external["text"])
        panel.link.set("")
        self.assertFalse(panel.external.winfo_manager())
        ui.select_tab("Converter")
        ui.mode_buttons[1].invoke()
        self.assertIn("video", ui.start_button["text"].lower())
        with patch.object(app.webbrowser, "open_new_tab") as launch:
            ui.x_button.invoke()
            launch.assert_called_once_with("https://x.com/TI2y0")
        ui.is_running = True
        ui.set_controls_running(True)
        ui.pause_button.invoke()
        self.assertTrue(ui.pause_requested.is_set())
        ui.continue_button.invoke()
        self.assertFalse(ui.pause_requested.is_set())
        ui.cancel_button.invoke()
        self.assertTrue(ui.cancel_requested.is_set())

    def test_results(self):
        worker = app.PlaylistMp3App.__new__(app.PlaylistMp3App)
        worker.events = app.queue.Queue()
        worker.cancel_requested = app.threading.Event()
        worker.pause_requested = app.threading.Event()
        with tempfile.TemporaryDirectory() as folder, patch.object(app.yt_dlp, "YoutubeDL") as factory:
            for key, code, expected in (("ExtractAudio", 1, "partial"),
                                        ("FFmpegExtractAudio", 0, "complete"),
                                        (None, 0, "skipped"), (None, 1, "error")):
                def simulate(urls):
                    if key:
                        hook = factory.call_args.args[0]["postprocessor_hooks"][0]
                        hook({"postprocessor": key, "status": "finished"})
                    return code
                factory.return_value.__enter__.return_value.download.side_effect = simulate
                worker.download_media("offline", Path(folder))
                if key:
                    self.assertEqual(worker.events.get_nowait()[0], "progress")
                self.assertEqual(worker.events.get_nowait()[0], expected)

    def test_local_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "silence.wav"
            with wave.open(str(source), "wb") as audio:
                audio.setparams((1, 2, 44100, 0, "NONE", ""))
                audio.writeframes(bytes(88200))
            target = source.with_suffix(".mp3")
            subprocess.run([app.imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error",
                            "-i", str(source), "-b:a", "192k", str(target)], check=True)
            self.assertGreater(target.stat().st_size, 20000)
