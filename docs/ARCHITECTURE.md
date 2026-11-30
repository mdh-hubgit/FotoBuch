# Fotobuch Studio — Architektur & Vertrag

Lokale Web-App zum Gestalten und Exportieren eines CEWE-Fotobuchs (30 × 30 cm, Hardcover).
Backend: Python 3.14, FastAPI, Pillow, ReportLab, pikepdf.
Frontend: React 19 + TypeScript + Vite, reines CSS.

## Verzeichnisse

```
backend/app/        FastAPI, Modelle, Storage, Bildimport, Vorschau, Export
backend/presets/    Anbieter-Presets als JSON
backend/assets/     Schriften (Liberation), sRGB.icc
backend/tests/      pytest
frontend/src/       React-Editor
docs/               dieser Vertrag
projects/           Laufzeitdaten (nicht einchecken)
```

## Koordinatensystem

- Alle Rechtecke sind `(x0, y0, x1, y1)` in **Millimetern**, Ursprung oben links, y nach unten.
- Eine Doppelseite ist **600 × 300 mm** (2 × 300 mm Trim).
- Beschnitt: 3 mm außen, also Spread-Bereich `(-3, -3, 603, 303)`.
- Linke Seite: `x = 0..300`, rechte Seite: `x = 300..600`.
- Seitenexport: Seitenkoordinate = Spread-Koordinate − Seitenoffset (0 bzw. 300).
- **Seite 1 ist rechts (Recto)**, die letzte Seite ist links. Der erste Spread hat `left_page = null`,
  der letzte `right_page = null`. Mittlere Spreads haben beide Seiten.
- Seitenzahl N: CEWE 30×30 XL, `26 <= N <= 202`, `N % 4 == 2` (26, 30, 34, …).

## Datenmodell (JSON, Pydantic)

