# Fotobuch Studio — Architektur & Vertrag

Lokale Web-App zum Gestalten und Exportieren eines CEWE-Fotobuchs (21 × 21 cm, Hardcover).
Backend: Python 3.14, FastAPI, Pillow, ReportLab, pikepdf.
Frontend: React 19 + TypeScript + Vite, reines CSS.

Das frühere 30 × 30 cm-Format bleibt als **Legacy-Preset** für bestehende Bücher
ladbar, wird aber für neue Bücher nicht mehr angeboten.

## Verzeichnisse

```
backend/app/            FastAPI, Modelle, Library, Bildimport, Vorschau, Export
backend/presets/        Anbieter-Presets als JSON
backend/assets/         Schriften (Liberation), sRGB.icc, Flipbook-Vorlage
backend/tests/          pytest
frontend/src/           React-Editor
desktop/                AppImage-Einstiegspunkt, PyInstaller-Spec, Icon
scripts/                Demo-Seed und AppImage-Build
docs/                   dieser Vertrag
dist/                   gebaute AppImages (nicht einchecken)
```

Laufzeitdaten liegen außerhalb des Programmordners (XDG, siehe
„Bibliothek und Datenablage“). Der Buchordner ist selbstständig und kann
kopiert oder verschoben werden.

## Koordinatensystem

- Alle Rechtecke sind `(x0, y0, x1, y1)` in **Millimetern**, Ursprung oben links, y nach unten.
- Eine Doppelseite ist **420 × 210 mm** (2 × 200 mm Trim) im aktuellen 21 × 21 cm-Preset.
- Beschnitt: 3 mm außen, also Spread-Bereich `(-3, -3, 423, 213)`.
- Linke Seite: `x = 0..210`, rechte Seite: `x = 210..420`.
- Seitenexport: Seitenkoordinate = Spread-Koordinate − Seitenoffset (0 bzw. 210).
- **Seite 1 ist rechts (Recto)**, die letzte Seite ist links. Der erste Spread hat `left_page = null`,
  der letzte `right_page = null`. Mittlere Spreads haben beide Seiten.
- Seitenzahl N: `26 <= N <= 202`, `N % 4 == 2` (26, 30, 34, …).
- Seitenverwaltung: Einfügen und Löschen erfolgen in **4er-Blöcken** (zwei Spreads), damit
  Raster und Seitenzahl gültig bleiben. Eingefügt wird nach einem Spread; gelöscht werden
  nur komplette mittlere Spreads. Seite 1 und die letzte Seite bleiben immer erhalten.
- Die konkreten Maße kommen aus dem Preset (`trim_mm`, `bleed_mm`); Legacy-Bücher
  verwenden weiterhin 300 × 300 mm und werden mit denselben Formeln gerendert.

## Datenmodell (JSON, Pydantic)

```jsonc
{
  "schema_version": 1,
  "id": "sommer-2026-a1b2c3",
  "title": "Sommer 2026",
  "preset_id": "cewe-fotobuch-21x21-hardcover",
  "page_count": 26,
  "created_at": "2026-11-30T19:00:00Z",
  "updated_at": "2026-11-30T19:00:00Z",
  "spine_override_mm": null,
  "spreads": [
    {
      "id": "s000",
      "left_page": null,
      "right_page": 1,
      "page_layouts": { "left": "blank", "right": "single" },
      "spread_layout": "none",
      "slots": [
        {
          "id": "sl0001",
          "rect": [220, 10, 410, 200],
          "photo_id": null,
          "zoom": 1.0,
          "focus_x": 0.5,
          "focus_y": 0.5,
          "role": "photo",
          "fit": "cover"
        }
      ],
      "texts": []
    }
  ],
  "cover": {
    "front_photo_id": null,
    "back_photo_id": null,
    "spine_photo_id": null,
    "background_photo_id": null,
    "title": "Sommer 2026",
    "subtitle": "",
    "spine_text": "",
    "title_color": "#ffffff",
    "text_color": "#ffffff"
  }
}
```

- `slots` liegen immer in **Spread-Koordinaten**, auch wenn sie nur eine Seite bedecken.
- `role`: `"photo"`, `"background"` oder `"free"` (frei platziertes Bildfeld, max. 5 pro Seite).
  Hintergründe werden zuerst, freie Felder zuletzt gezeichnet.
