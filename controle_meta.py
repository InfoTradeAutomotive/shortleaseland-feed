"""Controle van meta/feed.csv voor publicatie; exit 1 bij een fout."""
import csv
import re
import sys
from pathlib import Path

from PIL import Image

doel = Path(sys.argv[1] if len(sys.argv) > 1 else "site") / "meta"
rijen = list(csv.DictReader((doel / "feed.csv").open(encoding="utf-8")))
fouten = []
if len({r["id"] for r in rijen}) != len(rijen):
    fouten.append("dubbele id's")
for r in rijen:
    leeg = [k for k in ("id", "title", "description", "availability", "condition", "price", "link", "image_link", "brand") if not r[k]]
    if leeg:
        fouten.append(f"{r['id']}: leeg {leeg}")
    if not re.fullmatch(r"[1-9]\d{2,3}\.00 EUR", r["price"]):
        fouten.append(f"{r['id']}: prijs {r['price']}")
    if "&amp;" in r["title"] or re.search(r"bestel|bakwagen|dubbele cabine|chassis|pick", r["custom_label_0"]):
        fouten.append(f"{r['id']}: {r['title']} / {r['custom_label_0']}")
    p = doel / "beeld" / r["image_link"].rsplit("/", 1)[1]
    if not p.exists() or Image.open(p).size != (1080, 1080):
        fouten.append(f"{r['id']}: beeld ontbreekt of verkeerde maat")
print(len(rijen), "auto's,", len(fouten), "fouten", *fouten[:20], sep="\n" if fouten else " ")
sys.exit(bool(fouten) or not rijen)
