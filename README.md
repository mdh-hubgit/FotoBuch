# Fotobuch Studio

Lokale Web-App für druckfertige Fotobücher im CEWE-Format **21 × 21 cm, Hardcover**.
Gestaltung im Browser, Export als druckfertige PDFs und als HTML5-Flipbook.

## Funktionen

- **Foto über die Doppelseite** (`hero`): ein Bild randabfallend über 420 × 210 mm.
- **Zwei Fotos pro Seite** (`duo`) und **vier Fotos pro Seite** (`quad`).
- **Zwei Fotos im Bildformat**: Quadrat, 4:3 oder 16:9, diagonal angeordnet und
  auf der rechten Seite spiegelbildlich; zusätzlich das klassische Hochformat.
- **Foto als Spread-Hintergrund** (`background`) mit frei platzierbaren Overlay-Fotos.
- **Freier Text**: beliebige Position, Größe, Schrift, Farbe, Ausrichtung, fett/kursiv.
- **Freie Bildfelder**: leeres Rechteck auf einer Seite einfügen, frei ziehen und mit Griffen
  in der Größe einstellen (max. 5 pro Seite). Foto als Ausschnitt (cropped) oder komplett
  sichtbar anzeigen.
- Bildausschnitt per Zoom und Fokuspunkt, effektive dpi-Anzeige.
- Cover-Gestaltung mit Rückseite, Rücken, Vorderseite, Titel und Barcode-Freifläche.
- Autosave, Undo/Redo, Preflight und Export-Fortschritt.
- CEWE-Preset: 21 × 21 cm, 26–202 Seiten in 4er-Schritten, 3 mm Beschnitt, sRGB, PDF 1.3.
- Bestehende Bücher im alten 30 × 30 cm-Format bleiben als Legacy-Preset weiterhin
  öffnungs- und exportierbar; neue Bücher werden nur noch in 21 × 21 cm angeboten.
- **Bibliothek**: Bücher liegen in selbstständigen Ordnern, standardmäßig unter
  `~/Fotobuecher`; beim Anlegen kann ein beliebiger Ordner gewählt werden.
- **Flipbook-Export**: blätterbares HTML5-Buch als ZIP, offline auf Android, iPad
  und am Computer.

## AppImage (empfohlen)

`dist/Fotobuch-Studio-1.1.2-x86_64.AppImage` doppelklicken. Die App startet einen
lokalen Server auf einem freien Loopback-Port und öffnet den Standardbrowser.
Es wird kein System-Python und kein Terminal benötigt.

- Linux x86_64 mit FUSE 2. Falls FUSE fehlt:
  `./Fotobuch-Studio-1.1.2-x86_64.AppImage --appimage-extract-and-run`
- Browser: Firefox, Chromium oder Chrome.
- Der native Ordnerdialog nutzt `kdialog` oder `zenity`; fehlen beide, kann der
  Pfad im Dialog manuell eingegeben werden.
- „Beenden“ im Editor beendet Server und App; alternativ das Browserfenster
  schließen und die App per Signal beenden.

### AppImage selbst bauen

Voraussetzungen: Python ≥ 3.11, Node ≥ 20 (oder pnpm), `pyinstaller` und
`appimagetool`. Letzteres liegt unter `desktop/tools/appimagetool` (siehe
`scripts/build_appimage.sh`).

```bash
.venv/bin/pip install -r backend/requirements-build.txt
bash scripts/build_appimage.sh
```

Das Skript baut Frontend und PyInstaller-Bundle und erzeugt
`dist/Fotobuch-Studio-<Version>-x86_64.AppImage`.

## Entwicklung starten

Voraussetzungen: Python ≥ 3.11, Node ≥ 20 (oder pnpm mit verwalteter Node-Version).

```bash
# einmalig
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd frontend && pnpm install && cd ..

# Backend (Terminal 1)
.venv/bin/uvicorn backend.app.main:app --reload --port 8000

# Frontend (Terminal 2)
cd frontend && pnpm dev
```

Editor: <http://127.0.0.1:5173> · API: <http://127.0.0.1:8000/api/health>

