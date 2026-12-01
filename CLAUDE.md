# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Projektbeschreibung

**Politikradar Emscher-Lippe** – Dashboard für Ratstermine im Emscher-Lippe-Raum. Schwester-Projekt von `ratsinfo_ms/` (Politikradar Münsterland). Gleiche Codebasis, eigene `config.py` mit 15 Gremien.

- **Repo:** `github.com/mastermint-63/Politikradar-Emscher-Lippe`
- **Live:** `https://el-raete.reporter.ruhr`
- **Schwester-Projekt:** `../ratsinfo_ms/` – dort ist die vollständige Architektur-Dokumentation

## Ausführung

```bash
python3 app.py                    # 3 Monate ab heute, öffnet Browser
python3 app.py --no-browser       # Ohne Browser (für Cronjobs)
python3 app.py 2026 3             # Ab März 2026

./ratsinfos_upd_el.sh             # Manuell aktualisieren (Scraping + Push + Benachrichtigung)
tail -20 launchd.log              # Letzte Aktualisierungen anzeigen
```

## Automatische Aktualisierung

- **launchd-Job:** `de.fs.prod.politikradar.el` (`politikradar-el`) – täglich 06:30 Uhr, aus dem Manifest `~/ki/infra/launchd/jobs.toml` (seit Mac-mini-Neuaufbau 03.10.2026; vorher `de.politikradar.el.update`)
- **Ablage:** Entwicklung `~/ki/dev/politikradar/el`, Produktion `~/ki/prod/politikradar/el` (Clone, committet und pusht selbst). Code-Änderungen: dev → Push → `~/ki/infra/bin/deploy politikradar-el`
- **Python:** `venv/` im Checkout, gebaut aus `requirements.lock` (gepinnt; vorher globales python.org-Python ohne venv)
- **Log:** `~/Library/Logs/ki/politikradar/el.log`

```bash
~/ki/infra/bin/jobs kick politikradar-el     # Manuell über launchd auslösen
~/ki/infra/bin/jobs status politikradar-el   # Status prüfen
```

## Gremien (config.py)

| Kreis-Enum | Menü | Inhalt |
|------------|------|--------|
| `RECKLINGHAUSEN` | Kreis Recklinghausen | Kreis Recklinghausen (Kreistag, `kvrecklinghausen.gremien.info`), Castrop-Rauxel, Datteln, Dorsten, Gladbeck, Haltern, Herten, Marl, Oer-Erkenschwick, Recklinghausen, Waltrop |
| `STAEDTE` | Bottrop und Gelsenkirchen | Bottrop, Gelsenkirchen |
| `REGION` | Region und Verbände | RVR (`ruhrparlament.de`), VRR (`zvis.vrr.de`), LWL (`allris.lwl.org`), Bezirksregierung Münster (Regionalrat, `regionalrat-muenster.nrw.de`) |

Bis 12/2026 hießen die Gebiete `UEBERREGIONAL` und `EMSCHERLIPPE`, die Kreisverwaltung stand bei den Verbänden. LWL und die Bezirksregierung Münster sind seit 01.12.2026 dabei, zusammen 17 Quellen. Die Bezirksregierungen Arnsberg und Düsseldorf sind bewusst nicht dabei: Sie sind für das übrige Ruhrgebiet zuständig, nicht für Emscher-Lippe (ihre Regionalräte liefen technisch mit demselben Scraper).

## Oberfläche (seit 12/2026, übernommen vom Ratsblick Münsterland)

Suche, Aufklappmenüs und Gestaltung stammen aus `../ms` (dort in `CLAUDE.md`, Abschnitt HTML-Dashboard, ausführlich beschrieben). CSS und JavaScript liegen in `vorlage/ratsblick.css` und `vorlage/ratsblick.js` und werden in jede Seite eingebettet. `vorlage/ratsblick.js` ist bis auf die Kalender-Kennung gleich mit dem Münsterland-Stand; Änderungen dort bitte in beiden Projekten nachziehen.

