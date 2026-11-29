"""Download engine: thin wrapper around yt-dlp (no GUI code here)."""
from __future__ import annotations

import os
import re
import shutil
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yt_dlp

# When packaged as TubeGrab.exe (PyInstaller), bundled files live in sys._MEIPASS
APP_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
BIN_DIR = APP_DIR / "bin"

QUALITY_CHOICES = ["Best", "2160p (4K)", "1440p", "1080p", "720p", "480p", "360p", "Audio only (MP3)"]


def ensure_ffmpeg() -> str | None:
    """Return a folder that contains ffmpeg.exe (copied from imageio-ffmpeg if needed)."""
    if shutil.which("ffmpeg"):
        return None  # already on PATH, yt-dlp finds it itself
    target = BIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not target.exists():
        try:
            import imageio_ffmpeg

            BIN_DIR.mkdir(exist_ok=True)
            shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), target)
        except Exception:
            return None
    return str(BIN_DIR)


def ensure_deno() -> None:
    """yt-dlp needs Deno for full YouTube support; add a winget install to PATH if it isn't there yet."""
    if shutil.which("deno"):
        return
    winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet"
    candidates = [winget / "Links" / "deno.exe", *winget.glob("Packages/DenoLand.Deno*/deno.exe"),
                  Path.home() / ".deno" / "bin" / "deno.exe"]
    for c in candidates:
        if c.exists():
            os.environ["PATH"] = str(c.parent) + os.pathsep + os.environ.get("PATH", "")
            return


FFMPEG_DIR = ensure_ffmpeg()
ensure_deno()


COOKIE_BROWSERS = ["None", "Firefox", "Edge", "Chrome", "Brave", "Opera"]
_cookie_browser: str | None = None


def set_cookie_browser(name: str | None) -> None:
    """Use the login cookies of a browser on this PC (for sites that need you signed in)."""
    global _cookie_browser
    _cookie_browser = None if not name or name == "None" else name.lower()


def _base_opts() -> dict:
    opts = {"quiet": True, "no_warnings": True, "noprogress": True}
    if FFMPEG_DIR:
        opts["ffmpeg_location"] = FFMPEG_DIR
    if _cookie_browser:
        opts["cookiesfrombrowser"] = (_cookie_browser,)
    return opts


def friendly_error(e: Exception) -> str:
    """Turn yt-dlp's technical errors into something a user can act on."""
    text = re.sub(r"^(ERROR: )?(\[[^\]]+\] )?", "", str(e).strip())
    low = text.lower()
    if "unsupported url" in low:
        return "No video found on this page (or this website isn't supported)."
    if "cookies" in low and "database" in low or "could not copy" in low or "decrypt" in low:
        return ("Couldn't read the browser's login cookies. Close that browser completely and try again, "
                "or choose Firefox under 'Login cookies'.")
    if any(k in low for k in ("timed out", "connection", "getaddrinfo", "network is unreachable", "temporary failure")):
        return "Network problem: couldn't reach the website. Check your internet connection and try again."
    if "not found" in low or "http error 404" in low:
        return "This video wasn't found. It may have been deleted, or the link is wrong."
    if re.search(r"\b(login|logged-in|log in|sign in|private|cookies|authentication|age[- ]restricted)\b", low):
        return text.splitlines()[0][:140] + "  →  Tip: sign in on that site in your browser, then pick it under 'Login cookies'."
    if "drm" in low:
        return "This video is DRM-protected (e.g. Netflix, Disney+) and can't be downloaded."
    first = text.splitlines()[0] if text else e.__class__.__name__
    return first[:200]


def safe_name(text: str) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text or "").strip(" .")
    return text[:150] or "Untitled"


# ---------------------------------------------------------------- info

@dataclass
class Entry:
    url: str
    title: str
    duration: float | None = None
    index: int = 0


@dataclass
class MediaInfo:
    kind: str  # "video" or "playlist"
    title: str
    uploader: str = ""
    thumbnail: str | None = None
    duration: float | None = None
    heights: list[int] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)
    url: str = ""
    site: str = ""


def _best_thumb(info: dict) -> str | None:
    if info.get("thumbnail"):
        return info["thumbnail"]
    thumbs = info.get("thumbnails") or []
    return thumbs[-1]["url"] if thumbs else None


def _site_name(info: dict) -> str:
    key = info.get("extractor_key") or info.get("ie_key") or ""
    if key.lower() in ("generic", "html5mediaembed", ""):
        return "Website"
    return re.sub(r"(Tab|Playlist|IE)$", "", key) or key