Für den Produktionsbetrieb `cd frontend && pnpm build`; FastAPI liefert dann
`frontend/dist` unter <http://127.0.0.1:8000> aus.

## Arbeitsablauf

1. **Neues Fotobuch** anlegen: Titel, Preset, Seitenzahl und Speicherort.
   Standard ist `~/Fotobuecher`, alternativ ein eigener Ordner (z. B. neben den
   Urlaubsfotos). Fotos werden in den Buchordner kopiert.
2. Fotos über die Ablage unten importieren (JPG, PNG, WEBP, TIFF, BMP).
3. Spread wählen, Layout anwenden, Fotos per Drag & Drop zuweisen.
   Seiten lassen sich in der Seitenleiste bzw. im Reiter **Seite** in 4er-Blöcken
   einfügen und löschen; die erste und die letzte Seite bleiben erhalten.
4. Bildausschnitt im Reiter **Bild** justieren, Texte im Reiter **Text** platzieren.
5. **Prüfung** ausführen; Fehler beheben, Warnungen bewerten. Fehler blockieren
   den Druck-Export.
6. **Export** starten:
   - **Druckdateien für CEWE** → ZIP mit `inside.pdf`, `cover.pdf`, `preflight.json`.
   - **Flipbook (HTML5)** → ZIP mit `index.html`, Seitenbildern und Vorlagen.
7. Druck-PDFs bei CEWE hochladen oder das Flipbook-ZIP entpacken und
   `index.html` öffnen.

Eine Demo mit allen fünf Layouts erzeugt:

```bash
.venv/bin/python scripts/seed_demo.py
# optional: --parent-dir /pfad/zu/Fotobuecher
```

Bestehende Buchordner lassen sich über **Ordner hinzufügen** in die Bibliothek
aufnehmen. Wird ein Ordner verschoben, zeigt die Projektliste „Ordner fehlt“ und
bietet **Ordner suchen** an. Entfernen aus der Bibliothek löscht keine Dateien.

## Datenablage

- Standardordner für Bücher: `~/Fotobuecher` (per Umgebungsvariable
  `FOTOBOOK_BOOKS_DIR` änderbar).
- Bibliotheksindex: `~/.local/share/fotobuch-studio/library.json`.
- Einstellungen: `~/.config/fotobuch-studio/settings.json`.
- Cache: `~/.cache/fotobuch-studio/`.
- Jeder Buchordner ist selbstständig: `project.json`, `photos/`, `thumbnails/`,
  `exports/`, `photos.json`. Der Ordner kann kopiert oder verschoben werden;
  danach in der App neu verknüpfen.
- Alte Projekte aus `projects/` im Programmordner werden beim ersten Start
  automatisch in die Bibliothek übernommen.

## CEWE-Hinweise

Die Werte stammen aus der CEWE-Anleitung „CEWE FOTOBUCH mit Adobe® InDesign® gestalten“
und der CEWE-Produktseite (Stand 30.11.2026):

- Innenseiten: 210 × 210 mm Endformat, 3 mm Beschnitt (216 × 216 mm Medium), sRGB,
  PDF 1.3, Schriften eingebettet.
- 300 dpi empfohlen, 90 dpi Minimum.
- Erste Innenseite rechts, letzte Seite links; Seitenzahl ab 26 in 4er-Schritten.
- Cover: 10–15 mm Umschlagzugabe (hier 15 mm angenommen), Barcode-Fläche freihalten.

**Format:** 21 × 21 cm (210 × 210 mm), entsprechend dem aktuellen quadratischen
CEWE-Fotobuch (ca. 21 × 21 cm). Vor dem Druck das exakte Produktformat im
CEWE-Vorlagen-Generator prüfen.

**Nicht offiziell belegt:** Die Rückenbreite wird geschätzt (Papierstärke × Seiten/2 +
Deckelzugabe). Vor dem Druck mit dem CEWE-Vorlagen-Generator abgleichen und in der App
unter **Cover → Rückenbreite** überschreiben. CEWE ergänzt produktionsseitig eine weiße
Doppelseite mit Barcode.

## Tests

```bash
.venv/bin/python -m pytest -q backend/tests
cd frontend && pnpm build
```
