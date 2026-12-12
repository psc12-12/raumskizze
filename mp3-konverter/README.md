# MP3-Konverter

Wandelt alle gängigen **Video- und Musikdateien in MP3** um und kann **Webseiten nach Musik- und Videodateien durchsuchen** – die Funde werden als Liste angezeigt, du hakst an, was du willst, und das Programm lädt die Dateien herunter und speichert sie als MP3.

## Funktionen

**Reiter „Dateien umwandeln“**
- Dateien oder ganze Ordner (mit Unterordnern) hinzufügen
- Video: MP4, MKV, AVI, MOV, WMV, FLV, WEBM, M4V, MPG/MPEG, 3GP, TS/MTS/M2TS, VOB, OGV, …
- Audio: WAV, FLAC, AAC, M4A, OGG, OPUS, WMA, AIFF, APE, AMR, AC3, WV, … (auch MP3 → MP3 mit anderer Bitrate)
- Qualität wählbar (96–320 kbit/s), Titel/Interpret usw. werden übernommen
- Speichern in einem Zielordner oder neben der Quelldatei; vorhandene Dateien werden nie überschrieben (`lied (1).mp3`)

**Reiter „Webseite durchsuchen“**
- Webadresse eingeben → **Durchsuchen**
- Findet Links auf Mediendateien, `<audio>`/`<video>`/`<source>`, eingebettete Player-Daten (`og:audio`), und Dateiadressen in Skripten/Playlisten
- Suchtiefe 0–3: auch verlinkte Unterseiten durchsuchen (wahlweise nur gleiche Domain)
- Liste mit Typ, Größe und Linktext; Audio ist vorausgewählt; Häkchen per Klick in die ✓-Spalte, Leertaste oder „Alle/Keine auswählen“
- **Auswahl laden & in MP3 umwandeln** – optional die Originaldateien behalten (Unterordner `Originale`)

**Reiter „Mitschneiden“**
- Nimmt auf, was gerade über Lautsprecher/Kopfhörer läuft („Systemklang“), oder ein Mikrofon/Line-In – und speichert direkt als MP3
- Startet auf Wunsch erst, wenn Ton kommt, und beginnt bei einer Pause (einstellbar, z. B. 2 s) automatisch einen neuen Titel – so wird aus einer Playlist eine Datei pro Lied
- Pegelanzeige, Laufzeit, Knopf „Neuer Titel“ zum Trennen von Hand
- **Werbung aussortieren** (an, Standard 60 s): Abschnitte, die kürzer als die eingestellte Grenze sind, landen im Unterordner `Aussortiert` (`… - kurz 01.mp3`) statt bei den Liedern; die Lieder werden lückenlos weiter nummeriert. Funktioniert, wenn vor und nach der Werbung eine kurze Pause ist. Versehentlich aussortierte Stücke holt **„Markierte zurückholen“** wieder in den Zielordner.
- Ohne Werbefilter werden Teile unter 20 Sekunden nicht abgetrennt (z. B. leise Stellen im Lied); bei Bedarf die Stille-Grenze (dB) anpassen
- Tipp: Andere Programme mit Hinweistönen (Chat, E-Mail) während der Aufnahme stummschalten – sie würden sonst mit aufgenommen.

Fortschrittsanzeige pro Datei und gesamt, Protokoll und Abbrechen-Knopf.

> Gefunden werden nur Dateien, die die Seite direkt verlinkt oder einbettet. Streaming-Dienste (YouTube, Spotify …) werden bewusst nicht unterstützt. Bitte nur Inhalte herunterladen, für die du die Rechte hast.

## Windows: fertiges Programm (empfohlen)

- **[MP3-Konverter-Setup.exe herunterladen](https://github.com/psc12-12/raumskizze/releases/download/mp3-konverter/MP3-Konverter-Setup.exe)** → doppelklicken → installiert ohne Administratorrechte, mit Verknüpfung im Startmenü und auf dem Desktop. Deinstallieren über *Einstellungen → Apps*.
- Oder ohne Installation: **[MP3-Konverter-portable.zip](https://github.com/psc12-12/raumskizze/releases/download/mp3-konverter/MP3-Konverter-portable.zip)** entpacken und im Ordner `MP3-Konverter.exe` starten (den Ordner `_internal` daneben lassen).

Kein Python nötig, ffmpeg ist eingebaut. Jede Version wird von GitHub Actions auf Windows aus diesem Quelltext gebaut, getestet und mit **Windows Defender geprüft**.

**Warnungen beim Herunterladen/Starten:** Das Programm ist nicht digital signiert (ein Zertifikat kostet jährlich Geld). Deshalb kann Windows SmartScreen „Der Computer wurde durch Windows geschützt“ melden → *Weitere Informationen → Trotzdem ausführen*. Meldet ein Virenscanner einen Fund, ist das bei mit PyInstaller gebauten Programmen meist ein Fehlalarm; du kannst die Datei auf [virustotal.com](https://www.virustotal.com) prüfen lassen und sie bei Microsoft als Fehlalarm melden: <https://www.microsoft.com/de-de/wdsi/filesubmission>.

Selbst bauen auf einem Windows-PC mit Python: Doppelklick auf `build_windows\build.bat` (für das Setup zusätzlich [Inno Setup](https://jrsoftware.org/isinfo.php) installieren).

## Installation (ohne EXE, alle Systeme)

1. **Python 3.9 oder neuer** installieren – https://www.python.org/downloads/
   (Windows: beim Installieren „Add Python to PATH“ anhaken.)
2. **ffmpeg** bereitstellen – eine der Möglichkeiten:
   - Windows: `winget install ffmpeg` · macOS: `brew install ffmpeg` · Linux: `sudo apt install ffmpeg`
   - oder `ffmpeg.exe` einfach in diesen Ordner legen
   - oder `pip install imageio-ffmpeg` (bringt ffmpeg mit)
3. Für „Mitschneiden“: `pip install soundcard numpy` (unter Linux nutzt es PulseAudio/PipeWire).
4. Optional: `pip install tkinterdnd2` – dann kannst du Dateien per Drag & Drop in die Liste ziehen.
   Linux braucht ggf. noch `sudo apt install python3-tk`.

## Starten

- **Windows:** Doppelklick auf `MP3-Konverter starten.bat`
- **Alle Systeme:** `python start.py` (oder `python -m mp3konverter`)

### Kommandozeile

```bash
# Dateien/Ordner umwandeln
python -m mp3konverter --cli video.mp4 musik/ -o mp3s -b 256k

# Webseite durchsuchen und Auswahl per Nummer treffen
python -m mp3konverter --cli --url https://example.com/musik -o mp3s
```

## Tests

```bash
pip install pytest
python -m pytest tests
```
