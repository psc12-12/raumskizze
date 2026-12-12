# Raumskizze

Raumplaner mit Rollo-Steuerung für Home Assistant.

- `raumskizze.html` – kleiner Lader, kommt nach `/config/www/raumskizze.html`. Holt bei jedem Öffnen die aktuelle App von GitHub (umgeht den Zwischenspeicher von Home Assistant).
- `raumskizze-app.html` – die eigentliche App.
- `homeassistant/raumskizze.yaml` – Paket mit dem Skript „Raumskizze aktualisieren“ (lädt den Lader nach `/config/www/`).

## MP3-Konverter

Eigenständiges Programm im Ordner [`mp3-konverter/`](mp3-konverter/README.md): wandelt Video- und Musikdateien in MP3 um und durchsucht Webseiten nach Musikdateien.
