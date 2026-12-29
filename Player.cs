using System;
using System.IO;
using System.Drawing;
using System.Text;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using Microsoft.Web.WebView2.Core;
using NAudio.CoreAudioApi;
using System.Linq;
using System.Collections.Generic;

class Player : Form {
    [DllImport("user32.dll")] static extern IntPtr SetParent(IntPtr child, IntPtr parent);
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr window, out Rectangle bounds);
    readonly Timer timer = new Timer { Interval = 120 };
    CoreWebView2Controller controller;
    volatile bool stop;
    const string Origin = "https://mixtape.example/";
    readonly Timer meter = new Timer { Interval = 33 };
    readonly List<AudioSessionControl> sessions = new List<AudioSessionControl>();
    MMDevice device;
    int refresh;
    volatile int volume = 80;
    bool nativeAudio;
    bool loaded;

    void Command(string line) {
        int value;
        if (int.TryParse(line, out value)) volume = Math.Max(0, Math.Min(100, value));
        if (!loaded) return;
        var web = controller.CoreWebView2;
        web.IsMuted = volume == 0;
        web.PostWebMessageAsString(line);
    }

    void ReleaseMeter() {
        foreach (var session in sessions) session.Dispose();
        sessions.Clear();
        if (device != null) device.Dispose();
        device = null;
    }

    void Sample(CoreWebView2Environment env, CoreWebView2 web) {
        int level = 0;
        try {
            if (refresh-- <= 0) {
                refresh = 30;
                ReleaseMeter();
                var ids = env.GetProcessInfos().Select(p => (uint)p.ProcessId).ToList();
                using (var devices = new MMDeviceEnumerator())
                    device = devices.GetDefaultAudioEndpoint(DataFlow.Render, Role.Multimedia);
                var all = device.AudioSessionManager.Sessions;
                for (int i = 0; i < all.Count; i++) {
                    var session = all[i];
                    if (ids.Contains(session.GetProcessID)) sessions.Add(session);
                    else session.Dispose();
                }
            }
            foreach (var session in sessions) {
                float gain = nativeAudio ? 1f : volume * volume / 10000f;
                if (Math.Abs(session.SimpleAudioVolume.Volume - gain) > .00001)
                    session.SimpleAudioVolume.Volume = gain;
                level = Math.Max(level, (int)(session.AudioMeterInformation.MasterPeakValue * 10000));
            }
        } catch (COMException) { ReleaseMeter(); }
        if (sessions.Count == 0 && web.IsDocumentPlayingAudio) level = -1;
        try { Console.WriteLine(level); } catch (IOException) { stop = true; }
    }

    [STAThread]
    static int Main(string[] args) {
        var player = new Player();
        var parent = new IntPtr(long.Parse(args[0]));
        Console.InputEncoding = Encoding.UTF8;
        var html = Console.ReadLine();
        player.nativeAudio = html.Contains("<audio ");
        player.FormBorderStyle = FormBorderStyle.None;
        player.BackColor = Color.FromArgb(9,14,32);
        player.TopLevel = false;
        SetParent(player.Handle, parent);
        player.timer.Tick += delegate {
            Rectangle bounds;
            if (player.stop || !GetClientRect(parent, out bounds)) player.Close();
            else if (player.Bounds != bounds) player.Bounds = bounds;
        };
        player.Resize += delegate {
            if (player.controller != null) player.controller.Bounds = player.ClientRectangle;
        };
        player.FormClosed += delegate {
            player.meter.Stop();
            player.ReleaseMeter();
            if (player.controller != null) player.controller.Close();
            Application.ExitThread();
        };
        player.timer.Start();
        player.Show();
        player.StartPlayer(html, args[1]);
        System.Threading.Tasks.Task.Run(delegate {
            string line;
            while ((line = Console.ReadLine()) != null) {
                if (player.IsDisposed) break;
                try { player.BeginInvoke(new Action<string>(player.Command), line); }
                catch (InvalidOperationException) { break; }
            }
            player.stop = true;
        });
        Application.Run();
        return Environment.ExitCode;
    }

    async void StartPlayer(string html, string profile) {
        try {
            var settings = new CoreWebView2EnvironmentOptions();
            settings.AdditionalBrowserArguments = "--autoplay-policy=no-user-gesture-required";
            var env = await CoreWebView2Environment.CreateAsync(null, profile, settings);
            if (stop) return;
            var options = env.CreateCoreWebView2ControllerOptions();
            options.IsInPrivateModeEnabled = true;
            controller = await env.CreateCoreWebView2ControllerAsync(Handle, options);
            controller.Bounds = ClientRectangle;
            var web = controller.CoreWebView2;
            web.Settings.AreDefaultContextMenusEnabled = false;
            web.Settings.AreDevToolsEnabled = false;
            web.NewWindowRequested += (s,e) => e.Handled = true;
            web.DownloadStarting += (s,e) => e.Cancel = true;
            web.PermissionRequested += (s,e) => e.State = CoreWebView2PermissionState.Deny;
            web.NavigationStarting += (s,e) => e.Cancel = e.Uri != Origin;
            web.AddWebResourceRequestedFilter(Origin, CoreWebView2WebResourceContext.Document);
            var args = Environment.GetCommandLineArgs();
            if (args.Length == 4)
                web.AddWebResourceRequestedFilter(Origin+"media", CoreWebView2WebResourceContext.All);
            web.WebResourceRequested += (s,e) => {
                if (args.Length == 4 && e.Request.Uri == Origin+"media") {
                    var path = args[3];
                    var type = Path.GetExtension(path).ToLowerInvariant().TrimStart('.');
                    if (type == "mp3") type = "mpeg";
                    if (type == "m4a") type = "mp4";
                    FileStream stream;
                    try { stream = File.OpenRead(path); }
                    catch (Exception ex) {
                        if (!(ex is IOException || ex is UnauthorizedAccessException)) throw;
                        e.Response = env.CreateWebResourceResponse(null, 404, "Audio unavailable", "");
                        return;
                    }
                    string headers = "Content-Type: audio/"+type+"\r\nAccept-Ranges: bytes\r\nCache-Control: no-store";
                    var range = e.Request.Headers.Contains("Range") ? e.Request.Headers.GetHeader("Range") : null;
                    long start = 0;
                    bool partial = range != null && range.StartsWith("bytes=") &&
                        long.TryParse(range.Substring(6).Split('-')[0], out start) &&
                        start >= 0 && start < stream.Length;
                    if (partial) {
                        stream.Position = start;
                        headers += String.Format("\r\nContent-Range: bytes {0}-{1}/{2}", start, stream.Length-1, stream.Length);
                    }
                    headers += "\r\nContent-Length: " + (stream.Length-stream.Position);
                    e.Response = env.CreateWebResourceResponse(stream, partial ? 206 : 200,
                        partial ? "Partial Content" : "OK", headers);
                }
                if (e.Request.Uri == Origin)
                    e.Response = env.CreateWebResourceResponse(new MemoryStream(Encoding.UTF8.GetBytes(html)),
                        200, "OK", "Content-Type: text/html; charset=utf-8\r\nCache-Control: no-store");
            };
            web.WebMessageReceived += (s,e) => {
                if (e.Source != Origin || !e.WebMessageAsJson.StartsWith("\"")) return;
                var message = e.TryGetWebMessageAsString();
                if ((message.StartsWith("fft:") || message.StartsWith("time:")) &&
                    message.Length < 1024 && !message.Contains("\n")) Console.WriteLine(message);
                if (e.Source == Origin && e.WebMessageAsJson == "\"ended\"") stop = true;
                if (e.Source == Origin && (e.WebMessageAsJson == "\"playing\"" ||
                    e.WebMessageAsJson == "\"paused\"" || e.WebMessageAsJson == "\"error\""))
                    Console.WriteLine(e.TryGetWebMessageAsString());
            };
            web.DOMContentLoaded += (s,e) => { loaded = true; Command(volume.ToString()); };
            web.Navigate(Origin);
            meter.Tick += delegate {
                Sample(env, web);
            };
            meter.Start();
        } catch (Exception error) {
            Console.Error.WriteLine(error.Message);
            Environment.ExitCode = 1;
            Close();
        }
    }
}
