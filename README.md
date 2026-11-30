<p align="center">
  <img src="assets/mownload.png" width="120" alt="Mownload icon">
</p>

<h1 align="center">Mownload</h1>

<p align="center">
  <b>Download videos and whole playlists from YouTube and 1000+ websites with one click.</b><br>
  Free Windows desktop app with pause/resume, a smart download queue and MP3 export.
</p>

<p align="center">
  <a href="https://github.com/Hegazymohammed/Mownload/releases/latest"><img alt="Download" src="https://img.shields.io/github/v/release/Hegazymohammed/Mownload?label=download&style=for-the-badge&color=e5383b"></a>
  <img alt="Windows" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <a href="https://github.com/Hegazymohammed/Mownload/stargazers"><img alt="Stars" src="https://img.shields.io/github/stars/Hegazymohammed/Mownload?style=for-the-badge&color=f4a261"></a>
</p>

<p align="center">
  <a href="https://github.com/Hegazymohammed/Mownload/releases/latest"><b>⬇ Download for Windows</b></a>
  &nbsp;·&nbsp; <a href="https://github.com/Hegazymohammed/Mownload-Android/releases/latest"><b>📱 Android app</b></a>
  &nbsp;·&nbsp; <a href="#features">Features</a>
  &nbsp;·&nbsp; <a href="#how-to-use">How to use</a>
  &nbsp;·&nbsp; <a href="#run-from-source">Run from source</a>
</p>

<p align="center">
  <img src="assets/screenshots/demo.gif" width="860" alt="Mownload downloading a playlist, 2 videos at a time">
</p>

---

## Features

| | |
|---|---|
| 🎬 **1000+ websites** | YouTube, Facebook, Instagram, TikTok, X/Twitter, Vimeo, Reddit, TED, SoundCloud, Dailymotion and [many more](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md), plus direct `.mp4` links |
| 📺 **Pick the quality** | Best, 4K, 1440p, 1080p, 720p, 480p, 360p, or **MP3 audio**. Saves MP4 files that play everywhere |
| 📃 **Whole playlists** | Tick the videos you want. They're saved in order (`01 - …`, `02 - …`) in a folder named after the playlist |
| 🚦 **Smart queue** | Downloads run **2 at a time** (choose 1–5) in playlist order, and the rest wait their turn |
| ⏯️ **Pause & resume** | Pause one download or all of them, and continue exactly where it stopped |
| 💾 **Never lose progress** | Close the app in the middle of a download: next time it continues automatically |
| 📁 **Choose where to save** | Pick a folder for each download, or set a default |
| 🔐 **Sign-in sites** | Uses your browser's login cookies for videos that need an account |

<p align="center">
  <img src="assets/screenshots/playlist.png" width="49%" alt="Playlist with video selection and download queue">
  <img src="assets/screenshots/video.png" width="49%" alt="Single video with quality choice">
</p>

## Download & install

1. Go to **[Releases](https://github.com/Hegazymohammed/Mownload/releases/latest)** and download `Mownload-…-windows.zip`.
2. Right-click the zip, choose **Extract All…**, and keep the `Mownload` folder together.
3. Double-click **`Mownload.exe`**. You don't need Python, and ffmpeg is included.

> **"Windows protected your PC"?** The app is new and not code-signed yet. Click **More info → Run anyway**.

**Recommended:** install [Deno](https://deno.com) so Mownload can get every YouTube quality:
```bash
winget install DenoLand.Deno
```

## How to use

1. Copy a video or playlist link, then click **Paste**, or paste it into the box and press **Enter**.
2. Choose a **Quality**, and check the **Save in** folder.
3. For a playlist, tick the videos you want.
4. Click **Download**. Use **⏸ Pause**, **Cancel** and **Show** for each download, or **Pause all / Resume all**.

Files are saved to `Downloads\Mownload` by default.

## Run from source

```bash
git clone https://github.com/Hegazymohammed/Mownload.git
cd Mownload
python -m pip install -r requirements.txt
python app.py
```
On Windows you can also double-click **`Mownload.bat`**.

### Build the .exe
```bash
python -m pip install -r requirements.txt pyinstaller
build.bat
```
The app is written to `dist\Mownload\Mownload.exe`.

## Project structure

| File | Purpose |
|---|---|
| `app.py` | The window: link box, quality, playlist list, download queue, settings |
| `engine.py` | Download engine: a wrapper around [yt-dlp](https://github.com/yt-dlp/yt-dlp) (link info, formats, pause/cancel, ffmpeg) |
| `make_icon.py` | Draws the app icon |
| `build.bat` | Builds `Mownload.exe` with PyInstaller |
| `Mownload.bat` | Starts the app from source without a console window |

Settings and the download list are saved in `%APPDATA%\Mownload\`.

## Troubleshooting

- **YouTube downloads stop working.** YouTube changes often. Download the newest release, or run `python -m pip install -U "yt-dlp[default]"` if you run from source.
- **"Sign in" or private-video errors.** Sign in to the site in your browser, then pick that browser under **Login cookies** (Firefox works best; close Chrome or Edge first).
- **Netflix, Disney+, Prime Video, Spotify** are DRM-protected and can't be downloaded.

## Built with

[yt-dlp](https://github.com/yt-dlp/yt-dlp) · [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) · [FFmpeg](https://ffmpeg.org) · [PyInstaller](https://pyinstaller.org)

## Legal

Mownload is for personal and educational use. Only download videos you own or have permission to download,
for example your own uploads or Creative Commons content. Respect each website's terms of service and copyright law.

<sub>Screenshot video: <i>Big Buck Bunny</i> © Blender Foundation, CC BY 3.0.</sub>
