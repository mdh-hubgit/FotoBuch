# Fotobuch Studio

Lokale Web-App für druckfertige Fotobücher im CEWE-Format **30 × 30 cm, Hardcover**.
Gestaltung im Browser, Export als zwei PDFs (Innenseiten + Cover) inklusive Preflight.

## Funktionen

- **Foto über die Doppelseite** (`hero`): ein Bild randabfallend über 600 × 300 mm.
- **Zwei Fotos pro Seite** (`duo`) und **vier Fotos pro Seite** (`quad`).
- **Foto als Spread-Hintergrund** (`background`) mit frei platzierbaren Overlay-Fotos.
- **Freier Text**: beliebige Position, Größe, Schrift, Farbe, Ausrichtung, fett/kursiv.
- Bildausschnitt per Zoom und Fokuspunkt, effektive dpi-Anzeige.
- Cover-Gestaltung mit Rückseite, Rücken, Vorderseite, Titel und Barcode-Freifläche.
- Autosave, Undo/Redo, Preflight und Export-Fortschritt.
- CEWE-Preset: 26–202 Seiten in 4er-Schritten, 3 mm Beschnitt, sRGB, PDF 1.3.

## Starten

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

1. **Neues Fotobuch** anlegen: Titel, Format-Preset und Seitenzahl (26, 30, 34, …).
2. Fotos über die Ablage unten importieren (JPG, PNG, WEBP, TIFF, BMP).
3. Spread wählen, Layout anwenden, Fotos per Drag & Drop zuweisen.
4. Bildausschnitt im Reiter **Bild** justieren, Texte im Reiter **Text** platzieren.
5. **Prüfung** ausführen; Fehler beheben, Warnungen bewerten. Fehler blockieren den Export.
6. **Export** starten und ZIP mit `inside.pdf`, `cover.pdf`, `preflight.json` herunterladen.
7. Beide PDFs bei CEWE hochladen.

Eine Demo mit allen fünf Layouts erzeugt:

```bash
.venv/bin/python scripts/seed_demo.py
```

## Projekt- und Exportdaten

- Projekte: `projects/<projekt-id>/` (JSON, Fotos, Thumbnails, Exporte)
- Export-Cache: `.cache/exports/`
- Beides ist nicht für die Versionskontrolle vorgesehen.

## CEWE-Hinweise

Die Werte stammen aus der CEWE-Anleitung „CEWE FOTOBUCH mit Adobe® InDesign® gestalten“
und der CEWE-Produktseite (Stand 30.11.2026):

- Innenseiten: 3 mm Beschnitt, sRGB, PDF 1.3, Schriften eingebettet.
- 300 dpi empfohlen, 90 dpi Minimum.
- Erste Innenseite rechts, letzte Seite links; Seitenzahl ab 26 in 4er-Schritten.
- Cover: 10–15 mm Umschlagzugabe (hier 15 mm angenommen), Barcode-Fläche freihalten.

**Nicht offiziell belegt:** Die Rückenbreite wird geschätzt (Papierstärke × Seiten/2 +
Deckelzugabe). Vor dem Druck mit dem CEWE-Vorlagen-Generator abgleichen und in der App
unter **Cover → Rückenbreite** überschreiben. CEWE ergänzt produktionsseitig eine weiße
Doppelseite mit Barcode.

## Tests

```bash
.venv/bin/python -m pytest -q backend/tests
cd frontend && pnpm build
```
