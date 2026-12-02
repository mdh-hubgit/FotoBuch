"""Erzeugt Testbilder und ein Beispiel-Projekt, exportiert beide PDFs.

Aufruf: python scripts/test_export.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw

from app import pdf_export, project as proj

FOLDER = "/tmp/fotobuch_test"
os.makedirs(FOLDER, exist_ok=True)


def make_image(name, w, h, color, label):
    p = os.path.join(FOLDER, name)
    im = Image.new("RGB", (w, h), color)
    d = ImageDraw.Draw(im)
    for x in range(0, w, 60):
        d.line([(x, 0), (x, h)], fill=(255, 255, 255), width=2)
    d.text((40, 40), label, fill=(255, 255, 255))
    im.save(p, "JPEG", quality=90)
    return p


def main():
    make_image("a_gross.jpg", 4000, 3000, (60, 90, 160), "a gross 300dpi ok")
    make_image("b_klein.jpg", 400, 300, (160, 60, 90), "b klein -> dpi-Warnung")
    p = proj.new_project(FOLDER)
    p["title"] = "Testbuch"

    s1 = p["spreads"][0]
    s1["layout"] = "pages"
    s1["placement"] = "both"
    s1["page_layouts"] = {"left": "one", "right": "two"}
    s1["margin_mm"] = 10
    proj.sync_slots(s1)
    slots = {s["key"]: s for s in s1["slots"]}
    slots["left0"]["image"] = "a_gross.jpg"
    slots["right0"]["image"] = "b_klein.jpg"
    slots["right1"]["image"] = "a_gross.jpg"
    s1["texts"].append({"x": 320, "y": 150, "w": 160, "h": 30, "text": "Hallo Buch",
                        "size": 18, "color": "#ff0000", "align": "center",
                        "bold": False, "font": "sans", "rotation": 0})

    s2 = proj.new_spread()
    p["spreads"].append(s2)
    proj.set_layout(s2, "full")
    s2["slots"][0]["image"] = "a_gross.jpg"

    s3 = proj.new_spread()
    p["spreads"].append(s3)
    proj.set_layout(s3, "bg4")
    s3["margin_mm"] = 15
    proj.sync_slots(s3)
    s3["slots"][0]["image"] = "b_klein.jpg"
    for slot in s3["slots"][1:]:
        slot["image"] = "a_gross.jpg"

    s4 = proj.new_spread()
    p["spreads"].append(s4)
    proj.set_layout(s4, "pages")
    proj.set_page_layout(s4, "left", "one")
    proj.set_page_layout(s4, "right", "one")
    s4["margin_mm"] = 12
    proj.sync_slots(s4)
    slot_l = next(s for s in s4["slots"] if s["key"] == "left0")
    slot_l["image"] = "a_gross.jpg"
    slot_r = next(s for s in s4["slots"] if s["key"] == "right0")
    slot_r["image"] = "a_gross.jpg"
    slot_r["crop"] = {"fx": 0.3, "fy": 0.4, "zoom": 0.5}

    p["cover"]["front_image"] = "a_gross.jpg"
    p["cover"]["back_image"] = "b_klein.jpg"
    p["cover"]["spine_text"] = "Testbuch 2025"
    proj.save(p)

    out1, w1 = pdf_export.export_print(p)
    out2, w2 = pdf_export.export_view(p)
    print("Druck-PDF:", out1)
    print("Ansicht-PDF:", out2)
    print("Warnungen Druck:", len(w1))
    for w in w1:
        print("  -", w)

    import pymupdf
    for f in (out1, out2):
        doc = pymupdf.open(f)
        print(f, "->", doc.page_count, "Seiten,",
              [f"{pg.rect.width/72*25.4:.0f}x{pg.rect.height/72*25.4:.0f}mm" for pg in doc][:3], "...")
        doc.close()


if __name__ == "__main__":
    main()
