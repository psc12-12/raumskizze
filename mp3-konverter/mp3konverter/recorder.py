"""Mitschneiden von Audio (Systemklang oder Mikrofon) direkt als MP3.

Der Systemklang wird unter Windows per WASAPI-Loopback abgegriffen, unter Linux über
den PulseAudio/PipeWire-„Monitor“. Die Aufnahme wird fortlaufend an ffmpeg übergeben
und als MP3 kodiert – es entstehen keine großen WAV-Zwischendateien.

Wichtig (Windows/COM): Alles, was soundcard benutzt, läuft in Hintergrund-Threads,
damit der Hauptthread (tkinter-Dateidialoge) nicht beeinflusst wird.
"""

from __future__ import annotations

import math
import os
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .converter import find_ffmpeg, unique_path

SAMPLERATE = 48000
CHANNELS = 2
BLOCK_SECONDS = 0.1


@dataclass
class AudioSource:
    id: str
    name: str
    loopback: bool  # True = Systemklang (was über Lautsprecher läuft)
    default: bool = False

    @property
    def label(self) -> str:
        kind = "Systemklang" if self.loopback else "Mikrofon/Eingang"
        star = " (Standard)" if self.default else ""
        return f"{kind}: {self.name}{star}"


def _com_init():
    """Initialisiert COM im aktuellen Thread (nur Windows, mehrfacher Aufruf ist harmlos)."""
    if os.name == "nt":
        import ctypes

        ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED


def _soundcard():
    # Reihenfolge wichtig: Beim ersten Import richtet soundcard COM im aktuellen Thread
    # selbst ein und bricht ab, wenn COM dort schon eingerichtet ist. Danach muss jeder
    # weitere Thread COM selbst einrichten.
    import soundcard  # noqa: WPS433 – bewusst spät importiert

    _com_init()
    return soundcard


def list_sources() -> list[AudioSource]:
    """Listet alle Aufnahmequellen; Systemklang zuerst. Nicht im GUI-Thread aufrufen."""
    sc = _soundcard()
    try:
        default_speaker = sc.default_speaker().name
    except Exception:
        default_speaker = None
    try:
        default_mic = sc.default_microphone().name
    except Exception:
        default_mic = None
    sources = []
    for mic in sc.all_microphones(include_loopback=True):
        loop = bool(getattr(mic, "isloopback", False))
        name = mic.name
        if name.lower().startswith("monitor of "):  # PulseAudio/PipeWire-Monitor = Systemklang
            loop, name = True, name[len("monitor of "):]
        default = (loop and default_speaker is not None and name == default_speaker) or \
                  (not loop and name == default_mic)
        sources.append(AudioSource(id=str(mic.id), name=name, loopback=loop, default=default))
    sources.sort(key=lambda s: (not s.loopback, not s.default, s.name.lower()))
    return sources


def level_db(block) -> float:
    """Spitzenpegel eines Blocks in dBFS (−100 bei völliger Stille)."""
    import numpy as np

    if block.size == 0:
        return -100.0
    peak = float(np.max(np.abs(block)))
    return 20 * math.log10(peak) if peak > 1e-5 else -100.0


class _Mp3Writer:
    """Nimmt Audioblöcke (float32, −1..1) entgegen und kodiert sie mit ffmpeg zu MP3."""

    def __init__(self, path: Path, bitrate: str, ffmpeg: str, samplerate: int, channels: int):
        self.path = path
        self.frames = 0
        self.samplerate = samplerate
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "s16le", "-ar", str(samplerate), "-ac", str(channels), "-i", "pipe:0",
             "-codec:a", "libmp3lame", "-b:a", bitrate, "-id3v2_version", "3",
             "-metadata", f"comment=Mitschnitt {datetime.now():%Y-%m-%d %H:%M}",
             str(path)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=flags,
        )

    @property
    def seconds(self) -> float:
        return self.frames / self.samplerate

    def write(self, block):
        import numpy as np

        pcm = (np.clip(block, -1.0, 1.0) * 32767).astype("<i2")
        self.proc.stdin.write(pcm.tobytes())
        self.frames += block.shape[0]

    def close(self) -> bool:
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        return self.proc.wait() == 0


