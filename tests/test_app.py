"""Unit tests for the app's non-UI logic (no window is opened)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
from engine import QUALITY_CHOICES, MediaInfo  # noqa: E402


def video(heights):
    return MediaInfo(kind="video", title="t", heights=heights)


def test_playlist_gets_every_quality():
    assert app.quality_choices(MediaInfo(kind="playlist", title="p")) == QUALITY_CHOICES


def test_only_available_qualities_are_offered():
    q = app.quality_choices(video([1080, 720, 480, 360, 240, 144]))
    assert q == ["Best", "1080p", "720p", "480p", "360p", "Audio only (MP3)"]


def test_4k_video_offers_4k():
    assert "2160p (4K)" in app.quality_choices(video([2160, 1440, 1080]))


def test_low_quality_video_shows_its_real_height():
    assert app.quality_choices(video([240, 144])) == ["Best", "240p", "Audio only (MP3)"]


def test_unknown_heights_fall_back_to_all():
    assert app.quality_choices(video([])) == QUALITY_CHOICES


def test_clean_error_uses_friendly_messages():
    assert "No video found" in app._clean_error(Exception("ERROR: Unsupported URL: https://example.com"))


def test_settings_round_trip(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    monkeypatch.setattr(app, "SETTINGS_FILE", f)
    app.save_settings({"folder": "D:/Videos", "at_once": 3})
    assert app.load_settings() == {"folder": "D:/Videos", "at_once": 3}


def test_missing_or_broken_settings_give_defaults(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    monkeypatch.setattr(app, "SETTINGS_FILE", f)
    assert app.load_settings() == {}
    f.write_text("{ not json", "utf-8")
    assert app.load_settings() == {}
