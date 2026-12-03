# Shortleaseland Google Vehicle Ads-feed

Shortlease-aanbod van shortleaseland.nl als Google Vehicle Ads-feed, in hetzelfde formaat als de LeaseLinq-feed:
maandbedrag ex btw in `price`, condition New, 0 km, huidig jaar, kleur "Divers" als de site "Overig" zegt,
`in_store` met store code 5801 (winkelcode uit het Bedrijfsprofiel van Shortleaseland).

- Lokaal: `python3 feed.py site` (alleen standaardbibliotheek), schrijft `site/feed.xml` en `site/status.json`.
- Elke nacht via GitHub Actions, publicatie op GitHub Pages (branch `gh-pages`).
- `custom_label_0` = personenauto / bedrijfswagen, `custom_label_1` = carrosserievorm van de site.
- Auto's zonder prijs blijven eruit; bij minder dan de helft van de vorige feed wordt niet overschreven.
