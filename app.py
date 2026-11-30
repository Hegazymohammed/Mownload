"""Mownload - desktop video downloader: YouTube + 1000s of other websites, videos & playlists."""
from __future__ import annotations

import io
import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

import engine
from engine import QUALITY_CHOICES, Job, MediaInfo, fmt_bytes, fmt_time

APP_NAME = "Mownload"
SETTINGS_FILE = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME / "settings.json"
QUEUE_FILE = SETTINGS_FILE.parent / "downloads.json"  # download list, restored on next start
DEFAULT_DIR = str(Path.home() / "Downloads" / APP_NAME)
DEFAULT_AT_ONCE = 2  # how many videos download at the same time (changeable in the window)


def _migrate_old_name() -> None:
    """The app used to be called TubeGrab: carry its settings and download list over once."""
    old = SETTINGS_FILE.parent.parent / "TubeGrab"
    if old.is_dir() and not SETTINGS_FILE.parent.exists():
        try:
            import shutil
            shutil.copytree(old, SETTINGS_FILE.parent)
        except Exception:
            pass


_migrate_old_name()

ACCENT = "#e5383b"
ACCENT_HOVER = "#ba181b"


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text("utf-8"))
    except Exception:
        return {}


def save_settings(data: dict) -> None:
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(data, indent=2), "utf-8")
    except Exception:
        pass


