@echo off
rem Baut dist\MP3-Konverter.exe (eine einzelne Datei, ffmpeg ist eingebaut).
rem Voraussetzung: Python 3.9+ fuer Windows. Aufruf: Doppelklick oder build_windows\build.bat
setlocal
cd /d "%~dp0\.."
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")

%PY% -m pip install --upgrade pyinstaller imageio-ffmpeg tkinterdnd2 soundcard numpy || goto :error
%PY% -c "import imageio_ffmpeg, shutil; shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), r'build_windows\ffmpeg.exe')" || goto :error

%PY% -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name MP3-Konverter ^
  --icon "%CD%\build_windows\icon.ico" ^
  --add-binary "%CD%\build_windows\ffmpeg.exe;." ^
  --add-data "%CD%\build_windows\icon.ico;." ^
  --collect-all tkinterdnd2 ^
  --exclude-module imageio_ffmpeg ^
  --paths "%CD%" ^
  --distpath dist --workpath build --specpath build ^
  build_windows\app.py || goto :error

echo.
echo Fertig: %CD%\dist\MP3-Konverter.exe
if "%CI%"=="" pause
exit /b 0

:error
echo.
echo Build fehlgeschlagen.
if "%CI%"=="" pause
exit /b 1
