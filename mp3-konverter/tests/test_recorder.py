"""Tests für das Mitschneiden – mit simuliertem Audiogerät (keine Soundkarte nötig)."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mp3konverter import recorder as rec_mod  # noqa: E402
from mp3konverter.converter import find_ffmpeg  # noqa: E402

FFMPEG = find_ffmpeg()
pytestmark = pytest.mark.skipif(not FFMPEG, reason="ffmpeg fehlt")
SR = 48000


class FakeDevice:
    """Liefert ein festes Programm aus Ton- und Stille-Abschnitten, dann wird gestoppt."""

    def __init__(self, script, on_end):
        audio = []
        for kind, secs in script:
            n = int(secs * SR)
            if kind == "ton":
                t = np.arange(n) / SR
                x = 0.5 * np.sin(2 * np.pi * 440 * t)
            else:
                x = np.zeros(n)
            audio.append(np.stack([x, x], axis=1).astype("float32"))
        self.audio = np.concatenate(audio)
        self.pos = 0
        self.on_end = on_end

    def recorder(self, samplerate, channels, blocksize):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def record(self, numframes):
        if self.pos >= len(self.audio):
            self.on_end()
            return np.zeros((numframes, 2), dtype="float32")
        block = self.audio[self.pos:self.pos + numframes]
        self.pos += numframes
        if len(block) < numframes:
            block = np.concatenate([block, np.zeros((numframes - len(block), 2), dtype="float32")])
        return block


def run(tmp_path, monkeypatch, script, **kw):
    holder = {}

    class FakeSC:
        @staticmethod
        def get_microphone(id, include_loopback=True):
            return FakeDevice(script, lambda: holder["r"].stop(wait=False))

    monkeypatch.setattr(rec_mod, "_soundcard", lambda: FakeSC)
    errors = []
    r = rec_mod.Recorder("fake", tmp_path, "128k", on_error=errors.append, **kw)
    holder["r"] = r
    r.start()
    r._thread.join(timeout=60)
    assert not r.running and not errors, errors
    return [(p, duration(p)) for p in r.tracks]


def duration(path):
    out = subprocess.run([FFMPEG, "-i", str(path)], capture_output=True, text=True).stderr
    assert "Audio: mp3" in out
    h, m, s = out.split("Duration: ")[1].split(",")[0].split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


SCRIPT = [("stille", 2), ("ton", 3), ("stille", 3), ("ton", 2), ("stille", 0.6), ("ton", 2), ("stille", 1)]


def test_split_on_silence(tmp_path, monkeypatch):
    tracks = run(tmp_path, monkeypatch, SCRIPT, split_silence=1.5, min_track=1.0)
    assert len(tracks) == 2
    (p1, d1), (p2, d2) = tracks
    assert p1.name.endswith("- 01.mp3") and p2.name.endswith("- 02.mp3")
    assert 3.8 <= d1 <= 4.3          # 0,5 s Vorlauf + 3 s Ton + 0,5 s Ausklang
    assert 5.0 <= d2 <= 5.8          # kurze Pause (0,6 s) trennt nicht


def test_single_file_waits_for_sound(tmp_path, monkeypatch):
    tracks = run(tmp_path, monkeypatch, SCRIPT, split_silence=None)
    assert len(tracks) == 1
    assert 11.8 <= tracks[0][1] <= 12.6  # 2 s Anfangsstille übersprungen (bis auf 0,5 s Vorlauf)


def test_record_everything(tmp_path, monkeypatch):
    tracks = run(tmp_path, monkeypatch, SCRIPT, wait_for_sound=False, split_silence=None)
    assert len(tracks) == 1 and 13.3 <= tracks[0][1] <= 14.0


def test_min_track_prevents_split(tmp_path, monkeypatch):
    tracks = run(tmp_path, monkeypatch, SCRIPT, split_silence=1.5, min_track=60)
    assert len(tracks) == 1


def test_only_silence_creates_no_file(tmp_path, monkeypatch):
    tracks = run(tmp_path, monkeypatch, [("stille", 3)], split_silence=1.5)
    assert tracks == [] and not list(tmp_path.glob("*.mp3"))


AD_SCRIPT = [("stille", 1), ("ton", 8), ("stille", 3),   # Lied 1
             ("ton", 3), ("stille", 3),                    # Werbung
             ("ton", 2), ("stille", 2),                    # noch ein Spot
             ("ton", 8), ("stille", 3)]                    # Lied 2


def test_discard_short_sections(tmp_path, monkeypatch):
    found = []

    def on_discarded(old, new, secs):
        found.append((old.name, new, secs))

    tracks = run(tmp_path, monkeypatch, AD_SCRIPT, split_silence=1.5, min_track=0,
                 discard_shorter=6, on_track_discarded=on_discarded)
    names = [p.name for p, _ in tracks]
    assert len(names) == 2 and names[0].endswith("- 01.mp3") and names[1].endswith("- 02.mp3")
    assert all(d >= 8 for _, d in tracks)
    kurz = sorted((tmp_path / "Aussortiert").glob("*.mp3"))
    assert [p.name.split(" - ")[-1] for p in kurz] == ["kurz 01.mp3", "kurz 02.mp3"]
    assert [round(f[2]) for f in found] == [4, 3]
    assert sorted(p.name for p in tmp_path.glob("*.mp3")) == sorted(names)


def test_without_discard_nothing_moved(tmp_path, monkeypatch):
    tracks = run(tmp_path, monkeypatch, AD_SCRIPT, split_silence=1.5, min_track=0)
    assert len(tracks) == 4 and not (tmp_path / "Aussortiert").exists()
