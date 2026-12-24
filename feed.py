"""Google Vehicle Ads-feed voor Shortleaseland (shortleaseland.nl), in het LeaseLinq-formaat.

Shortlease-aanbod op modelniveau ("Uitvoering kan afwijken"): de site toont geen bouwjaar,
km-stand of echte kleur. Daarom, net als de LeaseLinq-feed: condition new, 0 km, huidig jaar,
kleur "Divers" als de site "Overig" zegt, en het maandbedrag ex btw in price.

Gebruik: python3 feed.py [uitmap]   -> feed.xml + status.json
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

SITE = "https://www.shortleaseland.nl"
SITEMAP = f"{SITE}/dl_supply-sitemap.xml"
STORE_CODE = "5801"  # winkelcode Bedrijfsprofiel Shortleaseland (Johanna, Basecamp 1-12-2026)
COLOR_FALLBACK = "Divers"
UA = "Mozilla/5.0 (InfoTrade feed)"
LINK_PARAMS = "?price_type=operational_lease&audience=b2b"  # zonder price_type stuurt de site door en valt de gclid weg
PAUSE = 0.3  # niet parallel, de site rustig laten

ENGINE = [("plug-in", "plug_in_hybrid"), ("hybride", "hybrid"), ("elektr", "electric"),
          ("benzine", "gasoline"), ("diesel", "diesel"), ("lpg", "lpg"), ("waterstof", "other")]
BODY = [("hatchback", "hatchback"), ("suv", "suv"), ("sedan", "sedan"), ("station", "station_wagon"),
        ("coup", "coupe"), ("cabrio", "convertible"), ("mpv", "minivan"), ("personenbus", "full_size_van"),
        ("bestelbus", "full_size_van"), ("dubbele cabine", "truck"), ("pick", "truck")]
BEDRIJF = ("bestel", "dubbele cabine", "chassis", "pick")


def get(url: str, headers: dict | None = None) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    for poging in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8")
        except Exception:  # noqa: BLE001
            if poging == 2:
                raise
            time.sleep(3)
    raise RuntimeError("onbereikbaar")


def pick(table, value):
    low = (value or "").lower()
    return next((v for k, v in table if k in low), None)


def parse(url: str, page: str) -> dict:
    specs = {html.unescape(k.strip()): html.unescape(v.strip()) for k, v in
             re.findall(r'class=label>\s*([^<]+?)\s*</div><div\s+class=value>\s*([^<]+?)\s*</div>', page)}
    price = re.search(r'class="price__value price-ex">\s*€\s*([\d.]+)', page)
    img = re.search(r'property="og:image" content="([^"]+)"', page)
    pid = re.search(r'"postID":(\d+)', page)
    nonce = re.search(r'"rest_nonce":"([a-z0-9]+)"', page)
    hid = re.search(r'-(\d+)/$', url)
    v = {"url": url, "id": hid.group(1) if hid else None, "specs": specs,
         "price": int(price.group(1).replace(".", "")) if price else None,
         "image": img.group(1) if img else None, "brand": None, "model": None}
    if pid and nonce:
        info = json.loads(get(f"{SITE}/wp-json/dl/v1/datalayer/car_info?supply_id={pid.group(1)}",
                              {"X-WP-Nonce": nonce.group(1)}))
        d = info.get("data") or {}
        v["brand"], v["model"] = d.get("car_brand"), d.get("car_model")
        v["api_price"] = d.get("car_operational_lease_price")
    if not v["brand"] and s_mm(specs):
        # nieuwere auto's: car_info geeft geen merk/model, dan uit "Merk en model" splitsen
        mm = s_mm(specs)
        brand = next((b for b in TWO_WORD_BRANDS if mm.lower().startswith(b.lower() + " ")), mm.split(" ")[0])
        v["brand"], v["model"] = brand, mm[len(brand):].strip() or None
    return v


TWO_WORD_BRANDS = ("Alfa Romeo", "Land Rover", "Aston Martin", "Lynk & Co", "Range Rover")


def s_mm(specs: dict) -> str | None:
    return specs.get("Merk en model")


def item(v: dict, year: int) -> str:
    s = v["specs"]
    title = f'{v["brand"]} {v["model"]}'
    kleur = s.get("Kleur")
    color = kleur if kleur and kleur.lower() != "overig" else COLOR_FALLBACK
    soort = "bedrijfswagen" if any(b in (s.get("Carrosserievorm") or "").lower() for b in BEDRIJF) else "personenauto"
    g = lambda t, x: f"      <g:{t}>{escape(str(x))}</g:{t}>" if x not in (None, "") else None  # noqa: E731
    rows = [
        "    <item>",
        g("google_product_category", 916),
        g("id", v["id"]),
        g("title", title),
        g("link", v["url"] + LINK_PARAMS),
        g("link_template", v["url"] + LINK_PARAMS + "&store={store_code}"),
        g("image_link", v["image"]),
        g("price", f'{v["price"]} EUR'),
        g("condition", "New"),
        g("brand", v["brand"]),
        g("model", v["model"]),
        g("year", year),
        g("engine", pick(ENGINE, s.get("Brandstof"))),
        g("body_style", pick(BODY, s.get("Carrosserievorm"))),
        g("mileage", "0 km"),
        g("identifier_exists", "no"),
        f"      <g:vehicle_fulfillment><g:option>in_store</g:option><g:store_code>{STORE_CODE}</g:store_code></g:vehicle_fulfillment>",
        g("availability", "in_stock"),
        g("color", color),
        g("description", f'Shortlease {title} vanaf € {v["price"]} p/m excl. btw'),
        g("custom_label_0", soort),
        g("custom_label_1", (s.get("Carrosserievorm") or "").lower()),
        "    </item>",
    ]
    return "\n".join(r for r in rows if r)


def missing(v: dict) -> list[str]:
    s = v["specs"]
    out = [n for n, x in (("prijs", v["price"]), ("merk", v["brand"]), ("model", v["model"]),
                          ("foto", v["image"]), ("id", v["id"])) if not x]
    if v.get("api_price") and v["price"] and round(float(v["api_price"])) != v["price"]:
        out.append(f'prijsverschil site {v["price"]} / api {v["api_price"]}')
    if not pick(ENGINE, s.get("Brandstof")):
        out.append(f'onbekende brandstof "{s.get("Brandstof")}"')
    return out


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "site")
    out.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    urls = [u for u in re.findall(r"<loc>([^<]+)</loc>", get(SITEMAP)) if re.search(r"/aanbod/.+-\d+/$", u)]
    feed, skipped, failed = [], {}, {}
    for i, u in enumerate(urls, 1):
        try:
            v = parse(u, get(u))
        except Exception as e:  # noqa: BLE001
            failed[u] = str(e)
            continue
        miss = missing(v)
        (skipped.__setitem__(u, miss) if miss else feed.append(v))
        if i % 50 == 0:
            print(f"{i}/{len(urls)}", flush=True)
        time.sleep(PAUSE)
    feed_path = out / "feed.xml"
    if feed_path.exists():
        old = feed_path.read_text().count("<item>")
        if old and len(feed) < old * 0.5:
            raise SystemExit(f"maar {len(feed)} auto's tegen {old} live: feed niet overschreven")
    year = started.year
    now = started.strftime("%d-%m-%Y %H:%M UTC")
    xml = "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:g="http://base.google.com/ns/1.0">',
        "  <channel>",
        "    <title>Shortleaseland aanbod</title>",
        f"    <link>{SITE}/shortlease/</link>",
        f"    <description>Shortlease-aanbod van Shortleaseland voor Google vehicle ads ({now})</description>",
        *[item(v, year) for v in feed],
        "  </channel>",
        "</rss>",
        "",
    ])
    tmp = feed_path.with_suffix(".tmp")
    tmp.write_text(xml, encoding="utf-8")
    tmp.replace(feed_path)
    status = {"ok": True, "gevonden": len(urls), "in_feed": len(feed),
              "per_soort": {k: sum(1 for v in feed if item(v, year).count(f">{k}<")) for k in ("personenauto", "bedrijfswagen")},
              "niet_in_feed": skipped, "mislukt": failed,
              "started_at": started.isoformat(), "finished_at": datetime.now(timezone.utc).isoformat()}
    (out / "status.json").write_text(json.dumps(status, indent=2, ensure_ascii=False))
    print({k: status[k] for k in ("gevonden", "in_feed", "per_soort")}, "niet:", len(skipped), "mislukt:", len(failed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
