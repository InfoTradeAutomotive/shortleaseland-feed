"""Meta-catalogus voor Shortleaseland: alleen personenauto's, met eigen 1:1-beeld per auto.

Draait na feed.py en gebruikt diens feed.xml voor prijs, foto en merk/model. Welke auto's
personenauto's zijn bepaalt de site zelf (/shortlease/type/personenauto/), niet de carrosserie.
Ontwerp: FigCraft "shortleaseland-catalogus-A" (1080 x 1080).

Gebruik: python3 meta.py [uitmap]   -> <uitmap>/meta/feed.csv, beeld/*.jpg, status.json
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

import feed

HIER = Path(__file__).parent
BASIS_URL = "https://infotradeautomotive.github.io/shortleaseland-feed/meta"
LIJST = f"{feed.SITE}/shortlease/type/personenauto/"
ONTWERP = "A1"  # ophogen bij een wijziging in het ontwerp: dan krijgen alle beelden een nieuwe naam
MIN_DEEL = 0.97  # minder dan dit deel van het aantal op de site: niet publiceren

GRIJS, ORANJE, ZWART, WIT = "#303030", "#EE7330", "#0A0A0A", "#FFFFFF"
BRANDSTOF = {"gasoline": "benzine", "diesel": "diesel", "electric": "elektrisch", "hybrid": "hybride",
             "plug_in_hybrid": "plug-in hybride", "lpg": "lpg"}
NAMEN = {"MINI Mini": "MINI", "Kia Ev6": "Kia EV6", "Opel CORSA-E": "Opel Corsa-e", "Mazda prime": "Mazda 2",
         "Citroën DS3": "DS 3", "Audi E-tron 55": "Audi e-tron 55", "Nissan QASHQAI": "Nissan Qashqai",
         "Škoda ENYAQ iV": "Škoda Enyaq iV", "Hyundai KONA": "Hyundai Kona", "Lucid AIR": "Lucid Air",
         "Kia Xceed": "Kia XCeed", "BMW 1-serie": "BMW 1 Serie", "Renault Mégane-E": "Renault Mégane E-Tech"}


# ---------- welke auto's ----------

def lijst_ids(url: str) -> dict[str, str]:
    """id -> detail-url van alle auto's op een lijstpagina"""
    return {m[1]: f"{feed.SITE}/aanbod/{m[0]}-{m[1]}/" for m in re.findall(r"/aanbod/([^/\"'\s]+?)-(\d+)/", feed.get(url))}