- `fit`: `"cover"` (Ausschnitt/cropped, Standard) oder `"contain"` (ganzes Foto sichtbar,
  Letterbox bleibt transparent). Gilt für alle Slots, wirkt bei `free` am häufigsten.
- `texts` liegen ebenfalls in Spread-Koordinaten; freie Platzierung.
- `page_layouts` ist UI-Metadaten; die tatsächlichen Slots sind die Wahrheit.
- `spread_layout`: `"none" | "hero" | "background"` (UI-Status).

### TextElement

```jsonc
{
  "id": "t0001",
  "rect": [40, 175, 280, 200],
  "content": "Am Meer",
  "font": "serif",          // "sans" | "serif"
  "size_pt": 24,
  "line_height": 1.3,
  "color": "#111111",
  "align": "left",          // left | center | right
  "valign": "top",          // top | middle | bottom
  "weight": "normal",       // normal | bold
  "italic": false
}
```

## Layout-Vorlagen

Seitenvorlagen (`scope: "page"`) werden auf die linke oder rechte Seite angewendet.
Ihre Rects sind **seitenlokal** (0..200) und werden beim Anwenden um 0 bzw. 200
verschoben. Die Vorlagen werden im Backend aus `trim_mm` erzeugt; dadurch gelten
für Legacy-Bücher automatisch die alten 300-mm-Maße.

| ID | Name | Slots (seitenlokal, 21 × 21 cm) |
|---|---|---|
| `blank` | Leer | keine |
| `single` | 1 Foto | `[10,10,200,200]` |
| `duo_square` | 2 Fotos · Quadrat | `[10,10,100,100]`, `[110,110,200,200]` (1:1, diagonal) |
| `duo_43` | 2 Fotos · 4:3 | `[10,10,130,100]`, `[80,110,200,200]` (4:3, diagonal) |
| `duo_169` | 2 Fotos · 16:9 | `[10,10,170,100]`, `[40,110,200,200]` (16:9, diagonal) |
| `duo` | 2 Fotos · Hochformat | `[10,10,100,200]`, `[110,10,200,200]` |
| `quad` | 4 Fotos | `[10,10,100,100]`, `[110,10,200,100]`, `[10,110,100,200]`, `[110,110,200,200]` |

Die drei Standardformate sind diagonal angeordnet: linke Seite oben links und unten
rechts, rechte Seite spiegelbildlich oben rechts und unten links (`mirror` im
Layout). Die Vorschau zeigt die linke Seite.

Spread-Vorlagen (`scope: "spread"`):

| ID | Name | Verhalten |
|---|---|---|
| `hero` | Foto auf Doppelseite | ersetzt alle Slots durch einen Slot `[-3,-3,423,213]` (randabfallend) |
| `background` | Foto als Hintergrund | entfernt vorhandene `background`-Slots, fügt `[-3,-3,423,213]` mit `role:"background"` hinzu; Overlay-Slots bleiben |

Beim Anwenden einer Seitenvorlage werden vorhandene Fotos der Seite in Reihenfolge auf die neuen
Slots verteilt; überzählige Slots bleiben leer. Texte bleiben unberührt.

## CEWE-Preset

`backend/presets/cewe-fotobuch-21x21-hardcover.json`:

- Trim 210 × 210 mm, Beschnitt 3 mm, Sicherheitsabstand 5 mm, Bundsteg 10 mm.
- 26–202 Seiten, Schrittweite 4, `page_count % 4 == 2`.
- **sRGB**, PDF 1.3, Schriften eingebettet, 300 dpi empfohlen, 90 dpi Minimum.
- Erste Seite rechts, letzte Seite links.
- Cover: Umschlagzugabe 15 mm; Rückenbreite aus Formel + Override.
- Barcode-Fläche auf der Rückseite freihalten.

`backend/presets/cewe-fotobuch-xl-30x30-hardcover.json` bleibt mit `"legacy": true`
erhalten. Es erscheint nicht mehr im Anlege-Dialog, wird aber für bestehende
Projekte weiterhin geladen und mit 300 × 300 mm gerendert.

### CEWE-Quellenlage (Stand 30.11.2026)

Belegt durch die CEWE-Anleitung „CEWE FOTOBUCH mit Adobe® InDesign® gestalten“
(`User_Guide-CEWE_FOTOBUCH_mit_Adobe_InDesign_gestalten-3.pdf`):