```jsonc
{
  "schema_version": 1,
  "id": "sommer-2026-a1b2c3",
  "title": "Sommer 2026",
  "preset_id": "cewe-fotobuch-xl-30x30-hardcover",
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
          "rect": [310, 10, 590, 290],
          "photo_id": null,
          "zoom": 1.0,
          "focus_x": 0.5,
          "focus_y": 0.5,
          "role": "photo"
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
- `role`: `"photo"` oder `"background"`. Hintergründe werden zuerst gezeichnet.
- `texts` liegen ebenfalls in Spread-Koordinaten; freie Platzierung.
- `page_layouts` ist UI-Metadaten; die tatsächlichen Slots sind die Wahrheit.
- `spread_layout`: `"none" | "hero" | "background"` (UI-Status).

### TextElement

```jsonc
{
  "id": "t0001",
  "rect": [40, 250, 260, 285],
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
Ihre Rects sind **seitenlokal** (0..300) und werden beim Anwenden um 0 bzw. 300 verschoben.

| ID | Name | Slots (seitenlokal) |
|---|---|---|
| `blank` | Leer | keine |
| `single` | 1 Foto | `[10,10,290,290]` |
| `duo` | 2 Fotos | `[10,10,145,290]`, `[155,10,290,290]` |
| `quad` | 4 Fotos | `[10,10,145,145]`, `[155,10,290,145]`, `[10,155,145,290]`, `[155,155,290,290]` |

Spread-Vorlagen (`scope: "spread"`):

| ID | Name | Verhalten |
|---|---|---|
| `hero` | Foto auf Doppelseite | ersetzt alle Slots durch einen Slot `[-3,-3,603,303]` (randabfallend) |
| `background` | Foto als Hintergrund | entfernt vorhandene `background`-Slots, fügt `[-3,-3,603,303]` mit `role:"background"` hinzu; Overlay-Slots bleiben |

Beim Anwenden einer Seitenvorlage werden vorhandene Fotos der Seite in Reihenfolge auf die neuen
Slots verteilt; überzählige Slots bleiben leer. Texte bleiben unberührt.

## CEWE-Preset

`backend/presets/cewe-fotobuch-xl-30x30-hardcover.json`:

- Trim 300 × 300 mm, Beschnitt 3 mm, Sicherheitsabstand 5 mm, Bundsteg 10 mm.
- 26–202 Seiten, Schrittweite 4, `page_count % 4 == 2`.
- **sRGB**, PDF 1.3, Schriften eingebettet, 300 dpi empfohlen, 90 dpi Minimum.
- Erste Seite rechts, letzte Seite links.
- Cover: Umschlagzugabe 15 mm; Rückenbreite aus Formel + Override.
- Barcode-Fläche auf der Rückseite freihalten.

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

## API

Basis: `/api`.

| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/health` | Status |
| GET | `/presets` | alle Presets |
| GET | `/presets/{id}` | ein Preset |
| GET | `/layouts` | Layout-Vorlagen |
| GET | `/projects` | Projektliste |
| POST | `/projects` | `{title, preset_id, page_count}` anlegen |
| GET | `/projects/{pid}` | Projekt laden |
| PUT | `/projects/{pid}` | Projekt speichern (Autosave) |
| DELETE | `/projects/{pid}` | Projekt löschen |
| POST | `/projects/{pid}/photos` | Multipart-Upload, Foto importieren |
| GET | `/projects/{pid}/photos` | Fotoliste |
| GET | `/projects/{pid}/photos/{fid}/thumbnail` | Thumbnail (JPEG) |
| GET | `/projects/{pid}/photos/{fid}/file` | Original |
| GET | `/projects/{pid}/preview/{spread_index}?width=1200` | Spread-Vorschau (PNG) |
| POST | `/projects/{pid}/preflight` | Preflight-Bericht |
| POST | `/projects/{pid}/export` | Export-Job starten → `{job_id}` |
| GET | `/projects/{pid}/export/{job_id}` | Job-Status |
| GET | `/projects/{pid}/export/{job_id}/download` | ZIP mit inside.pdf, cover.pdf, preflight.json |
| POST | `/projects/{pid}/pages` | `{count: 4}` Seiten hinzufügen (CEWE-Schritt) |

Projektliste: `{id, title, preset_id, page_count, updated_at, cover_thumb_url}`.

## Export

- **inside.pdf**: eine Seite pro Druckseite (N Seiten), je 306 × 306 mm.
  - `MediaBox` = `BleedBox` = 306 × 306 mm, `TrimBox` = 300 × 300 mm (3 mm inset).
  - PDF 1.3, RGB (sRGB), Schriften als TTF-Subset eingebettet.
  - Spread-Elemente werden pro Seite geclippt; randabfallende Bilder laufen über die Falz.
  - Seite 1 = rechte Seite des ersten Spreads; letzte Seite = linke Seite des letzten Spreads.
  - Bilder: RGB, auf max. 300 dpi herunterskaliert, nicht hochskaliert; JPEG-Qualität 92.
- **cover.pdf**: eine Seite, `width = 2*300 + spine + 2*15`, `height = 300 + 2*15` mm.
  - `MediaBox` = `BleedBox` = Cover inkl. Umschlag; `TrimBox` = sichtbarer Cover-Bereich.
  - Vorderseite/Rückseite/Rücken mit Bildern; Titel/Untertitel vorne; Rücken-Text um 90° gedreht.
  - Barcode-Fläche hinten unten rechts bleibt weiß.
- **preflight.json**: Fehler/Warnungen/Infos.
- ZIP-Datei über den Download-Endpunkt.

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

- Projektliste + „Neues Fotobuch“ (Titel, Seitenzahl, Preset).
- Editor: Spread-Canvas 600 × 300 mm, Zoom, Lineale, Hilfslinien (Beschnitt, sicher, Falz).
- Links: Spread-Navigation mit Seitenzahlen und Miniatur.
- Unten: Foto-Tray mit Upload und Drag & Drop.
- Rechts: Inspector mit Tabs Layout, Bild, Text, Seite, Cover, Prüfung.
- Layout-Buttons wenden Vorlagen auf die ausgewählte Seite/den Spread an.
- Text: hinzufügen, verschieben, Größe/Schrift/Farbe/Ausrichtung.
- Bild: ersetzen, Zoom/Fokus (Crop), entfernen.
- Cover-Tab: Vorder-/Rückseite/Rückenbild, Titel, Untertitel, Rücken-Text, Rückenbreite.
- Autosave (debounced), Undo/Redo, Export-Dialog mit Fortschritt.
- Keine externen UI-Bibliotheken; reines CSS.

## Tests

Backend:
```
cd backend
../.venv/bin/python -m pytest -q
```
Frontend:
```
cd frontend
pnpm build
```
