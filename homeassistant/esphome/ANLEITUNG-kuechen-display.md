# Küchen-Display (ESP32-S3-BOX-3) einrichten

Datei: `kuechen-display.yaml` (im selben Ordner)

## Was das Display kann
- **Seite 1 – Start:** Uhrzeit, Datum, Wetter-Symbol, Außentemperatur, nächster Abfalltermin
- **Seite 2 – Haus:** PV-Leistung, Hausverbrauch, Puffer-Ladung, Kesseltemperatur
- **Seite 3 – Küche:** Rollo Küche (1 Sekunde drücken = auf/zu), Timer-Hilfe
- **Sprachassistent:** „Okay Nabu …“ → nutzt deinen Home-Assistant-Assistenten (Gemini)
- **Küchentimer:** „Okay Nabu, stell einen Timer auf 10 Minuten“ → Countdown + Balken unten, Alarm am Ende
- Antippen = nächste Seite · nach 60 s ohne Berühren zurück zur Startseite
- Taste oben links = klingelnden Timer stoppen

## 1. ESPHome in Home Assistant installieren
Einstellungen → **Add-ons** → **Add-on-Store** → „**ESPHome Device Builder**“ → Installieren → Starten → „In Seitenleiste anzeigen“ einschalten.

## 2. WLAN eintragen
ESPHome öffnen → oben rechts **⋮ → Secrets** und eintragen:
```yaml
wifi_ssid: "DeinWLAN-Name"
wifi_password: "DeinWLAN-Passwort"
```
→ Speichern.

## 3. Gerät anlegen
1. **+ New Device** → **Continue** → Name `kuechen-display` → **ESP32-S3** wählen → **Skip** (nicht installieren).
2. Beim neuen Gerät **Edit** → den gesamten Inhalt löschen → Inhalt von `kuechen-display.yaml` einfügen → **Save**.

## 4. Entitäten anpassen (wichtig)
Ganz oben unter `substitutions:` stehen die Home-Assistant-Namen. Prüfe jede ID in HA
(Einstellungen → Geräte & Dienste → **Entitäten** → suchen → antippen → ⚙ → Entitäts-ID):

| Eintrag | Was |
|---|---|
| `ha_aussen_temp` | Außentemperatur (deine Temperaturstation) |
| `ha_wetter` | Wetterdienst, z. B. `weather.forecast_home` |
| `ha_abfall` | Abfall-Sensor der Waste Collection Schedule (Text wie „Biomüll morgen“) |
| `ha_pv` | PV-Leistung gesamt (W) |
| `ha_haus` | Hausverbrauch (W) |
| `ha_puffer` | Puffer-Ladezustand (%) |
| `ha_kessel` | Kesseltemperatur |
| `ha_rollo_kueche` | Rollo Küche (`cover.…`) |

Eine falsche ID macht nichts kaputt – dort steht dann „–“.

## 5. Das erste Mal per USB aufspielen
1. Box mit **USB-C-Datenkabel** an den **PC** anschließen (Chrome oder Edge verwenden).
2. In ESPHome beim Gerät **Install** → **Plug into this computer** → Port wählen.
3. Der erste Bau dauert 10–20 Minuten. Danach startet die Box neu und verbindet sich mit dem WLAN.

Alle weiteren Änderungen gehen dann drahtlos: **Install → Wirelessly**.

## 6. In Home Assistant hinzufügen
Einstellungen → Geräte & Dienste → oben erscheint „**ESPHome: Küchen-Display gefunden**“ → **Konfigurieren** → Bereich **Küche**.

**Damit das Rollo über das Display schaltet:** Geräte & Dienste → ESPHome → Küchen-Display → **Konfigurieren** (Zahnrad) →
„**Gerät darf Home-Assistant-Aktionen ausführen**“ einschalten.

**Sprachassistent wählen:** Gerät „Küchen-Display“ öffnen → *Assistent* → deinen Gemini-Assistenten auswählen.

## Tipps
- **Weckwort ändern:** Gerät in HA → „Wake word“ (Okay Nabu / Hey Jarvis / Hey Mycroft).
- **Helligkeit:** Gerät in HA → „Screen“ (Licht) – lässt sich auch per Automatisierung nachts dimmen.
- **Mikrofon aus:** Gerät in HA → „Mute“ → oben rechts erscheint ein rotes Mikrofon-Symbol.
- Wenn die Box „Kein Home Assistant“ zeigt: Schritt 6 erledigen bzw. prüfen, ob HA läuft.
