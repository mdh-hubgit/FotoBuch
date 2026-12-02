"""CEWE-Druckdaten-Maße für das Fotobuch 30x30 cm.

Quellen: CEWE-Druckdatenanleitung und CEWE-Fotobuch-InDesign-User-Guide.
Alle Werte in Millimetern, sofern nicht anders angegeben.
"""

PAGE_MM = 300.0                  # Endformat einer Seite (30x30 cm)
BLEED_MM = 3.0                   # Beschnittzugabe Innenseiten (außen)
SPREAD_W_MM = 2 * PAGE_MM + 2 * BLEED_MM   # 606 mm Datenformat Doppelseite
SPREAD_H_MM = PAGE_MM + 2 * BLEED_MM       # 306 mm

SAFETY_OUTER_MM = 5.0            # Sicherheitsabstand Text zum Zuschnittrand
SAFETY_SPINE_MM = 8.0            # empfohlener Abstand Text zur Bindung

TARGET_DPI = 300
MIN_DPI_WARN = 150

COVER_BLEED_MM = 10.0            # Umschlagszugabe (je nach Produkt 10-15 mm)
COVER_OVERHANG_MM = 3.0          # Überstand des Umschlags oben/unten je Seite
DEFAULT_SPINE_MM = 30.0          # Rückenbreite, abhängig von Seitenzahl/Papier

MM_TO_PT = 72.0 / 25.4

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".heic", ".heif"}

FONT_CHOICES = {
    "sans": "Noto Sans",
    "ubuntu": "Ubuntu",
    "fira": "FiraGO",
    "mono": "Fira Mono",
}
