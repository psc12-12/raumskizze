# Raumskizze

Raumplaner mit Rollo-Steuerung für Home Assistant.

- `raumskizze.html` – kleiner Lader, kommt nach `/config/www/raumskizze.html`. Holt bei jedem Öffnen die aktuelle App von GitHub (umgeht den Zwischenspeicher von Home Assistant).
- `raumskizze-app.html` – die eigentliche App.
- `homeassistant/raumskizze.yaml` – Paket mit dem Skript „Raumskizze aktualisieren“ (lädt den Lader nach `/config/www/`).
