"""Startet den MP3-Konverter (Doppelklick oder: python start.py)."""
import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
runpy.run_module("mp3konverter", run_name="__main__")
