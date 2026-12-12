"""Startpunkt der Windows-EXE.

`MP3-Konverter.exe --selftest <logdatei>` prüft ohne Fenster-Bedienung, ob das
mitgelieferte ffmpeg und die Oberfläche funktionieren (wird beim Bauen genutzt).
"""
import sys


def selftest(log_path: str) -> int:
    import subprocess
    import tempfile
    import traceback
    from pathlib import Path

    with open(log_path, "w", encoding="utf-8") as log:
        try:
            from mp3konverter.converter import convert_to_mp3, find_ffmpeg

            ffmpeg = find_ffmpeg()
            log.write(f"ffmpeg: {ffmpeg}\n")
            assert ffmpeg, "ffmpeg nicht gefunden"
            tmp = Path(tempfile.mkdtemp())
            src = tmp / "test.mp4"
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run([ffmpeg, "-y", "-loglevel", "error",
                            "-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10",
                            "-f", "lavfi", "-i", "sine=duration=2",
                            "-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(src)],
                           check=True, creationflags=flags)
            dst = convert_to_mp3(src, tmp / "out", "192k")
            log.write(f"MP3: {dst} ({dst.stat().st_size} Bytes)\n")
            assert dst.stat().st_size > 10000

            # Mitschneiden: Audio-Bibliothek muss in der EXE vollständig enthalten sein.
            # Fehlende Audiogeräte (z. B. auf dem Build-Server) sind kein Fehler.
            import threading

            result = {}

            def audio_check():
                try:
                    from mp3konverter.recorder import _soundcard, list_sources
                    _soundcard()
                    result["import"] = True
                    result["sources"] = [s.label for s in list_sources()]
                except Exception as e:  # noqa: BLE001
                    result["error"] = repr(e)

            t = threading.Thread(target=audio_check)
            t.start()
            t.join(30)
            log.write(f"Audio: {result}\n")
            assert result.get("import"), "Audio-Bibliothek (soundcard) fehlt in der EXE"

            from mp3konverter.gui import App, DND_FILES
            app = App()
            app.update()
            log.write(f"Oberfläche OK, Drag & Drop: {DND_FILES is not None}\n")
            app.destroy()
            log.write("SELFTEST OK\n")
            return 0
        except Exception:
            log.write(traceback.format_exc())
            return 1


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        sys.exit(selftest(sys.argv[2]))
    from mp3konverter.gui import main

    main()
