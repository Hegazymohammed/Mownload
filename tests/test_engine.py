"""Unit tests for the download engine (no network, nothing is downloaded)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine  # noqa: E402
from engine import Job, build_opts, fmt_bytes, fmt_time, friendly_error, safe_name  # noqa: E402


def noop(_d):
    pass


# ------------------------------------------------------------------ file names

@pytest.mark.parametrize("raw, expected", [
    ("AC/DC: Live | Best?", "AC_DC_ Live _ Best_"),
    ("  My playlist...  ", "My playlist"),
    ("", "Untitled"),
    ("...", "Untitled"),
    ("قائمة التشغيل", "قائمة التشغيل"),
])
def test_safe_name(raw, expected):
    assert safe_name(raw) == expected


def test_safe_name_is_limited_to_150_chars():
    assert len(safe_name("a" * 400)) == 150


# ------------------------------------------------------------------ formatting

@pytest.mark.parametrize("n, expected", [
    (None, "?"), (0, "?"), (512, "512.0 B"), (2048, "2.0 KB"),
    (5 * 1024 ** 2, "5.0 MB"), (3 * 1024 ** 3, "3.0 GB"),
])
def test_fmt_bytes(n, expected):
    assert fmt_bytes(n) == expected


@pytest.mark.parametrize("sec, expected", [
    (None, "--:--"), (5, "0:05"), (635, "10:35"), (3723, "1:02:03"),
])
def test_fmt_time(sec, expected):
    assert fmt_time(sec) == expected


# ------------------------------------------------------------------ yt-dlp options

def opts_for(quality, prefix=""):
    job = Job(url="https://x", title="t", quality=quality, out_dir="out", filename_prefix=prefix)
    return build_opts(job, noop, noop)


def test_video_quality_caps_height_and_merges_to_mp4():
    o = opts_for("720p")
    assert o["format"] == "bv*+ba/b"
    assert o["merge_output_format"] == "mp4"
    assert o["format_sort"][0] == "res:720"
    assert "vcodec:h264" in o["format_sort"]


def test_4k_label_is_parsed():
    assert opts_for("2160p (4K)")["format_sort"][0] == "res:2160"


def test_best_quality_sorts_by_resolution_first():
    assert opts_for("Best")["format_sort"][:2] == ["res", "fps"]


def test_audio_only_converts_to_mp3():
    o = opts_for("Audio only (MP3)")
    assert o["format"] == "ba/b"
    pp = o["postprocessors"][0]
    assert pp["key"] == "FFmpegExtractAudio" and pp["preferredcodec"] == "mp3"
    assert "merge_output_format" not in o


def test_playlist_prefix_goes_into_the_file_name():
    o = opts_for("Best", prefix="07 - ")
    assert o["outtmpl"].endswith(os.path.join("out", "07 - %(title)s.%(ext)s"))


def test_single_video_only_and_resume_enabled():
    o = opts_for("Best")
    assert o["noplaylist"] is True
    assert o["continuedl"] is True


def test_hooks_are_attached():
    o = opts_for("Best")
    assert noop in o["progress_hooks"] and noop in o["postprocessor_hooks"]


# ------------------------------------------------------------------ login cookies

def test_cookie_browser_setting():
    try:
        engine.set_cookie_browser("Firefox")
        assert engine._base_opts()["cookiesfrombrowser"] == ("firefox",)
        engine.set_cookie_browser("None")
        assert "cookiesfrombrowser" not in engine._base_opts()
    finally:
        engine.set_cookie_browser(None)


# ------------------------------------------------------------------ error messages

@pytest.mark.parametrize("raw, fragment", [
    ("ERROR: Unsupported URL: https://example.com/", "No video found"),
    ("ERROR: [generic] x: Unable to download webpage: Connection timed out", "Network problem"),
    ("ERROR: [vimeo] 1: The web client only works when logged-in", "Login cookies"),
    ("ERROR: [youtube] abc: Video unavailable. This video is private", "Login cookies"),
    ("ERROR: [x] This video is DRM protected", "DRM"),
    ("ERROR: [dailymotion] x8j5kcp: Not found.", "wasn't found"),
])
def test_friendly_errors(raw, fragment):
    assert fragment in friendly_error(Exception(raw))


def test_webpage_is_not_mistaken_for_age_restriction():
    # regression: the word "webpage" contains "age" and used to trigger the sign-in tip
    msg = friendly_error(Exception("ERROR: [generic] x: Unable to download webpage: HTTP Error 500"))
    assert "Login cookies" not in msg


def test_unknown_error_shows_first_line_only():
    msg = friendly_error(Exception("ERROR: something odd\nTraceback..."))
    assert msg == "something odd"


# ------------------------------------------------------------------ pause / cancel

def test_pause_and_cancel_flags_stop_the_progress_hook():
    job = Job(url="https://x", title="t", quality="Best", out_dir="out")
    events = []

    hooks = {}

    class FakeYDL:
        def __init__(self, opts):
            hooks["p"] = opts["progress_hooks"][0]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def download(self, urls):
            hooks["p"]({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100})
            job.pause_event.set()
            hooks["p"]({"status": "downloading", "downloaded_bytes": 60, "total_bytes": 100})

    original = engine.yt_dlp.YoutubeDL
    engine.yt_dlp.YoutubeDL = FakeYDL
    try:
        with pytest.raises(engine.Paused):
            engine.run_job(job, events.append)
    finally:
        engine.yt_dlp.YoutubeDL = original
    assert events[0]["status"] == "downloading" and events[0]["percent"] == 50