def open_path(path: str) -> None:
    if sys.platform == "win32":
        if os.path.isfile(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", path if os.path.isdir(path) else os.path.dirname(path)])


# ====================================================================== widgets

class DownloadRow(ctk.CTkFrame):
    """One line in the Downloads list: title, progress bar, status, actions."""

    def __init__(self, master, job: Job, on_remove, on_resume):
        super().__init__(master, corner_radius=10)
        self.job = job
        self.result_path: str | None = None
        self.state = "queued"
        self._on_remove = on_remove
        self._on_resume = on_resume
        self.running = False  # True while a worker thread is downloading this row
        self.user_paused = False  # paused by the user (vs. stopped because the app closed)
        self.seq = 0

        self.grid_columnconfigure(0, weight=1)
        self.title_lbl = ctk.CTkLabel(self, text=job.title, anchor="w", font=ctk.CTkFont(size=13, weight="bold"))
        self.title_lbl.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 0))
        self.quality_lbl = ctk.CTkLabel(self, text=job.quality, text_color="gray", anchor="e")
        self.quality_lbl.grid(row=0, column=1, padx=12, pady=(8, 0))

        self.bar = ctk.CTkProgressBar(self, progress_color=ACCENT)
        self.bar.set(0)
        self.bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=6)

        self.status_lbl = ctk.CTkLabel(self, text="Waiting in queue…", anchor="w", text_color="gray")
        self.status_lbl.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 8))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=2, column=1, padx=8, pady=(0, 8), sticky="e")
        self.pause_btn = ctk.CTkButton(btns, text="⏸ Pause", width=80, height=26, fg_color="gray30",
                                       hover_color="gray25", command=self.toggle_pause)
        self.pause_btn.pack(side="left", padx=2)
        self.action_btn = ctk.CTkButton(btns, text="Cancel", width=70, height=26, fg_color="gray30",
                                        hover_color="gray25", command=self._action)
        self.action_btn.pack(side="left", padx=2)

    # --- pause / resume
    def toggle_pause(self):
        if self.state == "paused":
            self.resume()
        else:
            self.pause()

    def pause(self):
        if self.state not in ("queued", "downloading"):
            return
        self.job.pause_event.set()
        self.user_paused = True  # remembered across restarts (stays paused next time)
        if not self.running:  # still waiting its turn: nothing to stop
            self.mark_paused()
            return
        self.status_lbl.configure(text="Pausing…", text_color="gray")
        self.pause_btn.configure(state="disabled")

    def resume(self):
        if self.state != "paused":
            return
        self.job.pause_event.clear()
        self.user_paused = False
        self.state = "queued"
        self.status_lbl.configure(text="Resuming…", text_color="gray")
        self.pause_btn.configure(text="⏸ Pause", fg_color="gray30", hover_color="gray25")
        self._on_resume(self)

    def mark_paused(self):
        self.state = "paused"
        pct = self.bar.get() * 100
        self.status_lbl.configure(text=f"⏸ Paused at {pct:.1f}%  –  press Resume to continue", text_color="#e9c46a")
        self.pause_btn.configure(state="normal", text="▶ Resume", fg_color=ACCENT, hover_color=ACCENT_HOVER)

    def _action(self):
        if self.state in ("queued", "downloading", "processing", "paused"):
            self.job.cancel_event.set()
            if not self.running:  # paused or still waiting: no worker to stop
                self.finish(False, "Cancelled")
            else:
                self.status_lbl.configure(text="Cancelling…")
        elif self.state == "done" and self.result_path:
            open_path(self.result_path)
        else:
            self._on_remove(self)

    def update_progress(self, d: dict):
        if self.job.pause_event.is_set() or self.job.cancel_event.is_set():
            return  # don't overwrite "Pausing…"/"Cancelling…" with stale progress
        st = d["status"]
        self.state = st
        # merging/converting can't be paused, so lock the button while it runs
        self.pause_btn.configure(state="disabled" if st == "processing" else "normal")
        if st == "downloading":
            self.bar.set(d["percent"] / 100)
            speed = fmt_bytes(d.get("speed")) + "/s" if d.get("speed") else "…"
            self.status_lbl.configure(
                text=f"{d['percent']:.1f}%  •  {fmt_bytes(d.get('done'))} / {fmt_bytes(d.get('total'))}"
                     f"  •  {speed}  •  ETA {fmt_time(d.get('eta'))}",
                text_color="gray")
        elif st == "processing":
            self.bar.set(1)
            self.status_lbl.configure(text="Processing (merging / converting)…")

    def finish(self, ok: bool, msg: str, path: str | None = None):
        self.result_path = path
        self.pause_btn.pack_forget()
        if ok:
            self.state = "done"
            self.bar.set(1)
            self.bar.configure(progress_color="#2a9d8f")
            self.status_lbl.configure(text="✔ Completed", text_color="#2a9d8f")
            self.action_btn.configure(text="Show", fg_color=ACCENT, hover_color=ACCENT_HOVER)
        else:
            self.state = "failed"
            self.status_lbl.configure(text=msg, text_color="#e07a5f")
            self.action_btn.configure(text="Remove")


# ====================================================================== main window