def fetch_info(url: str, _depth: int = 0) -> MediaInfo:
    """Inspect a URL from YouTube or any site yt-dlp supports (1000+), or a direct video file link.
    Playlists are read 'flat' so even 500-video lists load fast."""
    opts = _base_opts() | {"extract_flat": "in_playlist", "skip_download": True}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        raise RuntimeError(friendly_error(e)) from None

    if info.get("_type") == "playlist" or "entries" in info:
        is_youtube = "youtube" in (info.get("extractor_key") or "").lower()
        entries = []
        for i, e in enumerate(info.get("entries") or [], start=1):
            if not e:
                continue
            title = e.get("title") or ""
            if title in ("[Private video]", "[Deleted video]"):
                continue
            link = e.get("webpage_url") or e.get("url")
            if link and not link.startswith("http"):
                if not is_youtube:
                    continue
                link = f"https://www.youtube.com/watch?v={link}"
            if not link:
                continue
            entries.append(Entry(url=link, title=title or f"Video {i}", duration=e.get("duration"), index=i))
        # Many sites wrap a single video as a 1-item "playlist" (e.g. a post with one clip)
        if len(entries) == 1 and _depth == 0 and entries[0].url != url:
            return fetch_info(entries[0].url, _depth=1)
        if not entries:
            raise RuntimeError("No downloadable videos found on this page.")
        return MediaInfo(
            kind="playlist",
            title=info.get("title") or "Playlist",
            uploader=info.get("uploader") or info.get("channel") or "",
            thumbnail=_best_thumb(info) or _first_entry_thumb(info),
            entries=entries,
            url=url,
            site=_site_name(info),
        )

    heights = sorted(
        {f["height"] for f in info.get("formats") or [] if f.get("height") and f.get("vcodec") != "none"},
        reverse=True,
    )
    return MediaInfo(
        kind="video",
        title=info.get("title") or url,
        uploader=info.get("uploader") or info.get("channel") or "",
        thumbnail=_best_thumb(info),
        duration=info.get("duration"),
        heights=heights,
        url=info.get("webpage_url") or url,
        site=_site_name(info),
    )


def _first_entry_thumb(info: dict) -> str | None:
    for e in info.get("entries") or []:
        if e and (t := _best_thumb(e)):
            return t
    return None


# ---------------------------------------------------------------- download

class Cancelled(Exception):
    pass


class Paused(Exception):
    """Raised to stop a download early; the .part file is kept so it can resume later."""


@dataclass
class Job:
    url: str
    title: str
    quality: str
    out_dir: str
    filename_prefix: str = ""
    cancel_event: threading.Event = field(default_factory=threading.Event)
    pause_event: threading.Event = field(default_factory=threading.Event)


def build_opts(job: Job, hook: Callable[[dict], None], pp_hook: Callable[[dict], None]) -> dict:
    tmpl = os.path.join(job.out_dir, f"{job.filename_prefix}%(title)s.%(ext)s")
    opts = _base_opts() | {
        "outtmpl": tmpl,
        "noplaylist": True,
        "progress_hooks": [hook],
        "postprocessor_hooks": [pp_hook],
        "windowsfilenames": True,
        "continuedl": True,
        "retries": 10,
        "fragment_retries": 10,
        "concurrent_fragment_downloads": 4,
    }
    q = job.quality
    if q.startswith("Audio"):
        opts["format"] = "ba/b"
        opts["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"},
            {"key": "FFmpegMetadata"},
        ]
    else:
        opts["format"] = "bv*+ba/b"
        opts["merge_output_format"] = "mp4"
        sort = ["vcodec:h264", "acodec:aac"]  # prefer formats that play everywhere
        m = re.match(r"(\d+)p", q)
        if m:
            sort.insert(0, f"res:{m.group(1)}")  # best quality <= chosen height
        else:
            sort = ["res", "fps"] + sort
        opts["format_sort"] = sort
    return opts


def run_job(job: Job, on_progress: Callable[[dict], None]) -> str:
    """Blocking download. on_progress receives dicts: {status, percent, speed, eta, text}."""
    final_path = {"path": None}

    def hook(d: dict):
        if job.cancel_event.is_set():
            raise Cancelled()
        if job.pause_event.is_set():
            raise Paused()  # yt-dlp keeps the .part file; "continuedl" resumes from it
        st = d.get("status")
        if st == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            pct = (done / total * 100) if total else 0
            on_progress({
                "status": "downloading",
                "percent": pct,
                "speed": d.get("speed"),
                "eta": d.get("eta"),
                "done": done,
                "total": total,
            })
        elif st == "finished":
            final_path["path"] = d.get("filename")
            on_progress({"status": "processing", "percent": 100})

    def pp_hook(d: dict):
        if d.get("status") == "finished":
            fp = (d.get("info_dict") or {}).get("filepath")
            if fp:
                final_path["path"] = fp
        on_progress({"status": "processing", "percent": 100})

    with yt_dlp.YoutubeDL(build_opts(job, hook, pp_hook)) as ydl:
        ydl.download([job.url])
    return final_path["path"] or job.out_dir


def fmt_bytes(n: float | None) -> str:
    if not n:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def fmt_time(sec: float | None) -> str:
    if sec is None:
        return "--:--"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
