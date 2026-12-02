# Fotobuch 30×30 (CEWE-Vorgaben)

Lokale Anwendung zum Gestalten eines quadratischen Fotobuchs (30×30 cm) im
Browser – läuft komplett auf deinem Linux-PC, keine Cloud, Fotos verlassen
den Rechner nicht.

## Starten

```bash
./start.sh
```

Beim ersten Start wird eine Python-virtualenv (`.venv`) angelegt und die
Abhängigkeiten installiert. Danach öffnet sich die Anwendung unter
<http://127.0.0.1:8765> im Browser. Beenden mit Strg+C.

## Funktionsweise

1. **Fotobuch-Ordner angeben** – dort liegen deine Fotos (JPG, PNG, WebP,
   TIFF, HEIC) und die Projektdatei `project.json`. Alles bleibt in diesem
   einen Verzeichnis.
2. **Doppelseiten hinzufügen** und pro Doppelseite ein Layout wählen:
   - **Einzelseiten gestalten** – linke/rechte Seite je „Leer“, „1 Foto“,
     „2 Fotos“ oder „4 Fotos“ (2×2)
   - **Foto auf Doppelseite** – ein Foto über die ganze Aufschlagseite
   - **Hintergrundfoto + 2 Fotos** bzw. **+ 4 Fotos** – Foto als Hintergrund
     mit überlagerten, weiß gerahmten Bildern
3. **Bilder zuweisen** – per Drag & Drop aus der Foto-Leiste in ein
   Bildfeld. Jedes Bildfeld bietet volle Crop-Kontrolle:
   - Bild im Rahmen **verschieben** (ziehen)
   - Bild **vergrößern/verkleinern** (Mausrad; verkleinert zeigt es den
     Seitenhintergrund als Rand)
   - **Rahmengröße ändern** (Eckpunkte des ausgewählten Feldes)
   - „Bild zurücksetzen“ stellt Zoom, Position und Rahmen zurück
4. **Rand lassen (CEWE)** – pro Doppelseite ein Rand in mm einstellbar;
   alle Foto-Bereiche werden entsprechend eingezogen. Die Seiten-
   hintergrundfarbe ist frei wählbar (Standard: dunkles Grau für guten
   Kontrast zu den Fotos).
5. **Freie Textpositionierung** – „Textfeld hinzufügen“, dann ziehen zum
   Verschieben, Doppelklick zum Bearbeiten, Eckpunkt zum Skalieren; Schrift-
   größe, Farbe, Ausrichtung, Drehung und Fettstellung im Inspektor rechts.
6. **Umschlag** – vorderes/hinteres Cover per Drag & Drop, Buchrücken mit
   einstellbarer Breite und Rückentext, Hintergrundfarbe, freie Textfelder.
7. **Export** – zwei PDF-Varianten:
   - **Druck-PDF (CEWE)**: montierter Umschlag (650×326 mm bei 30 mm
     Rücken) + Doppelseiten 606×306 mm inkl. 3 mm Beschnitt – passend zur
     [CEWE-Druckdatenanleitung](https://cewe-print.de)
   - **Ansichts-PDF**: Deckblatt + jede Seite einzeln 30×30 cm – zum
     Anschauen auf PC oder Tablet

## Eingebaute Prüfungen beim Export

- Bildauflösung unter ~150 dpi in platzierter Größe (Ziel: 300 dpi)
- Leere Bildfelder
- Text im Beschnitt, näher als 5 mm am Zuschnittrand oder im Bindungsbereich
- Inhalt auf der linken Hälfte der Startseite (diese ist eine Einzelseite rechts)
- Text, der nicht in sein Feld passt

## CEWE-Maße (konfigurierbar in `app/settings.py`)

| Größe | Wert |
|---|---|
| Seite (Endformat) | 300 × 300 mm |
| Beschnitt Innenseiten | 3 mm außen |
| Doppelseite (Datenformat) | 606 × 306 mm |
| Sicherheitsabstand | 5 mm zum Zuschnitt, 8 mm zur Bindung |
| Umschlagszugabe | 10 mm (je nach Produkt 10–15 mm) |
| Rückenbreite | standardmäßig 30 mm, im Editor einstellbar |
| Zielauflösung | 300 dpi |

## Entwicklung

- Backend: Python/FastAPI (`app/main.py`), nur lokal auf `127.0.0.1`
- PDF-Export: PyMuPDF mit eingebetteten Schriften (Noto Sans, Ubuntu,
  FiraGO, Fira Mono – über `pymupdf-fonts`)
- Frontend: schlichtes Vanilla-JS unter `app/static/`
- Testlauf ohne Server: `python scripts/test_export.py` erzeugt Testbilder
  und beide PDF-Varianten in `/tmp/fotobuch_test`