def personenautos() -> tuple[dict[str, str], int]:
    """Alle personenauto's volgens de site, met het aantal dat de site zelf noemt.

    De gewone lijst bladert instabiel bij gelijke prijzen (auto's dubbel of overgeslagen), daarom per merk
    en bij een tekort ook in omgekeerde volgorde."""
    page = feed.get(LIJST + "?audience=b2b")
    totaal = int(re.search(r"Er zijn\s*(?:<[^>]+>\s*)*(\d+)", page).group(1))
    facets = json.JSONDecoder().raw_decode(page[page.index("FWP_JSON") :].split("=", 1)[1].lstrip())[0]["preload_data"]["facets"]
    merken = re.findall(r'data-value="([^"]+)".*?facetwp-counter">\((\d+)\)', facets["brand"])
    alles: dict[str, str] = {}
    for merk, aantal in merken:
        gevonden: dict[str, str] = {}
        for sortering in ("", "&_operational_lease_sorting=a_z", "&_operational_lease_sorting=z_a"):
            for p in range(1, (int(aantal) + 9) // 10 + 1):
                gevonden |= lijst_ids(f"{LIJST}?_brand={merk}&_paged={p}&audience=b2b{sortering}")
                time.sleep(feed.PAUSE)
            if len(gevonden) >= int(aantal):
                break
        if len(gevonden) != int(aantal):
            print(f"{merk}: {len(gevonden)} van {aantal}", flush=True)
        alles |= gevonden
    return alles, totaal


def uit_feed(pad: Path) -> dict[str, dict]:
    ns = "{http://base.google.com/ns/1.0}"
    return {i.findtext(ns + "id"): {k: i.findtext(ns + k) for k in
            ("id", "title", "link", "image_link", "price", "brand", "engine", "custom_label_1")}
            for i in ET.parse(pad).getroot().iter("item")}


def van_site(url: str) -> dict | None:
    """Auto die (nog) niet in feed.xml staat"""
    v = feed.parse(url, feed.get(url))
    if feed.missing(v):
        return None
    return {"id": v["id"], "title": f'{v["brand"]} {v["model"]}', "link": url, "image_link": v["image"],
            "price": f'{v["price"]} EUR', "brand": v["brand"], "engine": feed.pick(feed.ENGINE, v["specs"].get("Brandstof")),
            "custom_label_1": (v["specs"].get("Carrosserievorm") or "").lower()}


def ontsnapt(s: str) -> str:
    while (n := html.unescape(s)) != s:
        s = n
    return s


def naam(title: str) -> str:
    t = ontsnapt(title).strip()
    t = NAMEN.get(t, t)
    t = re.sub(r"^Land Rover (?=Range Rover)", "", t)
    t = re.sub(r"^Mercedes-Benz", "Mercedes", t)
    return re.sub(r"(?<=CLA)-Klasse$", "", t)


# ---------- beeld ----------

def letter(gewicht: int, maat: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(HIER / "assets" / f"Saira-{gewicht}.ttf"), maat)


def breedte(t: str, f, sp: float) -> float:
    return f.getlength(t) + sp * f.size * len(t)


def tekst(d, t: str, x: float, basislijn: float, f, sp: float = 0, midden: bool = False):
    if midden:
        x -= breedte(t, f, sp) / 2
    for i, c in enumerate(t):  # per teken, met behoud van kerning
        d.text((x + f.getlength(t[: i + 1]) - f.getlength(c) + sp * f.size * i, basislijn), c, font=f, fill=ZWART, anchor="ls")


def beeld(foto: Image.Image, model: str, prijs: int) -> Image.Image:
    S = 2  # dubbel tekenen en verkleinen: strakke letters
    im = Image.new("RGB", (1080 * S, 1080 * S), WIT)
    im.paste(ImageOps.fit(ImageOps.exif_transpose(foto).convert("RGB"), (1080 * S, 750 * S), Image.LANCZOS, centering=(0.5, 0.6)), (0, 150 * S))
    d = ImageDraw.Draw(im)
    vlak = lambda x, y, w, h, k: d.rectangle((x * S, y * S, (x + w) * S - 1, (y + h) * S - 1), fill=k)  # noqa: E731
    vlak(0, 0, 1080, 142, GRIJS)
    vlak(0, 142, 1080, 8, ORANJE)
    vlak(690, 900, 390, 180, ORANJE)
    logo = Image.open(HIER / "assets" / "logo-wit.png").resize((461 * S, 69 * S), Image.LANCZOS)
    im.paste(logo, (60 * S, round(36.5 * S)), logo)
    maat = 62.0
    while breedte(model, letter(700, maat * S), -0.01) > 600 * S and maat > 34:
        maat -= 1
    tekst(d, model, 60 * S, 984 * S, letter(700, maat * S), -0.01)
    tekst(d, "Shortlease vanaf 1 maand", 60 * S, 1035 * S, letter(500, 32 * S))
    tekst(d, "€ " + f"{prijs:,}".replace(",", "."), 885 * S, 997 * S, letter(700, 84 * S), -0.01, midden=True)
    tekst(d, "vanaf, p/m excl. btw", 885 * S, 1043 * S, letter(600, 30 * S), midden=True)
    return im.resize((1080, 1080), Image.LANCZOS)


def foto_versie(url: str) -> str:
    """Verandert zodra de foto op dezelfde url wordt vervangen"""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": feed.UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.headers.get("ETag") or r.headers.get("Last-Modified") or ""


def haal_foto(url: str) -> Image.Image:
    req = urllib.request.Request(url, headers={"User-Agent": feed.UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return Image.open(io.BytesIO(r.read()))


# ---------- feed ----------

def prijsklasse(p: int) -> str:
    return next((f"tot {g}" for g in (500, 750, 1000, 1500) if p < g), "1500 en hoger")


def main() -> int:
    uit = Path(sys.argv[1] if len(sys.argv) > 1 else "site")
    doel = uit / "meta"
    map_beeld = doel / "beeld"
    map_beeld.mkdir(parents=True, exist_ok=True)
    start = datetime.now(timezone.utc)
    ids, totaal = personenautos()
    print(f"personenauto's: {len(ids)} gevonden, site noemt {totaal}", flush=True)
    bron = uit_feed(uit / "feed.xml")
    rijen, niet, nieuw = [], {}, 0
    for i, url in ids.items():
        try:
            v = bron.get(i) or van_site(url)
            if not v:
                niet[url] = "geen prijs, foto of merk op de site"
                continue
            prijs, model = int(v["price"].split()[0]), naam(v["title"])
            sleutel = "|".join((ONTWERP, model, str(prijs), v["image_link"], foto_versie(v["image_link"])))
            bestand = f"{i}-{hashlib.sha1(sleutel.encode()).hexdigest()[:8]}.jpg"
            if not (map_beeld / bestand).exists():
                beeld(haal_foto(v["image_link"]), model, prijs).save(map_beeld / bestand, quality=88, optimize=True)
                nieuw += 1
                time.sleep(feed.PAUSE)
        except Exception as e:  # noqa: BLE001
            niet[url] = f"{type(e).__name__}: {e}"
            continue
        rijen.append({
            "id": i, "title": model,
            "description": f"Shortlease {model} vanaf € {prijs} per maand excl. btw. Flexibel vanaf 1 maand, "
                           "inclusief verzekering, onderhoud en wegenbelasting.",
            "availability": "in stock", "condition": "used", "price": f"{prijs}.00 EUR",
            "link": f"{v['link'].split('?')[0]}?price_type=operational_lease&audience=b2b",
            "image_link": f"{BASIS_URL}/beeld/{bestand}", "brand": ontsnapt(v["brand"]),
            "google_product_category": "916", "product_type": "Shortlease > Personenauto",
            "custom_label_0": v["custom_label_1"], "custom_label_1": BRANDSTOF.get(v["engine"], v["engine"] or ""),
            "custom_label_2": prijsklasse(prijs), "custom_label_3": ""})
    # per model de goedkoopste markeren: productset zonder dubbele modellen in de carrousel
    for r in {r["title"]: r for r in sorted(rijen, key=lambda r: -float(r["price"].split()[0]))}.values():
        r["custom_label_3"] = "goedkoopste van model"
    if len(rijen) < totaal * MIN_DEEL:
        raise SystemExit(f"maar {len(rijen)} van {totaal} personenauto's: Meta-feed niet overschreven. {niet}")

    pad = doel / "feed.csv"
    oud = set(re.findall(r"/beeld/([^,\s\"]+)", pad.read_text(encoding="utf-8"))) if pad.exists() else set()
    tmp = pad.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rijen[0]))
        w.writeheader()
        w.writerows(sorted(rijen, key=lambda r: r["id"]))
    tmp.replace(pad)
    # beelden uit de vorige feed blijven één ronde staan: Meta kan ze nog ophalen
    houden = oud | {r["image_link"].rsplit("/", 1)[1] for r in rijen}
    for p in map_beeld.glob("*.jpg"):
        if p.name not in houden:
            p.unlink()
    status = {"ok": True, "site": totaal, "in_feed": len(rijen), "modellen": len({r["title"] for r in rijen}),
              "nieuwe_beelden": nieuw, "niet_in_feed": niet, "started_at": start.isoformat(),
              "finished_at": datetime.now(timezone.utc).isoformat()}
    (doel / "status.json").write_text(json.dumps(status, indent=2, ensure_ascii=False), encoding="utf-8")
    print({k: status[k] for k in ("site", "in_feed", "modellen", "nieuwe_beelden")}, "niet:", niet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
