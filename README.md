<p align="center">
  <img src="assets/tubegrab.png" width="128" alt="TubeGrab icon">
</p>

<h1 align="center">TubeGrab</h1>

<p align="center">
  A free Windows desktop app for downloading videos and playlists from YouTube and 1000+ other websites.<br>
  Built with Python, <a href="https://github.com/TomSchimansky/CustomTkinter">CustomTkinter</a> and
  <a href="https://github.com/yt-dlp/yt-dlp">yt-dlp</a>.
</p>

---

## Features

- **Paste a link and download.** Works with a single video or a whole playlist, from YouTube, Facebook, Instagram, TikTok, X/Twitter, Vimeo, Dailymotion, Reddit, TED, SoundCloud and [many more](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md), plus direct `.mp4` links.
- **Choose the quality.** Best, 4K, 1440p, 1080p, 720p, 480p, 360p, or **Audio only (MP3)**. Videos are saved as MP4 files that play everywhere.
- **Playlists.** Tick the videos you want. They download in order, **2 at a time** (you can choose 1–5), into a folder named after the playlist, as `01 - title.mp4`, `02 - title.mp4` and so on.
- **Pause / Resume.** Pause one download or all of them. A resumed download continues where it stopped.
- **Remembers your downloads.** Close the app in the middle of a download, and when you open it again it continues where it stopped.
- **Choose where to save.** Pick a folder for each download, or keep the default.
- **Login cookies.** Downloads from sites that need you signed in (Instagram, private videos and so on), using your browser's login.
- **Live progress.** Shows the speed and time left, with buttons to cancel or show the file.

## Download & run (Windows)

### Option 1: download the ready-made app (easiest)
1. Go to **[Releases](https://github.com/Hegazymohammed/TubeGrab/releases/latest)** and download
   **`TubeGrab-v1.0.0-windows.zip`**.
2. Right-click it, choose **Extract All…**, and keep the `TubeGrab` folder together.
3. Double-click **`TubeGrab.exe`**. You don't need Python.

If Windows shows "Windows protected your PC", click **More info → Run anyway**. The app is not code-signed.

### Option 2: run from source
```bash
git clone https://github.com/Hegazymohammed/TubeGrab.git
cd TubeGrab
python -m pip install -r requirements.txt
python app.py
```
On Windows you can also double-click **`TubeGrab.bat`**.

### Recommended: install Deno
yt-dlp uses [Deno](https://deno.com) to get every YouTube quality. Without it, some formats may be missing.
```bash
winget install DenoLand.Deno
```

## How to use

1. Copy a video or playlist link, then click **Paste** in TubeGrab, or paste it into the box and press Enter.
2. Choose a **Quality**, and check the **Save in** folder.
3. For a playlist, tick the videos you want.
4. Click **Download**. Use **⏸ Pause**, **Cancel** and **Show** for each download, or **Pause all / Resume all**.

Files are saved to `Downloads\TubeGrab` by default.

## Build the .exe

```bash
python -m pip install -r requirements.txt pyinstaller
build.bat
```
The app is written to `dist\TubeGrab\TubeGrab.exe`. Copy the whole `dist\TubeGrab` folder to move it to another PC.

## Project structure

| File | Purpose |
|---|---|
| `app.py` | The window: link box, quality, playlist list, download queue, settings |
| `engine.py` | Download engine: a wrapper around yt-dlp (link info, format choice, pause/cancel, ffmpeg setup) |
| `make_icon.py` | Draws the app icon (`assets/tubegrab.ico`) |
| `build.bat` | Builds `TubeGrab.exe` with PyInstaller |
| `TubeGrab.bat` | Starts the app from source without a console window |

Your settings and download list are saved in `%APPDATA%\TubeGrab\`.

## Troubleshooting

- **YouTube downloads stop working.** YouTube changes often. Update the engine with `python -m pip install -U "yt-dlp[default]"`, then rebuild the .exe if you use it.
- **"Sign in" or private-video errors.** Sign in to the site in your browser, then choose that browser under **Login cookies**. Firefox works best. With Chrome or Edge, close the browser first.
- **Netflix, Disney+, Prime Video, Spotify** are DRM-protected and can't be downloaded.

## Legal

Only download videos you own or have permission to download, for example under a Creative Commons licence.
Respect each website's terms of service and copyright law. This project is for personal and educational use.