class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        self.title(f"{APP_NAME} – Video Downloader")
        self.geometry("980x720")
        self.minsize(820, 600)
        try:  # window + taskbar icon
            self.iconbitmap(str(engine.APP_DIR / "assets" / "mownload.ico"))
        except Exception:
            pass

        self.settings = load_settings()
        self.ui_queue: queue.Queue = queue.Queue()
        # ordered download queue: rows wait in `pending` until one of the `at_once` slots is free
        self.pending: deque = deque()
        self.active: set = set()
        self._seq = 0
        self.closing = False
        self.info: MediaInfo | None = None
        self.entry_vars: list[tuple[ctk.BooleanVar, engine.Entry]] = []
        self.rows: list[DownloadRow] = []
        self._thumb_img = None

        self._build_ui()
        self._restore_session()
        self.after(100, self._drain_queue)
        self.after(3000, self._autosave)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------ remember downloads between runs
    def _save_session(self):
        items = []
        for r in self.rows:  # display order
            if not r.winfo_exists():
                continue
            if r.state == "done":
                status = "done"
            elif r.state == "failed":
                status = "failed"
            elif r.state == "paused" and r.user_paused:
                status = "paused"
            else:  # queued / downloading / processing / stopped by closing the app
                status = "resume"
            j = r.job
            items.append({"url": j.url, "title": j.title, "quality": j.quality, "out_dir": j.out_dir,
                          "prefix": j.filename_prefix, "status": status, "seq": r.seq,
                          "percent": round(r.bar.get() * 100, 1), "path": r.result_path,
                          "message": r.status_lbl.cget("text") if status == "failed" else ""})
        try:
            QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = QUEUE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"last_url": self.url_entry.get().strip(), "downloads": items[:300]},
                                      indent=1), "utf-8")
            os.replace(tmp, QUEUE_FILE)  # atomic: never leaves a half-written file
        except Exception:
            pass

    def _autosave(self):
        self._save_session()
        self.after(3000, self._autosave)

    def _restore_session(self):
        try:
            data = json.loads(QUEUE_FILE.read_text("utf-8"))
        except Exception:
            return
        if data.get("last_url"):
            self.url_entry.insert(0, data["last_url"])
        items = data.get("downloads") or []
        if not items:
            return
        self.empty_lbl.grid_forget()
        to_resume = []
        for it in items:
            job = Job(url=it["url"], title=it["title"], quality=it["quality"], out_dir=it["out_dir"],
                      filename_prefix=it.get("prefix", ""))
            row = DownloadRow(self.dl_list, job, on_remove=self._remove_row, on_resume=self._submit)
            row.seq = it.get("seq", 0)
            self._seq = max(self._seq, row.seq)
            row.bar.set((it.get("percent") or 0) / 100)
            st = it.get("status")
            if st == "done":
                row.finish(True, "", it.get("path"))
            elif st == "failed":
                row.finish(False, it.get("message") or "Failed")
            elif st == "paused":
                row.job.pause_event.set()
                row.user_paused = True
                row.mark_paused()
            else:
                row.status_lbl.configure(text=f"Continuing from last time ({it.get('percent', 0):.0f}%)…")
                to_resume.append(row)
            self.rows.append(row)
        self._regrid_rows()
        for row in sorted(to_resume, key=lambda r: r.seq):  # original order
            self._submit(row)

    # ------------------------------------------------------------ layout
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # header / URL bar
        top = ctk.CTkFrame(self, corner_radius=0)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(top, text="▶ " + APP_NAME, font=ctk.CTkFont(size=22, weight="bold"),
                     text_color=ACCENT).grid(row=0, column=0, padx=(18, 12), pady=14)
        self.url_entry = ctk.CTkEntry(top, placeholder_text="Paste a video or playlist link from YouTube or any website…", height=38)
        self.url_entry.grid(row=0, column=1, sticky="ew", pady=14)
        self.url_entry.bind("<Return>", lambda _e: self.fetch())
        ctk.CTkButton(top, text="Paste", width=70, height=38, fg_color="gray30", hover_color="gray25",
                      command=self._paste).grid(row=0, column=2, padx=(8, 0))
        self.fetch_btn = ctk.CTkButton(top, text="Search", width=100, height=38, fg_color=ACCENT,
                                       hover_color=ACCENT_HOVER, command=self.fetch)
        self.fetch_btn.grid(row=0, column=3, padx=(8, 18))

        # info / options panel
        self.info_frame = ctk.CTkFrame(self)
        self.info_frame.grid(row=1, column=0, sticky="ew", padx=16, pady=(12, 6))
        self.info_frame.grid_columnconfigure(1, weight=1)
        self._show_placeholder()

        # downloads list
        dl_box = ctk.CTkFrame(self, fg_color="transparent")
        dl_box.grid(row=2, column=0, sticky="nsew", padx=16, pady=(6, 0))
        dl_box.grid_columnconfigure(0, weight=1)
        dl_box.grid_rowconfigure(1, weight=1)
        head = ctk.CTkFrame(dl_box, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(head, text="Downloads", font=ctk.CTkFont(size=16, weight="bold")).pack(side="left")
        ctk.CTkButton(head, text="Clear finished", width=110, height=26, fg_color="gray30",
                      hover_color="gray25", command=self._clear_finished).pack(side="right")
        self.queue_lbl = ctk.CTkLabel(head, text="", text_color="gray")
        self.queue_lbl.pack(side="left", padx=12)
        self.at_once_var = ctk.StringVar(value=str(self.settings.get("at_once", DEFAULT_AT_ONCE)))
        ctk.CTkOptionMenu(head, values=["1", "2", "3", "4", "5"], variable=self.at_once_var, width=60, height=26,
                          fg_color="gray30", button_color="gray25",
                          command=self._set_at_once).pack(side="right", padx=(0, 14))
        ctk.CTkLabel(head, text="Downloads at once:").pack(side="right", padx=6)
        ctk.CTkButton(head, text="▶ Resume all", width=100, height=26, fg_color="gray30",
                      hover_color="gray25", command=self._resume_all).pack(side="right", padx=6)
        ctk.CTkButton(head, text="⏸ Pause all", width=100, height=26, fg_color="gray30",
                      hover_color="gray25", command=self._pause_all).pack(side="right")
        self.dl_list = ctk.CTkScrollableFrame(dl_box)
        self.dl_list.grid(row=1, column=0, sticky="nsew", pady=6)
        self.dl_list.grid_columnconfigure(0, weight=1)
        self.empty_lbl = ctk.CTkLabel(self.dl_list, text="No downloads yet.", text_color="gray")
        self.empty_lbl.grid(row=0, column=0, pady=30)

        # footer: save folder
        foot = ctk.CTkFrame(self, corner_radius=0)
        foot.grid(row=3, column=0, sticky="ew")
        foot.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(foot, text="Default folder:").grid(row=0, column=0, padx=(18, 8), pady=10)
        self.folder_var = ctk.StringVar(value=self.settings.get("folder", DEFAULT_DIR))
        ctk.CTkEntry(foot, textvariable=self.folder_var).grid(row=0, column=1, sticky="ew", pady=10)
        ctk.CTkButton(foot, text="Browse…", width=90, fg_color="gray30", hover_color="gray25",
                      command=self._browse).grid(row=0, column=2, padx=8)
        ctk.CTkButton(foot, text="Open folder", width=100, fg_color="gray30", hover_color="gray25",
                      command=self._open_folder).grid(row=0, column=3, padx=(0, 12))

        # some sites (Instagram, Facebook, private videos…) need you to be signed in
        ctk.CTkLabel(foot, text="Login cookies:").grid(row=0, column=4, padx=(6, 6))
        self.cookie_var = ctk.StringVar(value=self.settings.get("cookies", "None"))
        engine.set_cookie_browser(self.cookie_var.get())
        ctk.CTkOptionMenu(foot, values=engine.COOKIE_BROWSERS, variable=self.cookie_var, width=100,
                          fg_color="gray30", button_color="gray25",
                          command=self._set_cookies).grid(row=0, column=5, padx=(0, 18))

    def _set_cookies(self, value: str):
        engine.set_cookie_browser(value)
        self._persist(cookies=value)

    def _clear_info(self):
        for w in self.info_frame.winfo_children():
            w.destroy()

    def _show_placeholder(self, text="Paste a link above and press Search.\n"
                                     "Works with YouTube, Facebook, Instagram, TikTok, X/Twitter, Vimeo, "
                                     "Dailymotion, Reddit, SoundCloud and 1000+ other sites, plus direct video links."):
        self._clear_info()
        ctk.CTkLabel(self.info_frame, text=text, text_color="gray", height=120).grid(
            row=0, column=0, columnspan=3, padx=20, pady=10, sticky="ew")
        self.info_frame.grid_columnconfigure(0, weight=1)

    # ------------------------------------------------------------ actions
    def _paste(self):
        try:
            text = self.clipboard_get().strip()
        except Exception:
            return
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, text)
        self.fetch()

    def _browse(self):
        d = filedialog.askdirectory(initialdir=self.folder_var.get() or DEFAULT_DIR)
        if d:
            self.folder_var.set(os.path.normpath(d))
            if self.info is not None and hasattr(self, "dest_var"):
                self.dest_var.set(self.folder_var.get())  # keep the open panel in sync
            self._persist()

    def _open_folder(self):
        d = self.folder_var.get()
        os.makedirs(d, exist_ok=True)
        open_path(d)

    def _persist(self, **extra):
        self.settings.update({"folder": self.folder_var.get()}, **extra)
        save_settings(self.settings)

    def fetch(self):
        url = self.url_entry.get().strip()
        if not url:
            return
        if not url.startswith("http"):
            url = "https://" + url
        self.fetch_btn.configure(state="disabled", text="Loading…")
        self._show_placeholder("Reading link… (big playlists can take a few seconds)")

        def work():
            try:
                info = engine.fetch_info(url)
                thumb = None
                if info.thumbnail:
                    try:
                        req = urllib.request.Request(info.thumbnail, headers={"User-Agent": "Mozilla/5.0"})
                        data = urllib.request.urlopen(req, timeout=10).read()
                        thumb = Image.open(io.BytesIO(data))
                        thumb.load()
                    except Exception:
                        thumb = None
                self.ui_queue.put(("info", info, thumb))
            except Exception as e:
                self.ui_queue.put(("info_error", _clean_error(e)))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ info panel
    def _render_info(self, info: MediaInfo, thumb):
        self.info = info
        self._clear_info()
        f = self.info_frame
        f.grid_columnconfigure(0, weight=0)
        f.grid_columnconfigure(1, weight=1)

        if thumb is not None:
            w, h = 240, 135
            self._thumb_img = ctk.CTkImage(light_image=thumb, dark_image=thumb, size=(w, h))
            ctk.CTkLabel(f, image=self._thumb_img, text="").grid(row=0, column=0, rowspan=4, padx=14, pady=14,
                                                                  sticky="n")
        title = info.title if len(info.title) < 90 else info.title[:87] + "…"
        ctk.CTkLabel(f, text=title, font=ctk.CTkFont(size=16, weight="bold"), anchor="w", justify="left",
                     wraplength=560).grid(row=0, column=1, sticky="ew", padx=6, pady=(14, 2))
        site = f"🌐 {info.site} • " if info.site else ""
        if info.kind == "playlist":
            meta = site + f"Playlist • {len(info.entries)} videos" + (f" • {info.uploader}" if info.uploader else "")
        else:
            meta = site + (info.uploader + " • " if info.uploader else "") + fmt_time(info.duration)
        ctk.CTkLabel(f, text=meta, text_color="gray", anchor="w").grid(row=1, column=1, sticky="ew", padx=6)

        # quality chooser
        opts = ctk.CTkFrame(f, fg_color="transparent")
        opts.grid(row=2, column=1, sticky="ew", padx=6, pady=8)
        ctk.CTkLabel(opts, text="Quality:").pack(side="left", padx=(0, 8))
        choices = self._quality_choices(info)
        saved = self.settings.get("quality")
        self.quality_var = ctk.StringVar(value=saved if saved in choices else choices[0])
        ctk.CTkOptionMenu(opts, values=choices, variable=self.quality_var, width=170,
                          fg_color="gray30", button_color="gray25").pack(side="left")
        btn_text = "Download" if info.kind == "video" else "Download selected"
        ctk.CTkButton(opts, text="⬇ " + btn_text, fg_color=ACCENT, hover_color=ACCENT_HOVER, height=34,
                      command=self.start_download).pack(side="left", padx=12)

        self._render_destination(info)
        if info.kind == "playlist":
            self._render_playlist(info)

    def _render_destination(self, info: MediaInfo):
        """'Save in' chooser for this download (+ playlist sub-folder option)."""
        loc = ctk.CTkFrame(self.info_frame, fg_color="transparent")
        loc.grid(row=3, column=1, sticky="ew", padx=6, pady=(0, 10))
        loc.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(loc, text="Save in:").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.dest_var = ctk.StringVar(value=self.folder_var.get() or DEFAULT_DIR)
        ctk.CTkEntry(loc, textvariable=self.dest_var).grid(row=0, column=1, sticky="ew")
        ctk.CTkButton(loc, text="Change…", width=80, fg_color="gray30", hover_color="gray25",
                      command=self._choose_dest).grid(row=0, column=2, padx=(8, 0))

        self.plname_entry = None
        self.mkdir_var = ctk.BooleanVar(value=self.settings.get("playlist_folder", True))
        self.plname_var = ctk.StringVar(value=engine.safe_name(info.title))
        if info.kind == "playlist":
            sub = ctk.CTkFrame(loc, fg_color="transparent")
            sub.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 0))
            sub.grid_columnconfigure(1, weight=1)
            ctk.CTkCheckBox(sub, text="Create a folder named:", variable=self.mkdir_var, fg_color=ACCENT,
                            hover_color=ACCENT_HOVER, command=self._update_dest_preview).grid(row=0, column=0)
            self.plname_entry = ctk.CTkEntry(sub, textvariable=self.plname_var)
            self.plname_entry.grid(row=0, column=1, sticky="ew", padx=(8, 0))

        self.dest_preview = ctk.CTkLabel(loc, text="", text_color="gray", anchor="w")
        self.dest_preview.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        for var in (self.dest_var, self.plname_var):
            var.trace_add("write", lambda *_: self._update_dest_preview())
        self._update_dest_preview()

    def _choose_dest(self):
        d = filedialog.askdirectory(initialdir=self.dest_var.get() or DEFAULT_DIR, title="Save downloads in…")
        if d:
            self.dest_var.set(os.path.normpath(d))

    def _final_dest(self) -> str:
        base = self.dest_var.get().strip() or DEFAULT_DIR
        if self.info and self.info.kind == "playlist" and self.mkdir_var.get():
            name = engine.safe_name(self.plname_var.get().strip() or self.info.title)
            return os.path.join(base, name)
        return base

    def _update_dest_preview(self):
        if self.plname_entry is not None:
            self.plname_entry.configure(state="normal" if self.mkdir_var.get() else "disabled")
        self.dest_preview.configure(text="📁 Files go to:  " + os.path.normpath(self._final_dest()))

    def _quality_choices(self, info: MediaInfo) -> list[str]:
        return quality_choices(info)

    def _render_playlist(self, info: MediaInfo):
        f = self.info_frame
        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.grid(row=4, column=0, columnspan=2, sticky="ew", padx=14)
        self.count_lbl = ctk.CTkLabel(bar, text="", text_color="gray")
        self.count_lbl.pack(side="left")
        ctk.CTkButton(bar, text="Select none", width=90, height=24, fg_color="gray30", hover_color="gray25",
                      command=lambda: self._select_all(False)).pack(side="right", padx=2)
        ctk.CTkButton(bar, text="Select all", width=90, height=24, fg_color="gray30", hover_color="gray25",
                      command=lambda: self._select_all(True)).pack(side="right", padx=2)

        lst = ctk.CTkScrollableFrame(f, height=170)
        lst.grid(row=5, column=0, columnspan=2, sticky="ew", padx=14, pady=(4, 14))
        lst.grid_columnconfigure(0, weight=1)
        self.entry_vars = []
        for i, e in enumerate(info.entries):
            var = ctk.BooleanVar(value=True)
            row = ctk.CTkFrame(lst, fg_color="transparent")
            row.grid(row=i, column=0, sticky="ew")
            row.grid_columnconfigure(0, weight=1)
            ctk.CTkCheckBox(row, text=f"{e.index:>3}.  {e.title}", variable=var, fg_color=ACCENT,
                            hover_color=ACCENT_HOVER, command=self._update_count).grid(row=0, column=0, sticky="w",
                                                                                      pady=1)
            ctk.CTkLabel(row, text=fmt_time(e.duration) if e.duration else "", text_color="gray").grid(
                row=0, column=1, padx=8)
            self.entry_vars.append((var, e))
        self._update_count()

    def _select_all(self, value: bool):
        for var, _ in self.entry_vars:
            var.set(value)
        self._update_count()

    def _update_count(self):
        n = sum(v.get() for v, _ in self.entry_vars)
        self.count_lbl.configure(text=f"{n} of {len(self.entry_vars)} selected")

    # ------------------------------------------------------------ downloading
    def start_download(self):
        if not self.info:
            return
        quality = self.quality_var.get()
        info = self.info
        chosen = [e for v, e in self.entry_vars if v.get()] if info.kind == "playlist" else []
        if info.kind == "playlist" and not chosen:
            messagebox.showinfo(APP_NAME, "Select at least one video.")
            return
        folder = self._final_dest()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            messagebox.showerror(APP_NAME, f"Can't use this folder:\n{e}")
            return
        # remember the chosen place as the default for next time
        self.folder_var.set(self.dest_var.get().strip() or DEFAULT_DIR)
        self._persist(quality=quality, playlist_folder=self.mkdir_var.get())

        if info.kind == "video":
            self._enqueue([Job(url=info.url, title=info.title, quality=quality, out_dir=folder)])
        else:
            width = max(2, len(str(len(info.entries))))
            self._enqueue([Job(url=e.url, title=e.title, quality=quality, out_dir=folder,
                               filename_prefix=f"{e.index:0{width}d} - ") for e in chosen])

    def _enqueue(self, jobs: list[Job]):
        """Add downloads; newest batch shows on top, but keeps its own order (playlist 1, 2, 3…)."""
        self.empty_lbl.grid_forget()
        new_rows = [DownloadRow(self.dl_list, j, on_remove=self._remove_row, on_resume=self._submit) for j in jobs]
        for r in new_rows:
            self._seq += 1
            r.seq = self._seq
        self.rows[0:0] = new_rows
        self._regrid_rows()
        for row in new_rows:
            self._submit(row)

    def _submit(self, row: DownloadRow):
        """Put a row (new, or resumed after a pause) at the back of the queue."""
        if row not in self.pending and not row.running:
            self.pending.append(row)
        self._pump()

    def _set_at_once(self, value: str):
        self._persist(at_once=int(value))
        self._pump()  # raising the limit starts more right away; lowering it lets running ones finish

    def _at_once(self) -> int:
        try:
            return max(1, int(self.at_once_var.get()))
        except (ValueError, AttributeError):
            return DEFAULT_AT_ONCE

    def _pump(self):
        """Start waiting downloads, in order, while fewer than `at_once` are running."""
        while self.pending and len(self.active) < self._at_once():
            row = self.pending.popleft()
            if not row.winfo_exists() or row.state != "queued" or row.job.pause_event.is_set() \
                    or row.job.cancel_event.is_set():
                continue  # paused, cancelled or removed while waiting
            self._start_worker(row)
        waiting = len(self.pending)
        self.queue_lbl.configure(text=f"{len(self.active)} downloading • {waiting} waiting" if self.active or waiting
                                 else "")

    def _start_worker(self, row: DownloadRow):
        job = row.job
        row.running = True
        self.active.add(row)
        row.status_lbl.configure(text="Starting…", text_color="gray")

        def work():
            try:
                path = engine.run_job(job, lambda d: self.ui_queue.put(("progress", row, d)))
                self.ui_queue.put(("done", row, True, "", path))
            except Exception as e:
                if job.cancel_event.is_set() or isinstance(e, engine.Cancelled):
                    self.ui_queue.put(("done", row, False, "Cancelled", None))
                elif job.pause_event.is_set() or isinstance(e, engine.Paused):
                    self.ui_queue.put(("paused", row))
                else:
                    self.ui_queue.put(("done", row, False, _clean_error(e), None))
            finally:
                self.ui_queue.put(("slot_free", row))

        threading.Thread(target=work, daemon=True).start()

    def _pause_all(self):
        for r in self.rows:
            r.pause()

    def _resume_all(self):
        for r in sorted(self.rows, key=lambda r: r.seq):  # original order: playlist 1, 2, 3…
            r.resume()

    def _regrid_rows(self):
        for i, r in enumerate(self.rows):
            r.grid(row=i, column=0, sticky="ew", pady=4, padx=2)
        if not self.rows:
            self.empty_lbl.grid(row=0, column=0, pady=30)

    def _remove_row(self, row: DownloadRow):
        row.destroy()
        self.rows.remove(row)
        self._regrid_rows()

    def _clear_finished(self):
        for r in [r for r in self.rows if r.state in ("done", "failed")]:
            r.destroy()
            self.rows.remove(r)
        self._regrid_rows()

    # ------------------------------------------------------------ thread -> UI bridge
    def _drain_queue(self):
        self._drain_queue_once()
        self.after(100, self._drain_queue)

    def _drain_queue_once(self):
        try:
            while True:
                msg = self.ui_queue.get_nowait()
                kind = msg[0]
                if kind == "info":
                    self.fetch_btn.configure(state="normal", text="Search")
                    self._render_info(msg[1], msg[2])
                elif kind == "info_error":
                    self.fetch_btn.configure(state="normal", text="Search")
                    self._show_placeholder("⚠ " + msg[1])
                elif kind == "progress":
                    if msg[1].winfo_exists():
                        msg[1].update_progress(msg[2])
                elif kind == "paused":
                    if msg[1].winfo_exists() and msg[1].state != "failed":
                        msg[1].mark_paused()
                elif kind == "done":
                    if msg[1].winfo_exists() and msg[1].state not in ("done", "failed"):
                        msg[1].finish(msg[2], msg[3], msg[4])
                elif kind == "slot_free":  # a download ended -> start the next one in line
                    msg[1].running = False
                    self.active.discard(msg[1])
                    if not self.closing:
                        self._pump()
        except queue.Empty:
            pass

    def _on_close(self):
        """Stop running downloads cleanly (partial files are kept) and remember everything for next time."""
        self._save_session()  # save first, while unfinished ones are still marked as running
        self.closing = True  # don't start new downloads while shutting down
        for r in list(self.active):
            r.job.pause_event.set()
        self.withdraw()  # hide the window right away
        t = time.time()
        while self.active and time.time() - t < 4:  # give workers a moment to close their files
            try:
                self._drain_queue_once()
            except Exception:
                break
            time.sleep(0.05)
        self._persist()
        self.destroy()


def quality_choices(info: MediaInfo) -> list[str]:
    """Quality options that make sense for this video (all of them for playlists)."""
    if info.kind == "playlist" or not info.heights:
        return list(QUALITY_CHOICES)
    avail = []
    for q in QUALITY_CHOICES:
        if q.endswith("p") or "p (" in q:
            h = int(q.split("p")[0])
            if h <= max(info.heights) and any(x >= h * 0.9 for x in info.heights):
                avail.append(q)
        else:
            avail.append(q)
    # Show the actual top resolution if it's unusual (e.g. 240p videos)
    if len(avail) == 2:  # only Best + Audio
        avail.insert(1, f"{max(info.heights)}p")
    return avail


def _clean_error(e: Exception) -> str:
    return engine.friendly_error(e)


if __name__ == "__main__":
    App().mainloop()