class Recorder:
    """Nimmt eine Quelle auf und schreibt MP3-Dateien.

    wait_for_sound:  Aufnahme beginnt erst, wenn tatsächlich etwas zu hören ist.
    split_silence:   Bei Stille von mindestens so vielen Sekunden wird ein neuer Titel
                     (neue Datei) begonnen; None = alles in eine Datei.
    min_track:       Kürzere Titel werden bei Stille nicht getrennt, sondern fortgesetzt.
    discard_shorter: Abschnitte kürzer als so viele Sekunden (meist Werbung) werden nach
                     dem Aufnehmen in den Unterordner „Aussortiert“ verschoben (None = aus).
    """

    def __init__(
        self,
        source_id: str,
        out_dir: str | Path,
        bitrate: str = "192k",
        name_prefix: str = "Mitschnitt",
        wait_for_sound: bool = True,
        split_silence: Optional[float] = None,
        silence_db: float = -50.0,
        min_track: float = 20.0,
        discard_shorter: Optional[float] = None,
        max_seconds: Optional[float] = None,
        on_level: Optional[Callable[[float], None]] = None,
        on_status: Optional[Callable[[str, float], None]] = None,
        on_track_started: Optional[Callable[[Path], None]] = None,
        on_track_finished: Optional[Callable[[Path, float], None]] = None,
        on_track_discarded: Optional[Callable[[Path, Path, float], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        on_stopped: Optional[Callable[[], None]] = None,
        ffmpeg: Optional[str] = None,
        samplerate: int = SAMPLERATE,
    ):
        self.source_id = source_id
        self.out_dir = Path(out_dir)
        self.bitrate = bitrate
        self.name_prefix = name_prefix.strip() or "Mitschnitt"
        self.wait_for_sound = wait_for_sound
        self.split_silence = split_silence
        self.silence_db = silence_db
        self.min_track = min_track
        self.discard_shorter = discard_shorter
        self.max_seconds = max_seconds
        self.on_level = on_level or (lambda db: None)
        self.on_status = on_status or (lambda state, secs: None)
        self.on_track_started = on_track_started or (lambda p: None)
        self.on_track_finished = on_track_finished or (lambda p, s: None)
        self.on_track_discarded = on_track_discarded or (lambda old, new, s: None)
        self.on_error = on_error or (lambda msg: None)
        self.on_stopped = on_stopped or (lambda: None)
        self.ffmpeg = ffmpeg or find_ffmpeg()
        self.samplerate = samplerate
        self.tracks: list[Path] = []      # behaltene Titel
        self.discarded: list[Path] = []   # aussortierte kurze Abschnitte
        self._stop = threading.Event()
        self._split_now = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._session = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        self._writer: Optional[_Mp3Writer] = None

    # -------------------------------------------------------------- Steuerung
    def start(self):
        if not self.ffmpeg:
            raise RuntimeError("ffmpeg wurde nicht gefunden.")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(target=self._run, name="Mitschnitt", daemon=True)
        self._thread.start()

    def stop(self, wait: bool = True):
        self._stop.set()
        if wait and self._thread:
            self._thread.join(timeout=10)

    def new_track(self):
        """Beginnt sofort einen neuen Titel (manuelles Trennen)."""
        self._split_now.set()

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    # -------------------------------------------------------------- intern
    def _next_path(self) -> Path:
        n = len(self.tracks) + 1
        if self.split_silence is not None or n > 1:
            name = f"{self.name_prefix} {self._session} - {n:02d}.mp3"
        else:
            name = f"{self.name_prefix} {self._session}.mp3"
        return unique_path(self.out_dir / name)

    def _open_track(self):
        path = self._next_path()
        self._writer = _Mp3Writer(path, self.bitrate, self.ffmpeg, self.samplerate, CHANNELS)
        self.tracks.append(path)
        self.on_track_started(path)

    def _close_track(self):
        w, self._writer = self._writer, None
        if w is None:
            return
        ok = w.close()
        if not ok:
            self.on_error(f"ffmpeg konnte {w.path.name} nicht schreiben.")
        elif w.frames == 0:
            w.path.unlink(missing_ok=True)
            self.tracks.remove(w.path)
        elif self.discard_shorter and w.seconds < self.discard_shorter:
            self.tracks.remove(w.path)   # Nummer wird für den nächsten Titel wieder frei
            folder = self.out_dir / "Aussortiert"
            folder.mkdir(exist_ok=True)
            n = len(self.discarded) + 1
            new = unique_path(folder / f"{self.name_prefix} {self._session} - kurz {n:02d}.mp3")
            try:
                w.path.replace(new)
            except OSError as e:
                self.on_error(f"Konnte {w.path.name} nicht aussortieren: {e}")
                self.tracks.append(w.path)
                self.on_track_finished(w.path, w.seconds)
                return
            self.discarded.append(new)
            self.on_track_discarded(w.path, new, w.seconds)
        else:
            self.on_track_finished(w.path, w.seconds)

    def _run(self):
        import numpy as np

        try:
            sc = _soundcard()
            mic = sc.get_microphone(self.source_id, include_loopback=True)
        except Exception as e:
            self.on_error(f"Aufnahmequelle nicht verfügbar: {e}")
            self.on_stopped()
            return

        block_frames = int(self.samplerate * BLOCK_SECONDS)
        preroll: deque = deque(maxlen=5)         # 0,5 s vor dem ersten Ton mitnehmen
        pending_silence: list = []               # Stille innerhalb eines Titels (noch nicht geschrieben)
        silence_limit = self.split_silence if self.split_silence is not None else None
        total = 0.0
        try:
            with mic.recorder(samplerate=self.samplerate, channels=CHANNELS,
                              blocksize=block_frames) as rec:
                self.on_status("wartet" if self.wait_for_sound else "nimmt auf", 0.0)
                if not self.wait_for_sound:
                    self._open_track()
                while not self._stop.is_set():
                    block = rec.record(numframes=block_frames)
                    if block.ndim == 1:
                        block = block.reshape(-1, 1)
                    if block.shape[1] == 1:
                        block = np.repeat(block, CHANNELS, axis=1)
                    elif block.shape[1] > CHANNELS:
                        block = block[:, :CHANNELS]
                    db = level_db(block)
                    self.on_level(db)
                    loud = db > self.silence_db

                    if self._split_now.is_set():
                        self._split_now.clear()
                        if self._writer is not None:
                            for b in pending_silence:
                                self._writer.write(b)
                            pending_silence.clear()
                            self._close_track()
                            self._open_track()

                    if self._writer is None:
                        if loud or not self.wait_for_sound:
                            self._open_track()
                            for b in preroll:
                                self._writer.write(b)
                            preroll.clear()
                            self._writer.write(block)
                        else:
                            preroll.append(block)
                            self.on_status("wartet", 0.0)
                            continue
                    elif loud:
                        for b in pending_silence:
                            self._writer.write(b)
                        pending_silence.clear()
                        self._writer.write(block)
                    elif silence_limit is None:
                        self._writer.write(block)
                    else:
                        pending_silence.append(block)
                        quiet_secs = len(pending_silence) * BLOCK_SECONDS
                        if quiet_secs >= silence_limit and self._writer.seconds >= self.min_track:
                            # Titel zu Ende: etwas Ausklang behalten, Rest verwerfen
                            for b in pending_silence[:5]:
                                self._writer.write(b)
                            pending_silence.clear()
                            self._close_track()
                            preroll.clear()
                            self.on_status("wartet", 0.0)
                            if not self.wait_for_sound:
                                self._open_track()
                            continue
                        if quiet_secs >= silence_limit:   # Titel noch zu kurz → Stille behalten
                            for b in pending_silence:
                                self._writer.write(b)
                            pending_silence.clear()

                    total += BLOCK_SECONDS
                    self.on_status("nimmt auf", self._writer.seconds if self._writer else 0.0)
                    if self.max_seconds and total >= self.max_seconds:
                        break
                if self._writer is not None:
                    for b in pending_silence[:5]:
                        self._writer.write(b)
        except Exception as e:
            self.on_error(f"Aufnahmefehler: {e}")
        finally:
            try:
                self._close_track()
            except Exception as e:
                self.on_error(str(e))
            self.on_stopped()
