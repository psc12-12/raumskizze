"""Grafische Oberfläche (tkinter) des MP3-Konverters."""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .converter import (
    BITRATES, MEDIA_EXTS, Cancelled, ConversionError, collect_media_files,
    convert_to_mp3, find_ffmpeg, unique_path,
)
from .recorder import AudioSource, Recorder, list_sources
from .scanner import MediaLink, download, fetch_size, scan_website

CHECKED, UNCHECKED = "☑", "☐"

try:  # optional: Drag & Drop von Dateien (pip install tkinterdnd2)
    from tkinterdnd2 import DND_FILES, TkinterDnD  # type: ignore
    _Base = TkinterDnD.Tk
except Exception:
    DND_FILES = None
    _Base = tk.Tk


def _human_size(n) -> str:
    if not n:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return "?"


def _open_folder(path: Path):
    try:
        if os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as e:
        messagebox.showerror("Fehler", f"Ordner konnte nicht geöffnet werden:\n{e}")


class App(_Base):
    def __init__(self):
        super().__init__()
        self.title("MP3-Konverter")
        self.geometry("1100x800")
        self.minsize(760, 520)

        self.events: queue.Queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker: threading.Thread | None = None

        self.out_dir = tk.StringVar(value=str(Path.home() / "Music" / "MP3-Konverter"))
        self.bitrate = tk.StringVar(value="192k")
        self.same_folder = tk.BooleanVar(value=False)
        self.keep_downloads = tk.BooleanVar(value=False)
        self.url = tk.StringVar()
        self.depth = tk.IntVar(value=0)
        self.same_domain = tk.BooleanVar(value=True)
        self.only_audio = tk.BooleanVar(value=False)

        self.local_files: dict[str, Path] = {}     # Tree-ID -> Pfad
        self.web_links: dict[str, MediaLink] = {}  # Tree-ID -> Link
        self.web_checked: set[str] = set()

        # Mitschneiden
        self.recorder: Recorder | None = None
        self.rec_sources: list[AudioSource] = []
        self.rec_source = tk.StringVar()
        self.rec_prefix = tk.StringVar(value="Mitschnitt")
        self.rec_wait = tk.BooleanVar(value=True)
        self.rec_split = tk.BooleanVar(value=True)
        self.rec_split_secs = tk.DoubleVar(value=2.0)
        self.rec_threshold = tk.IntVar(value=-50)
        self.rec_discard = tk.BooleanVar(value=True)
        self.rec_discard_secs = tk.IntVar(value=60)
        self.rec_state = tk.StringVar(value="Bereit.")
        self.rec_level_text = tk.StringVar(value="")
        self.rec_rows: dict[str, str] = {}  # Pfad -> Tree-ID
        self.rec_discarded: dict[str, Path] = {}  # Tree-ID -> Pfad in „Aussortiert“

        self._set_icon()
        self._build_ui()
        self.after(100, self._poll_events)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        if not find_ffmpeg():
            self.after(300, lambda: messagebox.showwarning(
                "ffmpeg fehlt",
                "ffmpeg wurde nicht gefunden.\n\nOhne ffmpeg ist keine Umwandlung möglich. "
                "Installiere ffmpeg (siehe README) oder führe\n\n  pip install imageio-ffmpeg\n\naus."))

    def _set_icon(self):
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent / "build_windows"))
        ico = base / "icon.ico"
        if os.name == "nt" and ico.is_file():
            try:
                self.iconbitmap(default=str(ico))
            except tk.TclError:
                pass

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        style = ttk.Style(self)
        if "clam" in style.theme_names() and os.name != "nt":
            style.theme_use("clam")
        style.configure("Treeview", rowheight=24)
        style.configure("Accent.TButton", font=("TkDefaultFont", 10, "bold"))

        # Einstellungen oben
        settings = ttk.LabelFrame(self, text="Einstellungen", padding=8)
        settings.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Label(settings, text="Zielordner:").grid(row=0, column=0, sticky="w")
        self.out_entry = ttk.Entry(settings, textvariable=self.out_dir)
        self.out_entry.grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(settings, text="Wählen …", command=self._choose_out_dir).grid(row=0, column=2)
        ttk.Button(settings, text="Öffnen", command=self._open_out_dir).grid(row=0, column=3, padx=(6, 0))
        ttk.Label(settings, text="Qualität:").grid(row=0, column=4, padx=(16, 4))
        ttk.Combobox(settings, textvariable=self.bitrate, values=BITRATES, width=7,
                     state="readonly").grid(row=0, column=5)
        ttk.Checkbutton(settings, text="Lokale Dateien im Ordner der Quelldatei speichern",
                        variable=self.same_folder).grid(
            row=1, column=1, columnspan=3, sticky="w", pady=(6, 0))
        settings.columnconfigure(1, weight=1)

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=4)
        nb.add(self._build_local_tab(nb), text="  Dateien umwandeln  ")
        nb.add(self._build_web_tab(nb), text="  Webseite durchsuchen  ")
        nb.add(self._build_rec_tab(nb), text="  Mitschneiden  ")
        self.after(200, self._load_sources)

        # Fortschritt + Protokoll unten
        bottom = ttk.Frame(self, padding=(10, 0, 10, 10))
        bottom.pack(fill="x")
        self.status = tk.StringVar(value="Bereit.")
        ttk.Label(bottom, textvariable=self.status).pack(fill="x")
        bars = ttk.Frame(bottom)
        bars.pack(fill="x", pady=4)
        self.file_bar = ttk.Progressbar(bars, maximum=1.0)
        self.file_bar.pack(fill="x")
        self.total_bar = ttk.Progressbar(bars, maximum=1.0)
        self.total_bar.pack(fill="x", pady=(4, 0))
        logframe = ttk.Frame(bottom)
        logframe.pack(fill="x")
        self.log_text = tk.Text(logframe, height=6, wrap="word", state="disabled")
        sb = ttk.Scrollbar(logframe, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.cancel_btn = ttk.Button(bottom, text="Abbrechen", command=self._cancel, state="disabled")
        self.cancel_btn.pack(anchor="e", pady=(6, 0))

    def _make_tree(self, parent, columns, widths):
        frame = ttk.Frame(parent)
        tree = ttk.Treeview(frame, columns=[c for c, _ in columns], show="headings", selectmode="extended",
                            height=5)
        for (cid, label), w in zip(columns, widths):
            tree.heading(cid, text=label)
            tree.column(cid, width=w, stretch=(w > 150), anchor="w")
        ys = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ys.set)
        tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        return frame, tree

    def _build_local_tab(self, nb):
        tab = ttk.Frame(nb, padding=8)
        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Button(bar, text="Dateien hinzufügen …", command=self._add_files).pack(side="left")
        ttk.Button(bar, text="Ordner hinzufügen …", command=self._add_folder).pack(side="left", padx=6)
        ttk.Button(bar, text="Auswahl entfernen", command=self._remove_selected).pack(side="left")
        ttk.Button(bar, text="Liste leeren", command=self._clear_local).pack(side="left", padx=6)
        self.local_convert_btn = ttk.Button(bar, text="Alle in MP3 umwandeln", style="Accent.TButton",
                                            command=self._convert_local)
        self.local_convert_btn.pack(side="right")

        frame, self.local_tree = self._make_tree(
            tab, [("name", "Datei"), ("folder", "Ordner"), ("size", "Größe"), ("state", "Status")],
            [260, 380, 80, 140])
        frame.pack(fill="both", expand=True)
        self.local_tree.bind("<Delete>", lambda e: self._remove_selected())
        ttk.Label(tab, foreground="gray",
                  text="Unterstützt u. a. MP4, MKV, AVI, MOV, WMV, FLV, WEBM, WAV, FLAC, AAC, M4A, OGG, OPUS, WMA, AIFF …"
                  ).pack(anchor="w", pady=(6, 0))
        self._enable_drop(self.local_tree)
        return tab

    def _build_web_tab(self, nb):
        tab = ttk.Frame(nb, padding=8)
        row = ttk.Frame(tab)
        row.pack(fill="x")
        ttk.Label(row, text="Webadresse:").pack(side="left")
        entry = ttk.Entry(row, textvariable=self.url)
        entry.pack(side="left", fill="x", expand=True, padx=6)
        entry.bind("<Return>", lambda e: self._scan())
        self.scan_btn = ttk.Button(row, text="Durchsuchen", style="Accent.TButton", command=self._scan)
        self.scan_btn.pack(side="left")

        opts = ttk.Frame(tab)
        opts.pack(fill="x", pady=6)
        ttk.Label(opts, text="Suchtiefe:").pack(side="left")
        ttk.Spinbox(opts, from_=0, to=3, width=4, textvariable=self.depth, state="readonly").pack(side="left", padx=4)
        ttk.Label(opts, text="(0 = nur diese Seite, 1 = auch verlinkte Unterseiten …)", foreground="gray"
                  ).pack(side="left")
        ttk.Checkbutton(opts, text="Nur gleiche Domain", variable=self.same_domain).pack(side="left", padx=12)
        ttk.Checkbutton(opts, text="Nur Audio anzeigen", variable=self.only_audio,
                        command=self._refilter_web).pack(side="left")

        frame, self.web_tree = self._make_tree(
            tab, [("check", "✓"), ("name", "Datei"), ("kind", "Typ"), ("size", "Größe"),
                  ("title", "Titel / Linktext"), ("state", "Status")],
            [36, 240, 60, 80, 260, 130])
        self.web_tree.column("check", anchor="center", stretch=False)
        frame.pack(fill="both", expand=True)
        self.web_tree.bind("<Button-1>", self._on_web_click)
        self.web_tree.bind("<space>", lambda e: self._toggle_selected())
        self.web_tree.bind("<Double-1>", lambda e: "break")

        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(6, 0))
        ttk.Button(bar, text="Alle auswählen", command=lambda: self._check_all(True)).pack(side="left")
        ttk.Button(bar, text="Keine auswählen", command=lambda: self._check_all(False)).pack(side="left", padx=6)
        ttk.Button(bar, text="Markierte umschalten", command=self._toggle_selected).pack(side="left")
        ttk.Button(bar, text="Link kopieren", command=self._copy_link).pack(side="left", padx=6)
        ttk.Checkbutton(bar, text="Originaldateien behalten", variable=self.keep_downloads).pack(side="left", padx=6)
        self.web_convert_btn = ttk.Button(bar, text="Auswahl laden & in MP3 umwandeln",
                                          style="Accent.TButton", command=self._convert_web)
        self.web_convert_btn.pack(side="right")
        self.web_count = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.web_count).pack(side="right", padx=10)
        ttk.Label(tab, foreground="gray",
                  text="Hinweis: Es werden nur direkt verlinkte/eingebettete Dateien gefunden. "
                       "Bitte nur Inhalte herunterladen, zu deren Nutzung du berechtigt bist.").pack(anchor="w", pady=(6, 0))
        return tab

    def _build_rec_tab(self, nb):
        tab = ttk.Frame(nb, padding=8)
        row = ttk.Frame(tab)
        row.pack(fill="x")
        ttk.Label(row, text="Aufnehmen von:").pack(side="left")
        self.rec_combo = ttk.Combobox(row, textvariable=self.rec_source, state="readonly")
        self.rec_combo.pack(side="left", fill="x", expand=True, padx=6)
        self.rec_refresh_btn = ttk.Button(row, text="Aktualisieren", command=self._load_sources)
        self.rec_refresh_btn.pack(side="left")

        r1 = ttk.Frame(tab)
        r1.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(r1, text="Erst starten, wenn Ton kommt", variable=self.rec_wait).pack(side="left")
        ttk.Checkbutton(r1, text="Bei Stille automatisch neuen Titel beginnen – ab",
                        variable=self.rec_split, command=self._update_rec_opts).pack(side="left", padx=(24, 4))
        ttk.Spinbox(r1, from_=0.5, to=10, increment=0.5, width=5, textvariable=self.rec_split_secs
                    ).pack(side="left")
        ttk.Label(r1, text="Sekunden Pause").pack(side="left", padx=4)
        r2 = ttk.Frame(tab)
        r2.pack(fill="x", pady=(6, 0))
        ttk.Label(r2, text="Dateiname beginnt mit:").pack(side="left")
        ttk.Entry(r2, textvariable=self.rec_prefix, width=24).pack(side="left", padx=4)
        ttk.Label(r2, text="Als Stille gilt leiser als").pack(side="left", padx=(24, 4))
        ttk.Spinbox(r2, from_=-80, to=-20, increment=5, width=5, textvariable=self.rec_threshold
                    ).pack(side="left")
        ttk.Label(r2, text="dB").pack(side="left", padx=4)
        r3 = ttk.Frame(tab)
        r3.pack(fill="x", pady=(6, 0))
        self.rec_discard_cb = ttk.Checkbutton(
            r3, text="Werbung aussortieren: Abschnitte kürzer als", variable=self.rec_discard)
        self.rec_discard_cb.pack(side="left")
        self.rec_discard_spin = ttk.Spinbox(r3, from_=10, to=180, increment=5, width=5,
                                            textvariable=self.rec_discard_secs)
        self.rec_discard_spin.pack(side="left", padx=4)
        ttk.Label(r3, text="Sekunden in den Unterordner „Aussortiert“ verschieben").pack(side="left")

        ctl = ttk.Frame(tab)
        ctl.pack(fill="x", pady=10)
        self.rec_btn = ttk.Button(ctl, text="●  Aufnahme starten", style="Accent.TButton",
                                  command=self._toggle_recording)
        self.rec_btn.pack(side="left", ipadx=10, ipady=4)
        self.rec_split_btn = ttk.Button(ctl, text="Neuer Titel", command=self._rec_new_track, state="disabled")
        self.rec_split_btn.pack(side="left", padx=8, ipady=4)
        meter = ttk.Frame(ctl)
        meter.pack(side="left", fill="x", expand=True, padx=(8, 0))
        ttk.Label(meter, textvariable=self.rec_state, font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        lv = ttk.Frame(meter)
        lv.pack(fill="x")
        self.rec_meter = ttk.Progressbar(lv, maximum=60)
        self.rec_meter.pack(side="left", fill="x", expand=True)
        ttk.Label(lv, textvariable=self.rec_level_text, width=9).pack(side="left", padx=(6, 0))

        frame, self.rec_tree = self._make_tree(
            tab, [("name", "Aufgenommene Datei"), ("length", "Länge"), ("state", "Status")], [520, 90, 190])
        frame.pack(fill="both", expand=True)
        self.rec_tree.bind("<Double-1>", lambda e: self._open_out_dir())
        self.rec_tree.tag_configure("kurz", foreground="#8a6d00")
        rb = ttk.Frame(tab)
        rb.pack(fill="x", pady=(6, 0))
        ttk.Button(rb, text="Markierte zurückholen", command=self._rec_restore).pack(side="left")
        ttk.Label(rb, foreground="gray",
                  text="← falls ein Lied versehentlich aussortiert wurde").pack(side="left", padx=6)
        ttk.Button(rb, text="Zielordner öffnen", command=self._open_out_dir).pack(side="right")

        ttk.Label(tab, foreground="gray", wraplength=900, justify="left",
                  text="„Systemklang“ nimmt alles auf, was gerade über Lautsprecher/Kopfhörer läuft – "
                       "auch Hinweistöne anderer Programme. Gespeichert wird als MP3 im Zielordner "
                       "(Qualität siehe oben). Werbung wird nur erkannt, wenn vor und nach ihr eine kurze Pause ist. "
                       "Bitte nur für private Zwecke und Inhalte aufnehmen, die du aufnehmen darfst."
                  ).pack(anchor="w", pady=(6, 0))
        return tab

    # ----------------------------------------------------------- Mitschneiden
    def _load_sources(self):
        self.rec_refresh_btn.configure(state="disabled")
        self.rec_state.set("Suche Audiogeräte …")

        def work():
            try:
                self._emit("rec_sources", list_sources(), None)
            except Exception as e:
                self._emit("rec_sources", [], str(e))

        threading.Thread(target=work, daemon=True).start()

    def _show_sources(self, sources, error):
        self.rec_refresh_btn.configure(state="normal")
        self.rec_sources = sources
        labels = [s.label for s in sources]
        self.rec_combo["values"] = labels
        if self.rec_source.get() not in labels:
            self.rec_source.set(labels[0] if labels else "")
        if error:
            self.rec_state.set("Keine Audiogeräte verfügbar.")
            self._log(f"Audiogeräte konnten nicht gelesen werden: {error}")
        elif not sources:
            self.rec_state.set("Keine Audiogeräte gefunden.")
        elif not self.recorder:
            self.rec_state.set("Bereit.")

    def _update_rec_opts(self):
        state = "normal" if self.rec_split.get() else "disabled"
        self.rec_discard_cb.configure(state=state)
        self.rec_discard_spin.configure(state=state)

    def _rec_restore(self):
        moved = 0
        for iid in self.rec_tree.selection():
            path = self.rec_discarded.pop(iid, None)
            if not path or not path.exists():
                continue
            target = unique_path(path.parent.parent / path.name.replace(" - kurz ", " - Abschnitt "))
            try:
                path.replace(target)
            except OSError as e:
                messagebox.showerror("Fehler", f"{path.name} konnte nicht verschoben werden:\n{e}")
                continue
            self.rec_tree.item(iid, tags=())
            self.rec_tree.set(iid, "name", target.name)
            self.rec_tree.set(iid, "state", "Zurückgeholt ✔")
            self._log(f"↩ Zurückgeholt: {target}")
            moved += 1
        if not moved:
            messagebox.showinfo("Zurückholen", "Bitte in der Liste aussortierte Abschnitte markieren.")

    def _toggle_recording(self):
        if self.recorder and self.recorder.running:
            self.rec_btn.configure(state="disabled")
            self.rec_state.set("Beende Aufnahme …")
            threading.Thread(target=self.recorder.stop, daemon=True).start()
            return
        src = next((s for s in self.rec_sources if s.label == self.rec_source.get()), None)
        if not src:
            messagebox.showinfo("Keine Quelle", "Bitte eine Aufnahmequelle wählen (ggf. „Aktualisieren“).")
            return
        if not find_ffmpeg():
            messagebox.showerror("ffmpeg fehlt", "Ohne ffmpeg kann nicht als MP3 gespeichert werden.")
            return
        try:
            split = float(self.rec_split_secs.get()) if self.rec_split.get() else None
            threshold = float(self.rec_threshold.get())
            discard = float(self.rec_discard_secs.get()) if (split is not None and self.rec_discard.get()) else None
        except (tk.TclError, ValueError):
            messagebox.showerror("Ungültige Eingabe", "Bitte gültige Zahlen für Pause und Stille-Grenze eingeben.")
            return
        self.recorder = Recorder(
            src.id, self.out_dir.get(), self.bitrate.get(),
            name_prefix=self.rec_prefix.get(),
            wait_for_sound=self.rec_wait.get(),
            split_silence=split,
            silence_db=threshold,
            # Mit Werbefilter jeden Abschnitt einzeln lassen, sonst kurze Teile an den Titel anhängen
            min_track=0 if discard else 20,
            discard_shorter=discard,
            on_track_discarded=lambda old, new, secs: self._emit("rec_discard", str(old), new, secs),
            on_level=lambda db: self._emit("rec_level", db),
            on_status=lambda st, secs: self._emit("rec_status", st, secs),
            on_track_started=lambda p: self._emit("rec_track", str(p), None),
            on_track_finished=lambda p, secs: self._emit("rec_track", str(p), secs),
            on_error=lambda m: self._emit("log", "✖ " + m),
            on_stopped=lambda: self._emit("rec_stopped"),
        )
        try:
            self.recorder.start()
        except Exception as e:
            self.recorder = None
            messagebox.showerror("Aufnahme nicht möglich", str(e))
            return
        self.rec_btn.configure(text="■  Aufnahme stoppen")
        self.rec_split_btn.configure(state="normal")
        self.rec_combo.configure(state="disabled")
        self._log(f"Aufnahme gestartet: {src.label}")

    def _rec_new_track(self):
        if self.recorder and self.recorder.running:
            self.recorder.new_track()

    @staticmethod
    def _fmt_secs(secs: float) -> str:
        secs = int(secs)
        return f"{secs // 3600}:{secs // 60 % 60:02d}:{secs % 60:02d}" if secs >= 3600 else f"{secs // 60}:{secs % 60:02d}"

    def _on_rec_event(self, kind, data):
        if kind == "rec_level":
            db = data[0]
            self.rec_meter["value"] = max(0.0, db + 60)
            self.rec_level_text.set("—" if db <= -99 else f"{db:.0f} dB")
        elif kind == "rec_status":
            state, secs = data
            if state == "wartet":
                self.rec_state.set("⏸  Wartet auf Ton …")
            else:
                self.rec_state.set(f"●  Aufnahme läuft – {self._fmt_secs(secs)}")
        elif kind == "rec_track":
            path, secs = data
            iid = self.rec_rows.get(path)
            if iid is None:
                iid = self.rec_tree.insert("", "end", values=(Path(path).name, "", "Nimmt auf …"))
                self.rec_rows[path] = iid
            if secs is not None:
                self.rec_tree.set(iid, "length", self._fmt_secs(secs))
                self.rec_tree.set(iid, "state", "Gespeichert ✔")
                self._log(f"✔ Mitschnitt gespeichert: {path}")
            self.rec_tree.see(iid)
        elif kind == "rec_discard":
            old, new, secs = data
            iid = self.rec_rows.pop(old, None)
            if iid is None:
                iid = self.rec_tree.insert("", "end", values=("", "", ""))
            self.rec_rows[str(new)] = iid
            self.rec_discarded[iid] = new
            self.rec_tree.item(iid, tags=("kurz",))
            self.rec_tree.set(iid, "name", "Aussortiert/" + new.name)
            self.rec_tree.set(iid, "length", self._fmt_secs(secs))
            self.rec_tree.set(iid, "state", "Aussortiert (Werbung?)")
            self._log(f"✂ Kurzer Abschnitt ({self._fmt_secs(secs)}) aussortiert: {new}")
        elif kind == "rec_stopped":
            for path, iid in list(self.rec_rows.items()):
                if self.rec_tree.set(iid, "state") == "Nimmt auf …":
                    if Path(path).exists():
                        self.rec_tree.set(iid, "state", "Gespeichert ✔")
                    else:
                        self.rec_tree.delete(iid)
                        del self.rec_rows[path]
            n = len(self.recorder.tracks) if self.recorder else 0
            k = len(self.recorder.discarded) if self.recorder else 0
            self.recorder = None
            self.rec_btn.configure(text="●  Aufnahme starten", state="normal")
            self.rec_split_btn.configure(state="disabled")
            self.rec_combo.configure(state="readonly")
            self.rec_meter["value"] = 0
            self.rec_level_text.set("")
            extra = f", {k} kurze(r) Abschnitt(e) aussortiert" if k else ""
            self.rec_state.set(f"Aufnahme beendet – {n} Datei(en) gespeichert{extra}.")
            self._log(f"Aufnahme beendet – {n} Datei(en) im Zielordner{extra}.")

    def _enable_drop(self, widget):
        """Drag & Drop, falls tkinterdnd2 installiert ist (optional)."""
        if DND_FILES is None:
            return
        try:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", lambda e: self._add_paths(self.tk.splitlist(e.data)))
        except Exception:
            pass

    # ----------------------------------------------------------- Einstellungen
    def _choose_out_dir(self):
        d = filedialog.askdirectory(initialdir=self.out_dir.get() or str(Path.home()))
        if d:
            self.out_dir.set(d)

    def _open_out_dir(self):
        p = Path(self.out_dir.get())
        p.mkdir(parents=True, exist_ok=True)
        _open_folder(p)

    # ----------------------------------------------------------- lokale Dateien
    def _add_files(self):
        pattern = " ".join("*" + e for e in sorted(MEDIA_EXTS))
        files = filedialog.askopenfilenames(
            title="Audio-/Videodateien wählen",
            filetypes=[("Audio und Video", pattern), ("Alle Dateien", "*.*")])
        self._add_paths(files)

    def _add_folder(self):
        d = filedialog.askdirectory(title="Ordner mit Audio-/Videodateien wählen")
        if d:
            self._add_paths([d])

    def _add_paths(self, paths):
        known = {p.resolve() for p in self.local_files.values()}
        added = 0
        for f in collect_media_files(paths):
            if f.resolve() in known:
                continue
            try:
                size = f.stat().st_size
            except OSError:
                size = 0
            iid = self.local_tree.insert("", "end", values=(f.name, str(f.parent), _human_size(size), "Wartend"))
            self.local_files[iid] = f
            added += 1
        self.status.set(f"{added} Datei(en) hinzugefügt – insgesamt {len(self.local_files)}.")

    def _remove_selected(self):
        for iid in self.local_tree.selection():
            self.local_tree.delete(iid)
            self.local_files.pop(iid, None)

    def _clear_local(self):
        self.local_tree.delete(*self.local_tree.get_children())
        self.local_files.clear()

    def _convert_local(self):
        if self._busy():
            return
        items = [iid for iid in self.local_tree.get_children()
                 if self.local_tree.set(iid, "state") != "Fertig ✔"]
        if not items:
            messagebox.showinfo("Nichts zu tun", "Bitte zuerst Dateien hinzufügen.")
            return
        jobs = [(iid, self.local_files[iid]) for iid in items]
        out = None if self.same_folder.get() else Path(self.out_dir.get())
        self._start(self._local_worker, jobs, out, self.bitrate.get())

    def _local_worker(self, jobs, out, bitrate):
        ffmpeg = find_ffmpeg()
        ok = 0
        for n, (iid, path) in enumerate(jobs):
            self._emit("row", "local", iid, "Wandle um …")
            self._emit("status", f"Wandle um ({n + 1}/{len(jobs)}): {path.name}")
            try:
                dst = convert_to_mp3(
                    path, out, bitrate, ffmpeg=ffmpeg, cancel_event=self.cancel_event,
                    progress=lambda p, n=n: self._emit("progress", p, (n + p) / len(jobs)))
                ok += 1
                self._emit("row", "local", iid, "Fertig ✔")
                self._emit("log", f"✔ {path.name} → {dst}")
            except Cancelled:
                self._emit("row", "local", iid, "Abgebrochen")
                raise
            except ConversionError as e:
                self._emit("row", "local", iid, "Fehler ✖")
                self._emit("log", f"✖ {e}")
        return f"{ok} von {len(jobs)} Datei(en) umgewandelt."

    # ----------------------------------------------------------- Webseite
    def _scan(self):
        if self._busy():
            return
        url = self.url.get().strip()
        if not url:
            messagebox.showinfo("Webadresse fehlt", "Bitte eine Webadresse eingeben, z. B. https://example.com/musik")
            return
        self.web_tree.delete(*self.web_tree.get_children())
        self.web_links.clear()
        self.web_checked.clear()
        self._update_count()
        self._start(self._scan_worker, url, int(self.depth.get()), self.same_domain.get())

    def _scan_worker(self, url, depth, same_domain):
        self._emit("status", f"Durchsuche {url} …")
        links = scan_website(
            url, depth=depth, same_domain=same_domain,
            log=lambda m: self._emit("log", m),
            found=lambda link: self._emit("found", link),
            cancel_event=self.cancel_event)
        for i, link in enumerate(links):
            if self.cancel_event.is_set():
                break
            self._emit("status", f"Ermittle Dateigrößen ({i + 1}/{len(links)}) …")
            self._emit("progress", 0, (i + 1) / max(len(links), 1))
            fetch_size(link)
            self._emit("size", link)
        if not links:
            return "Keine Audio- oder Videodateien auf der Seite gefunden."
        return f"{len(links)} Mediendatei(en) gefunden. Bitte auswählen und umwandeln."

    def _add_web_row(self, link: MediaLink):
        iid = self.web_tree.insert("", "end", values=(
            UNCHECKED, link.name, link.kind, _human_size(link.size), link.title, ""))
        self.web_links[iid] = link
        if link.kind == "Audio":
            self.web_checked.add(iid)
            self.web_tree.set(iid, "check", CHECKED)
        if self.only_audio.get() and link.kind != "Audio":
            self.web_tree.detach(iid)
        self._update_count()

    def _refilter_web(self):
        for iid, link in self.web_links.items():
            show = not (self.only_audio.get() and link.kind != "Audio")
            if show:
                self.web_tree.reattach(iid, "", "end")
            else:
                self.web_tree.detach(iid)
                self._set_checked(iid, False)
        self._update_count()

    def _visible_web(self):
        return list(self.web_tree.get_children())

    def _set_checked(self, iid, value: bool):
        if value:
            self.web_checked.add(iid)
        else:
            self.web_checked.discard(iid)
        self.web_tree.set(iid, "check", CHECKED if value else UNCHECKED)

    def _on_web_click(self, event):
        if self.web_tree.identify_region(event.x, event.y) == "heading":
            if self.web_tree.identify_column(event.x) == "#1":
                visible = self._visible_web()
                self._check_all(not all(i in self.web_checked for i in visible))
            return
        iid = self.web_tree.identify_row(event.y)
        if iid and self.web_tree.identify_column(event.x) == "#1":
            self._set_checked(iid, iid not in self.web_checked)
            self._update_count()
            return "break"

    def _toggle_selected(self):
        for iid in self.web_tree.selection():
            self._set_checked(iid, iid not in self.web_checked)
        self._update_count()
        return "break"

    def _check_all(self, value: bool):
        for iid in self._visible_web():
            self._set_checked(iid, value)
        self._update_count()

    def _copy_link(self):
        sel = self.web_tree.selection()
        if sel:
            self.clipboard_clear()
            self.clipboard_append("\n".join(self.web_links[i].url for i in sel))
            self.status.set("Link(s) in die Zwischenablage kopiert.")

    def _update_count(self):
        total = len(self._visible_web())
        chosen = len([i for i in self.web_checked if i in self.web_links])
        self.web_count.set(f"{chosen} von {total} ausgewählt" if total else "")

    def _convert_web(self):
        if self._busy():
            return
        jobs = [(iid, self.web_links[iid]) for iid in self._visible_web() if iid in self.web_checked]
        if not jobs:
            messagebox.showinfo("Keine Auswahl", "Bitte mindestens eine Datei anhaken (Spalte ✓).")
            return
        self._start(self._web_worker, jobs, Path(self.out_dir.get()), self.bitrate.get(),
                    self.keep_downloads.get())

    def _web_worker(self, jobs, out, bitrate, keep):
        ffmpeg = find_ffmpeg()
        out.mkdir(parents=True, exist_ok=True)
        ok = 0
        with tempfile.TemporaryDirectory(prefix="mp3konverter_") as tmp:
            dl_dir = out / "Originale" if keep else Path(tmp)
            for n, (iid, link) in enumerate(jobs):
                share = 1 / len(jobs)
                self._emit("status", f"({n + 1}/{len(jobs)}) Lade herunter: {link.name}")
                self._emit("row", "web", iid, "Lädt …")
                try:
                    local = download(link.url, dl_dir, cancel_event=self.cancel_event, referer=link.source_page,
                                     progress=lambda p, n=n: self._emit("progress", p * 0.5, (n + p * 0.5) * share))
                    if local.suffix.lower() == ".mp3" and not keep:
                        dst = unique_path(out / local.name)
                        shutil.move(str(local), dst)
                    else:
                        self._emit("row", "web", iid, "Wandle um …")
                        self._emit("status", f"({n + 1}/{len(jobs)}) Wandle um: {local.name}")
                        dst = convert_to_mp3(
                            local, out, bitrate, ffmpeg=ffmpeg, cancel_event=self.cancel_event,
                            progress=lambda p, n=n: self._emit("progress", 0.5 + p * 0.5, (n + 0.5 + p * 0.5) * share))
                        if not keep:
                            local.unlink(missing_ok=True)
                    ok += 1
                    self._emit("row", "web", iid, "Fertig ✔")
                    self._emit("log", f"✔ {link.url} → {dst}")
                except Cancelled:
                    self._emit("row", "web", iid, "Abgebrochen")
                    raise
                except Exception as e:
                    self._emit("row", "web", iid, "Fehler ✖")
                    self._emit("log", f"✖ {link.name}: {e}")
        return f"{ok} von {len(jobs)} Datei(en) heruntergeladen und als MP3 gespeichert in {out}"

    # ----------------------------------------------------------- Hintergrundarbeit
    def _busy(self) -> bool:
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("Bitte warten", "Es läuft bereits ein Vorgang.")
            return True
        return False

    def _start(self, func, *args):
        self.cancel_event.clear()
        self._set_running(True)
        self.file_bar["value"] = 0
        self.total_bar["value"] = 0

        def run():
            try:
                result = func(*args)
                self._emit("done", result or "Fertig.")
            except Cancelled:
                self._emit("done", "Abgebrochen.")
            except Exception as e:
                self._emit("log", f"Fehler: {e}")
                self._emit("done", f"Fehler: {e}")

        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()

    def _set_running(self, running: bool):
        state = "disabled" if running else "normal"
        for b in (self.local_convert_btn, self.web_convert_btn, self.scan_btn):
            b.configure(state=state)
        self.cancel_btn.configure(state="normal" if running else "disabled")

    def _cancel(self):
        self.cancel_event.set()
        self.status.set("Breche ab …")

    def _emit(self, *event):
        self.events.put(event)

    def _poll_events(self):
        try:
            while True:
                kind, *data = self.events.get_nowait()
                if kind == "log":
                    self._log(data[0])
                elif kind == "status":
                    self.status.set(data[0])
                elif kind == "progress":
                    self.file_bar["value"], self.total_bar["value"] = data
                elif kind == "row":
                    tree = self.local_tree if data[0] == "local" else self.web_tree
                    if tree.exists(data[1]):
                        tree.set(data[1], "state", data[2])
                        tree.see(data[1])
                elif kind == "found":
                    self._add_web_row(data[0])
                elif kind == "size":
                    for iid, link in self.web_links.items():
                        if link is data[0]:
                            self.web_tree.set(iid, "size", _human_size(link.size))
                elif kind.startswith("rec_"):
                    if kind == "rec_sources":
                        self._show_sources(*data)
                    else:
                        self._on_rec_event(kind, data)
                elif kind == "done":
                    self._set_running(False)
                    self.status.set(data[0])
                    self._log(data[0])
                    self.file_bar["value"] = 0
        except queue.Empty:
            pass
        self.after(100, self._poll_events)

    def _log(self, msg: str):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _on_close(self):
        if self.recorder and self.recorder.running:
            if not messagebox.askyesno("Beenden?", "Die Aufnahme läuft noch. Aufnahme speichern und beenden?"):
                return
            self.recorder.stop()  # schließt die MP3-Datei sauber ab
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno("Beenden?", "Es läuft noch ein Vorgang. Trotzdem beenden?"):
                return
            self.cancel_event.set()
        self.destroy()


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