EL-spezifisch:
- Drei Menüs statt fünf. "Kreis Recklinghausen" hat oben "Ganzer Kreis" und "Nur Kreistag und Ausschüsse", darunter die zehn Städte. "Bottrop und Gelsenkirchen" und "Region und Verbände" sind Sammelgebiete ohne Kreistag (`config.SAMMELGEBIETE`: Beschriftung des Eintrags für alles und Erläuterung).
- `config.UEBEROERTLICH`: Kurznamen und Suchwörter für Kreistag, RVR ("Ruhrparlament"), VRR, LWL und die Bezirksregierung Münster ("Regionalrat").
- Drei Gebietsfarben (`--k-kreis`, `--k-staedte`, `--k-region`) in `vorlage/ratsblick.css`.
- Titel "Ratsblick Emscher-Lippe", der RSS-Feed heißt weiter "Politikradar Emscher-Lippe". Lupe-Link unverändert `ratsinfo-lesen.reporter.ruhr`.
- Tests: `venv/bin/pytest tests/` (die Filterlogik braucht node, sonst übersprungen).

## Scraper-Besonderheiten (EL-spezifisch)

**LWL** (seit 12/2026) steht hinter dem Bot-Schutz Anubis. `scraper/anubis.py` und `scraper/allris.py` sind unverändert aus `../ms` übernommen (Beschreibung dort unter "Bekannte Probleme"): Freigabe-Cookie per Chromium-Fenster außerhalb des Bildschirms, etwa einmal pro Woche, Cache in `data/anubis.json` (git-ignoriert, chmod 600, je Projekt ein eigener). Dafür steht Playwright im Lock; Chromium kommt aus `~/ki/tools/ms-playwright` (`PLAYWRIGHT_BROWSERS_PATH`, im Job-Manifest für alle Jobs gesetzt) und braucht eine angemeldete GUI-Sitzung. Ohne gültiges Cookie und ohne Fenster meldet der Lauf den LWL als FEHLER, die übrigen Quellen laufen weiter.

**Bezirksregierung Münster** (seit 12/2026): Der Regionalrat läuft auf SD.NET RIM mit eigener Domain, am 01.12.2026 ohne WAF. Kommt dort die rescaled-WAF dazu, fehlt in EL `waf_browser.py` aus `../ms`.

**GremienInfoScraper** hat hier einen JSON-Fallback (nicht in ratsinfo_ms):
- Primär: iCal via `api.php?id=calendar&action=webcalendar`
- Fallback bei HTTP 500: JSON via `api.php?id=calendar&action=get&from=YYYY-MM&to=YYYY-MM`
- Grund: Castrop-Rauxel (`castroprauxel.gremien.info`) hat defekten iCal-Endpunkt

**SessionNetScraper** hat hier `verify=False` (nicht in ratsinfo_ms):
- Grund: Historisches SSL-Problem (ursprünglich für RVR eingebaut)

**Gelsenkirchen** – ALLRIS ohne `/public/`-Suffix:
- URL: `https://ratsinformation.gelsenkirchen.de` (AllrisScraper konstruiert `/si010` daraus)

**RVR** – more!rubin, nicht SessionNet wie der URL-Pfad suggeriert:
- URL: `https://www.ruhrparlament.de` → `GremienInfoScraper`

**Bottrop** – eigene Domain wie Bocholt im MS-Projekt:
- URL: `https://ratsinfo-bottrop.de` → `RatsinfoScraper`

## Einzelnen Scraper testen

```python
from config import STAEDTE
from scraper import GremienInfoScraper

stadt = next(s for s in STAEDTE if 'Castrop' in s.name)
scraper = GremienInfoScraper(stadt.name, stadt.url)
for t in scraper.hole_termine(2026, 3):
    print(f"{t.datum.strftime('%d.%m.%Y')} {t.uhrzeit} – {t.gremium}")
```

## Wichtige Architektur-Hinweise

Gelten identisch wie in `../ratsinfo_ms/CLAUDE.md`:
- HTML/CSS/JS ist in Python f-strings eingebettet → geschweifte Klammern verdoppeln (`{{`, `}}`)
- Bereits generierte `termine_*.html` werden bei app.py-Änderungen **nicht** automatisch neu generiert
- Auto-Scroll und Sticky Filterleiste: Details in `../ratsinfo_ms/CLAUDE.md`

## Deployment

GitHub Actions deployed automatisch bei Push von `termine_*.html` oder `index.html`.

```bash
gh run list --repo mastermint-63/Politikradar-Emscher-Lippe --workflow=deploy.yml
```
