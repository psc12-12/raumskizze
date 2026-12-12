import functools
import http.server
import subprocess
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mp3konverter.converter import ConversionError, convert_to_mp3, find_ffmpeg  # noqa: E402
from mp3konverter.scanner import download, scan_website  # noqa: E402

FFMPEG = find_ffmpeg()
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg fehlt")


def make(path: Path, args):
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", *args, str(path)], check=True)
    return path


@pytest.fixture
def media(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    tone = ["-f", "lavfi", "-i", "sine=frequency=440:duration=2"]
    make(src / "video.mp4", ["-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10", *tone,
                             "-c:v", "mpeg4", "-c:a", "aac", "-shortest"])
    make(src / "video.mkv", ["-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10", *tone,
                             "-c:v", "mpeg4", "-c:a", "libvorbis", "-shortest"])
    make(src / "song.wav", tone)
    make(src / "song.flac", tone)
    make(src / "song.ogg", [*tone, "-c:a", "libvorbis"])
    make(src / "stumm.mp4", ["-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=10", "-c:v", "mpeg4"])
    return src


def duration(path):
    out = subprocess.run([FFMPEG, "-i", str(path)], capture_output=True, text=True).stderr
    assert "Audio: mp3" in out, out
    return out


@needs_ffmpeg
@pytest.mark.parametrize("name", ["video.mp4", "video.mkv", "song.wav", "song.flac", "song.ogg"])
def test_convert(media, tmp_path, name):
    seen = []
    dst = convert_to_mp3(media / name, tmp_path / "out", "128k", progress=seen.append)
    assert dst.suffix == ".mp3" and dst.stat().st_size > 1000
    assert seen[-1] == 1.0
    duration(dst)


@needs_ffmpeg
def test_no_overwrite_and_no_audio(media, tmp_path):
    a = convert_to_mp3(media / "song.wav", tmp_path)
    b = convert_to_mp3(media / "song.flac", tmp_path)
    assert a != b and b.name == "song (1).mp3"
    with pytest.raises(ConversionError, match="keine Tonspur"):
        convert_to_mp3(media / "stumm.mp4", tmp_path)


@pytest.fixture
def site(tmp_path, media):
    root = tmp_path / "site"
    (root / "musik").mkdir(parents=True)
    for n in ("song.wav", "song.ogg", "video.mp4"):
        (root / "musik" / n).write_bytes((media / n).read_bytes())
    (root / "index.html").write_text("""<html><head><title>Testseite</title>
      <meta property="og:audio" content="/musik/song.ogg"></head><body>
      <a href="musik/song.wav">Mein Lied</a>
      <video controls><source src="musik/video.mp4" type="video/mp4"></video>
      <a href="unterseite.html">mehr</a> <a href="https://extern.example/x.mp3">extern</a>
      <script>var playlist = [{"file": "\\/musik\\/versteckt.flac"}];</script>
      </body></html>""", encoding="utf-8")
    (root / "unterseite.html").write_text('<audio src="/musik/song.ogg?v=2"></audio>', encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_scan(site):
    links = {l.url.replace(site, ""): l for l in scan_website(site + "/index.html")}
    assert set(links) == {"/musik/song.wav", "/musik/video.mp4", "/musik/song.ogg",
                          "/musik/versteckt.flac", "https://extern.example/x.mp3"}
    assert links["/musik/song.wav"].title == "Mein Lied"
    assert links["/musik/song.wav"].kind == "Audio"
    assert links["/musik/video.mp4"].kind == "Video"

    deep = {l.url.replace(site, "") for l in scan_website(site + "/index.html", depth=1)}
    assert "/musik/song.ogg?v=2" in deep


@needs_ffmpeg
def test_download_and_convert(site, tmp_path):
    local = download(site + "/musik/video.mp4", tmp_path / "dl")
    assert local.name == "video.mp4"
    duration(convert_to_mp3(local, tmp_path / "out"))