- Innenseiten haben außen **3 mm Beschnittzugabe**.
- Cover-Dateien haben je nach Produkt **10–15 mm Beschnitt- bzw. Umschlagszugabe**.
- Mindestens **26 Seiten**, danach nur **4er-Schritte** (30, 34, 38, …).
- Erste Innenseite ist eine **Einzelseite rechts**, die letzte Seite liegt **links**.
- Arbeitsfarbraum **sRGB**, PDF-Version **1.3**, Schriften eingebettet.
- Bilder: **300 dpi empfohlen**, mindestens **90 dpi** werden akzeptiert.
- CEWE fügt produktionsseitig eine weiße Doppelseite mit Barcode hinzu; auf dem Cover
  ist eine Barcode-Fläche auf der Infoebene vorgesehen.

Nicht offiziell belegt und deshalb als Annahme markiert:

- Genaue Rückenstärke je Papiersorte und Seitenzahl (Formel + manueller Override).
- Umschlagzugabe von 15 mm für dieses konkrete Hardcover-Produkt (CEWE nennt 10–15 mm).
- Maximale Seitenzahl 202 (Produktseite, nicht in der InDesign-Anleitung).
- Die Rückenformel zählt die von CEWE ergänzte weiße Doppelseite nicht mit.
- CEWE nennt das quadratische Fotobuch ca. 21 × 21 cm. Vor dem Druck das exakte
  Produktformat im CEWE-Vorlagen-Generator prüfen; Trim, Beschnitt und Seitenraster
  sind hier auf 210 × 210 mm gesetzt.

## API

Basis: `/api`.

| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/health` | Status |
| GET | `/app-info` | `{desktop, version, books_dir}` für die Oberfläche |
| POST | `/shutdown` | AppImage-Server beenden (nur Desktop) |
| GET | `/presets` | alle Presets |
| GET | `/presets/{id}` | ein Preset |
| GET | `/layouts?preset_id=…` | Layout-Vorlagen, generiert für das Preset (ohne ID: Standard-Preset) |
| GET | `/settings` | `default_parent_dir`, `last_parent_dir` |
| PUT | `/settings` | letztes Speicherverzeichnis merken |
| POST | `/system/pick-directory` | nativer Ordnerdialog; 501, wenn keiner verfügbar |
| GET | `/projects` | Projektliste aus der Bibliothek |
| POST | `/projects` | `{title, preset_id, page_count, parent_dir?, folder_name?}` anlegen |
| GET | `/projects/{pid}` | Projekt laden |
| PUT | `/projects/{pid}` | Projekt speichern (Autosave) |
| DELETE | `/projects/{pid}?files=false` | aus der Bibliothek entfernen; `files=true` verschiebt den Ordner in den Papierkorb |
| POST | `/projects/{pid}/reveal` | Buchordner im Dateimanager öffnen |
| POST | `/library/import` | `{path}` als Buch in die Bibliothek aufnehmen |
| POST | `/library/{pid}/relocate` | `{path}` für ein verschobenes Buch neu verknüpfen |
| POST | `/projects/{pid}/photos` | Multipart-Upload, Foto importieren |
| GET | `/projects/{pid}/photos` | Fotoliste |
| GET | `/projects/{pid}/photos/{fid}/thumbnail` | Thumbnail (JPEG) |
| GET | `/projects/{pid}/photos/{fid}/file` | Original |
| GET | `/projects/{pid}/preview/{spread_index}?width=1200` | Spread-Vorschau (PNG) |
| POST | `/projects/{pid}/preflight` | Preflight-Bericht |
| POST | `/projects/{pid}/export?kind=print\|flipbook` | Export-Job starten → `{job_id}` |
| GET | `/projects/{pid}/export/{job_id}` | Job-Status inkl. `kind` |
| GET | `/projects/{pid}/export/{job_id}/download` | ZIP (`…-export.zip` bzw. `…-flipbook.zip`) |
| POST | `/projects/{pid}/pages` | `{count: 4}` Seiten am Ende hinzufügen (CEWE-Schritt) |
| POST | `/projects/{pid}/pages/insert` | `{count: 4, after_spread}` 4 Seiten nach einem Spread einfügen |
| POST | `/projects/{pid}/pages/delete` | `{count: 4, start_spread}` 4 Seiten ab einem mittleren Spread löschen |

Projektliste: `{id, title, preset_id, page_count, updated_at, cover_thumb_url, path, location, missing}`.
`missing=true` heißt: Der Buchordner oder `project.json` wurde am erwarteten Pfad
nicht gefunden; die Oberfläche bietet dann „Ordner suchen“ an.

## Export (Druck)

- **inside.pdf**: eine Seite pro Druckseite (N Seiten), je 216 × 216 mm.
  - `MediaBox` = `BleedBox` = 216 × 216 mm, `TrimBox` = 210 × 210 mm (3 mm inset).
  - PDF 1.3, RGB (sRGB), Schriften als TTF-Subset eingebettet.
  - Spread-Elemente werden pro Seite geclippt; randabfallende Bilder laufen über die Falz.
  - Seite 1 = rechte Seite des ersten Spreads; letzte Seite = linke Seite des letzten Spreads.
  - Bilder: RGB, auf max. 300 dpi herunterskaliert, nicht hochskaliert; JPEG-Qualität 92.
- **cover.pdf**: eine Seite, `width = 2*200 + spine + 2*15`, `height = 200 + 2*15` mm.
  - `MediaBox` = `BleedBox` = Cover inkl. Umschlag; `TrimBox` = sichtbarer Cover-Bereich.
  - Vorderseite/Rückseite/Rücken mit Bildern; Titel/Untertitel vorne; Rücken-Text um 90° gedreht.
  - Barcode-Fläche hinten unten rechts bleibt weiß.
- **preflight.json**: Fehler/Warnungen/Infos.
- ZIP-Datei über den Download-Endpunkt.

Der Druck-Export ist durch Preflight-Fehler blockiert. Für das Flipbook gilt
diese Sperre bewusst nicht: Es ist eine digitale Vorschau des aktuellen Stands,
keine Druckdatei.

## Flipbook-Export

`backend/app/flipbook.py` rendert das Buch mit derselben Pillow-Pipeline wie die
Vorschau in ein eigenständiges HTML5-Flipbook (StPageFlip 2.0.7, MIT) und packt
es als ZIP. Kein PDF, kein Netzwerk, kein Server nötig.

- Seitenfolge: Vordercover, leere Umschlaginnenseite, alle Buchseiten, leere
  Umschlaginnenseite, Rückcover. Das sind `page_count + 4` Ansichten.
- Cover als „hard“, Innenseiten als „soft“; Umschlaginnenseiten sind leer.
- Seitenbilder: WebP, Qualität 82, Standardbreite 2000 px pro Seite.
- Dateien im ZIP: `index.html`, `book.js` (Titeldaten und Seitenliste),
  `flipbook.js`, `flipbook.css`, `stPageFlip.css`, `page-flip.browser.js`,
  `manifest.webmanifest`, `pages/*.webp`, `LIESMICH.txt`.
- Der Download heißt `<projekt-id>-flipbook.zip`.
- Läuft offline in aktuellen Browsern auf Android, iPad und Desktop; für
  Android/iPad das ZIP entpacken und `index.html` öffnen.

## Bibliothek und Datenablage

Jedes Buch ist ein selbstständiger Ordner:

```
<Buchordner>/
  project.json      Projekt inkl. Seiten, Layouts, Texte, Cover
  photos.json       Metadaten der importierten Fotos
  photos/           kopierte Originale
  thumbnails/       Vorschaubilder
  exports/          erzeugte Export-ZIPs (temporär)
```

Der zentrale Bibliotheksindex enthält nur `id → absoluter Pfad` und wird beim
Start mit dem Dateisystem abgeglichen. Fehlt ein Ordner, bleibt das Projekt
gelistet und wird als `missing` markiert; über „Ordner suchen“ lässt es sich
neu verknüpfen. Beim Aufnehmen eines vorhandenen Ordners (`/library/import`)
wird `project.json` gelesen und die Buch-ID aus dem Inhalt verwendet.

Speicherorte (überschreibbar per `FOTOBOOK_*`-Umgebungsvariablen):

| Zweck | Standard |
|---|---|
| Bücher | `~/Fotobuecher` (`FOTOBOOK_BOOKS_DIR`) |
| Bibliotheksindex | `~/.local/share/fotobuch-studio/library.json` |
| Einstellungen | `~/.config/fotobuch-studio/settings.json` |
| Cache | `~/.cache/fotobuch-studio/` |
| Launcher-Zustand/Log | `~/.local/state/fotobuch-studio/` |

Beim ersten Start werden alte Projekte aus `projects/` im Programmordner einmalig
in die Bibliothek übernommen. Fotos werden beim Import in den Buchordner
**kopiert**, nicht verlinkt.

Löschen ist zweistufig: Standard entfernt nur den Bibliothekseintrag, die Dateien
bleiben. `?files=true` verschiebt den geprüften Buchordner über `gio trash` in den
Papierkorb; es wird nie ein beliebiger Elternordner rekursiv gelöscht.

## AppImage und Desktop-Start

`desktop/launcher.py` ist der Einstiegspunkt des gepackten Programms:

1. belegt einen freien Loopback-Port (oder `--port`),
2. startet den FastAPI-Server im selben Prozess,
3. wartet auf `/api/health` und öffnet den Standardbrowser,
4. beendet sich über `POST /api/shutdown` oder SIGTERM/SIGINT.

Der native Ordnerdialog nutzt `kdialog`, sonst `zenity`; ist beides nicht
vorhanden, liefert die API 501 und die Oberfläche bietet ein manuelles Pfadfeld.

Externe Helfer (Browser, Ordnerdialog, Dateimanager, Papierkorb) werden mit
bereinigter Umgebung gestartet: `LD_LIBRARY_PATH`, `GSETTINGS_SCHEMA_DIR`,
`APPDIR`/`APPIMAGE` und ähnliche Bundle-Variablen werden entfernt. Sonst lädt
z. B. `kde-open` die gebündelten Bibliotheken der AppImage (etwa `libcrypto`)
und stürzt mit `SIGBUS` ab; KDE zeigt dann einen Absturzbericht, obwohl der
Server der App weiterläuft.

`desktop/fotobuch-studio.spec` bündelt Backend, Presets, Assets,
Flipbook-Vorlage und `frontend/dist` als PyInstaller-onedir-Bundle.
`scripts/build_appimage.sh` baut Frontend + Bundle, erzeugt den AppDir und ruft
`desktop/tools/appimagetool` auf. Ergebnis:
`dist/Fotobuch-Studio-<Version>-x86_64.AppImage`.

## Preflight

Fehler (blockieren Export):
- Seitenzahl ungültig für Preset.
- Foto-ID fehlt / Datei fehlt.
- Effektive Auflösung < 90 dpi.
- PDF-Erzeugung fehlgeschlagen.

Warnungen:
- Auflösung < 300 dpi.
- Text außerhalb des Sicherheitsbereichs oder zu nah an der Falz.
- Slot ohne Foto.
- Rückenbreite nicht bestätigt (Override fehlt).
- Barcode-Fläche durch Bild überdeckt.

## Frontend

- Projektliste mit Bibliothek, Pfadanzeige, „Ordner hinzufügen“, „Im Dateimanager
  öffnen“, Entfernen aus der Bibliothek und „Ordner suchen“ bei fehlenden Büchern.
- „Neues Fotobuch“: Titel, Preset, Seitenzahl, Standardordner oder eigener
  Speicherort (nativer Dialog bzw. manuelle Pfadeingabe), Ordnername mit
  ASCII-Umlautersetzung und Vorschau des Zielpfads.
- Editor: Spread-Canvas 420 × 210 mm (preset-abhängig), Zoom, Lineale, Hilfslinien
  (Beschnitt, sicher, Falz).
- Links: Spread-Navigation mit Seitenzahlen und Miniatur.
- Unten: Foto-Tray mit Upload und Drag & Drop.
- Rechts: Inspector mit Tabs Layout, Bild, Text, Seite, Cover, Prüfung.
- Layout-Buttons wenden Vorlagen auf die ausgewählte Seite/den Spread an.
- Text: hinzufügen, verschieben, Größe/Schrift/Farbe/Ausrichtung.
- Bild: ersetzen, Zoom/Fokus (Crop), entfernen.
- Cover-Tab: Vorder-/Rückseite/Rückenbild, Titel, Untertitel, Rücken-Text, Rückenbreite.
- Autosave (debounced), Undo/Redo, Export-Dialog mit Fortschritt und Auswahl
  „Druckdateien für CEWE“ / „Flipbook (HTML5)“.
- „Beenden“ im Editor fährt im Desktop-Betrieb den Server herunter.
- Keine externen UI-Bibliotheken; reines CSS.

## Tests

Backend (vom Repo-Root):
```
.venv/bin/python -m pytest -q backend/tests
```
Frontend:
```
cd frontend
pnpm build
```
