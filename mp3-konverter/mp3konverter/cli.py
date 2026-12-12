"""Kommandozeile: python -m mp3konverter --cli ..."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from .converter import BITRATES, ConversionError, collect_media_files, convert_to_mp3, find_ffmpeg
from .scanner import download, scan_website


def _bar(p: float):
    sys.stdout.write("\r  [%-30s] %3d%%" % ("#" * int(p * 30), p * 100))
    sys.stdout.flush()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="mp3konverter --cli",
                                 description="Audio-/Videodateien in MP3 umwandeln oder Webseiten nach Musik durchsuchen.")
    ap.add_argument("pfade", nargs="*", help="Dateien oder Ordner zum Umwandeln")
    ap.add_argument("-o", "--ziel", help="Zielordner (Standard: Ordner der Quelldatei)")
    ap.add_argument("-b", "--bitrate", default="192k", choices=BITRATES)
    ap.add_argument("-u", "--url", help="Webseite nach Audio-/Videodateien durchsuchen")
    ap.add_argument("-t", "--tiefe", type=int, default=0, help="Suchtiefe für --url (Standard 0)")
    ap.add_argument("-a", "--alle", action="store_true", help="bei --url alle Funde ohne Rückfrage umwandeln")
    args = ap.parse_args(argv)

    if not find_ffmpeg():
        print("ffmpeg wurde nicht gefunden (siehe README).", file=sys.stderr)
        return 2

    if args.url:
        links = scan_website(args.url, depth=args.tiefe, log=print)
        if not links:
            print("Keine Mediendateien gefunden.")
            return 1
        for i, l in enumerate(links, 1):
            print(f"{i:3d}. [{l.kind}] {l.name}  {l.title}")
        if args.alle:
            chosen = links
        else:
            ans = input("Nummern wählen (z. B. 1,3,5-7 oder 'alle'): ").strip().lower()
            if ans in ("alle", "a", "*"):
                chosen = links
            else:
                idx: set[int] = set()
                for part in ans.replace(" ", "").split(","):
                    if "-" in part:
                        a, b = part.split("-", 1)
                        idx.update(range(int(a), int(b) + 1))
                    elif part:
                        idx.add(int(part))
                chosen = [links[i - 1] for i in sorted(idx) if 1 <= i <= len(links)]
        out = Path(args.ziel or ".")
        ok = 0
        with tempfile.TemporaryDirectory() as tmp:
            for l in chosen:
                print(f"↓ {l.url}")
                try:
                    local = download(l.url, tmp, progress=_bar, referer=l.source_page)
                    print()
                    dst = convert_to_mp3(local, out, args.bitrate, progress=_bar)
                    print(f"\n  ✔ {dst}")
                    ok += 1
                except Exception as e:
                    print(f"\n  ✖ {e}")
        print(f"{ok} von {len(chosen)} fertig.")
        return 0 if ok == len(chosen) else 1

    files = collect_media_files(args.pfade)
    if not files:
        ap.print_help()
        return 1
    ok = 0
    for f in files:
        print(f"♪ {f}")
        try:
            dst = convert_to_mp3(f, args.ziel, args.bitrate, progress=_bar)
            print(f"\n  ✔ {dst}")
            ok += 1
        except ConversionError as e:
            print(f"\n  ✖ {e}")
    print(f"{ok} von {len(files)} Datei(en) umgewandelt.")
    return 0 if ok == len(files) else 1


if __name__ == "__main__":
    sys.exit(main())
