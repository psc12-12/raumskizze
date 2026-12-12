"""Umwandlung beliebiger Audio- und Videodateien nach MP3 mit ffmpeg."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable, Optional

AUDIO_EXTS = {
    ".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".oga", ".opus", ".wma",
    ".aiff", ".aif", ".alac", ".ape", ".amr", ".ac3", ".dts", ".mka", ".mid",
    ".midi", ".ra", ".au", ".caf", ".wv", ".tta",
}
VIDEO_EXTS = {
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".mpg",
    ".mpeg", ".3gp", ".3g2", ".ts", ".mts", ".m2ts", ".vob", ".ogv", ".f4v",
    ".divx", ".asf", ".rm", ".rmvb",
}
MEDIA_EXTS = AUDIO_EXTS | VIDEO_EXTS

BITRATES = ["320k", "256k", "192k", "160k", "128k", "96k"]

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_TIME_RE = re.compile(r"time=\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


class ConversionError(Exception):
    pass


class Cancelled(Exception):
    pass


def is_media_file(path: str | os.PathLike) -> bool:
    return Path(path).suffix.lower() in MEDIA_EXTS


def find_ffmpeg() -> Optional[str]:
    """Sucht ffmpeg: neben dem Programm, im PATH oder über imageio-ffmpeg."""
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for candidate in (base / exe, base / "ffmpeg" / exe, base / "ffmpeg" / "bin" / exe):
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _seconds(match: re.Match) -> float:
    h, m, s = match.groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    n = 1
    while True:
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def target_path(src: Path, out_dir: Optional[Path], overwrite: bool = False) -> Path:
    directory = out_dir if out_dir else src.parent
    dst = directory / (src.stem + ".mp3")
    if dst.resolve() == src.resolve() or (dst.exists() and not overwrite):
        dst = unique_path(dst)
    return dst


def convert_to_mp3(
    src: str | os.PathLike,
    out_dir: str | os.PathLike | None = None,
    bitrate: str = "192k",
    overwrite: bool = False,
    progress: Optional[Callable[[float], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    ffmpeg: Optional[str] = None,
) -> Path:
    """Wandelt eine Datei in MP3 um und gibt den Pfad der MP3-Datei zurück.

    progress wird mit Werten zwischen 0.0 und 1.0 aufgerufen.
    """
    ffmpeg = ffmpeg or find_ffmpeg()
    if not ffmpeg:
        raise ConversionError(
            "ffmpeg wurde nicht gefunden. Bitte ffmpeg installieren "
            "(siehe README) oder 'pip install imageio-ffmpeg' ausführen."
        )
    src = Path(src)
    if not src.is_file():
        raise ConversionError(f"Datei nicht gefunden: {src}")
    out = Path(out_dir) if out_dir else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    dst = target_path(src, out, overwrite)

    cmd = [
        ffmpeg, "-hide_banner", "-nostdin", "-y",
        "-i", str(src),
        "-map", "0:a:0",          # erste Tonspur
        "-vn", "-sn", "-dn",      # kein Bild, keine Untertitel/Daten
        "-map_metadata", "0",
        "-codec:a", "libmp3lame", "-b:a", bitrate,
        "-id3v2_version", "3",
        str(dst),
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE, creationflags=creationflags,
    )

    duration = 0.0
    tail: list[str] = []
    buf = b""
    assert proc.stderr is not None
    try:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                proc.kill()
                proc.wait()
                raise Cancelled()
            chunk = proc.stderr.read1(4096) if hasattr(proc.stderr, "read1") else proc.stderr.read(4096)
            if not chunk:
                break
            buf += chunk
            parts = re.split(rb"[\r\n]", buf)
            buf = parts.pop()
            for raw in parts:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                tail = (tail + [line])[-15:]
                if not duration:
                    m = _DURATION_RE.search(line)
                    if m:
                        duration = _seconds(m)
                m = _TIME_RE.search(line)
                if m and duration and progress:
                    progress(min(_seconds(m) / duration, 1.0))
        code = proc.wait()
    except Cancelled:
        if dst.exists():
            try:
                dst.unlink()
            except OSError:
                pass
        raise

    if code != 0:
        if dst.exists():
            try:
                dst.unlink()
            except OSError:
                pass
        msg = "\n".join(tail[-6:])
        if "matches no streams" in msg or "Stream map" in msg:
            msg = "Die Datei enthält keine Tonspur."
        raise ConversionError(f"ffmpeg-Fehler bei {src.name}:\n{msg}")
    if progress:
        progress(1.0)
    return dst


def collect_media_files(paths, recursive: bool = True) -> list[Path]:
    """Sammelt Mediendateien aus einer Liste von Dateien und Ordnern."""
    result: list[Path] = []
    seen: set[Path] = set()
    for p in map(Path, paths):
        if p.is_dir():
            it = p.rglob("*") if recursive else p.glob("*")
            files = sorted(f for f in it if f.is_file() and is_media_file(f))
        elif p.is_file():
            files = [p]
        else:
            files = []
        for f in files:
            key = f.resolve()
            if key not in seen:
                seen.add(key)
                result.append(f)
    return result
