@echo off
rem Baut den MP3-Konverter fuer Windows:
rem   dist\MP3-Konverter\MP3-Konverter.exe   (Programmordner, ffmpeg eingebaut)
rem   dist\MP3-Konverter-portable.zip        (derselbe Ordner als ZIP)
rem   dist\MP3-Konverter-Setup.exe           (Installationsprogramm, falls Inno Setup installiert ist)
rem Voraussetzung: Python 3.9+ fuer Windows. Aufruf: Doppelklick oder build_windows\build.bat
setlocal
cd /d "%~dp0\.."
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")

%PY% -m pip install --upgrade pip wheel setuptools || goto :error
rem PyInstaller mit selbst kompiliertem Startcode (Bootloader) installieren - das vermeidet die
rem meisten Fehlalarme von Virenscannern. Braucht einen C-Compiler (Visual Studio Build Tools);
rem ohne Compiler wird die normale Version genommen.
set "PYINSTALLER_COMPILE_BOOTLOADER=1"
%PY% -m pip install --force-reinstall --no-cache-dir --no-binary pyinstaller pyinstaller || (
  echo Bootloader konnte nicht kompiliert werden - nehme die Standardversion.
  %PY% -m pip install --upgrade pyinstaller || goto :error
)
set "PYINSTALLER_COMPILE_BOOTLOADER="
%PY% -m pip install --upgrade imageio-ffmpeg tkinterdnd2 soundcard numpy || goto :error
%PY% -c "import imageio_ffmpeg, shutil; shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), r'build_windows\ffmpeg.exe')" || goto :error

%PY% -m PyInstaller --noconfirm --clean --onedir --windowed ^
  --name MP3-Konverter ^
  --icon "%CD%\build_windows\icon.ico" ^
  --version-file "%CD%\build_windows\version_info.txt" ^
  --add-binary "%CD%\build_windows\ffmpeg.exe;." ^
  --add-data "%CD%\build_windows\icon.ico;." ^
  --collect-all tkinterdnd2 ^
  --exclude-module imageio_ffmpeg ^
  --noupx ^
  --paths "%CD%" ^
  --distpath dist --workpath build --specpath build ^
  build_windows\app.py || goto :error

if exist dist\MP3-Konverter-portable.zip del dist\MP3-Konverter-portable.zip
powershell -NoProfile -Command "Compress-Archive -Path 'dist\MP3-Konverter' -DestinationPath 'dist\MP3-Konverter-portable.zip'" || goto :error

set "ISCC="
for %%I in (iscc.exe) do if not "%%~$PATH:I"=="" set "ISCC=%%~$PATH:I"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if defined ISCC (
  "%ISCC%" /Q build_windows\installer.iss || goto :error
) else (
  echo Inno Setup nicht gefunden - Installationsprogramm wird uebersprungen.
)

echo.
echo Fertig:
echo   %CD%\dist\MP3-Konverter\MP3-Konverter.exe
echo   %CD%\dist\MP3-Konverter-portable.zip
if defined ISCC echo   %CD%\dist\MP3-Konverter-Setup.exe
if "%CI%"=="" pause
exit /b 0

:error
echo.
echo Build fehlgeschlagen.
if "%CI%"=="" pause
exit /b 1
