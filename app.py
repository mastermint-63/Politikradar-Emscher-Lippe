#!/usr/bin/env python3
"""
Ratstermine Dashboard - Sitzungstermine aus dem Emscher-Lippe-Raum
Sammelt Termine von allen Ratsinformationssystemen und generiert ein HTML-Dashboard.

Verwendung:
    python3 app.py              # Generiert aktuellen + 2 weitere Monate
    python3 app.py 2026 2       # Generiert ab Februar 2026 (3 Monate)
    python3 app.py 2026 2 6     # Generiert 6 Monate ab Februar 2026
"""

import html as html_mod
import json
import os
import webbrowser
import calendar
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

from email.utils import format_datetime
from zoneinfo import ZoneInfo

from config import (STAEDTE, UEBEROERTLICH, SAMMELGEBIETE, SystemTyp, Kreis,
                    get_staedte_nach_typ, get_staedte_nach_kreis)
from scraper import SessionNetScraper, RatsinfoScraper, AllrisScraper, GremienInfoScraper, Termin
from scraper.base import sicherer_link
from scraper import anubis


WOCHENTAGE = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']

VORLAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vorlage')


def lies_vorlage(name: str) -> str:
    """Liest CSS oder JS aus vorlage/. Die Dateien werden in jede Seite
    eingebettet, damit die Seiten eigenständig bleiben."""
    with open(os.path.join(VORLAGE, name), encoding='utf-8') as f:
        return f.read()


def filter_daten() -> dict:
    """Gebiete, ihre Quellen und die überörtlichen Quellen für Suche und Menüs
    (aus config.py, unabhängig vom Monat, damit ein Filter beim Monatswechsel
    gültig bleibt)."""
    kreise = []
    for kreis in Kreis:
        staedte = sorted(s.name for s in get_staedte_nach_kreis(kreis))
        if kreis in SAMMELGEBIETE:
            hinweis = SAMMELGEBIETE[kreis][1]
        else:
            hinweis = f'ganzer Kreis: {len(staedte) - 1} Kommunen und Kreistag'
        kreise.append({'name': kreis.value, 'hinweis': hinweis, 'staedte': staedte})
    return {
        'kreise': kreise,
        'ueberoertlich': [
            {'name': name, 'kurz': kurz, 'hinweis': hinweis, 'alias': alias}
            for name, (kurz, hinweis, alias) in UEBEROERTLICH.items()
        ],
    }


def gebiets_menues(termine_je_stadt: dict) -> str:
    """Ein Aufklappmenü je Gebiet. Oben "Ganzer Kreis" und der Kreis selbst
    (Kreistag), darunter alle Kommunen zum Ankreuzen, auch solche ohne Termine
    im Monat (der Filter soll beim Monatswechsel gültig bleiben)."""
    esc = html_mod.escape

    def eintrag(attribut: str, wert: str, text: str, hinweis: str, zahl: int, klasse: str = '') -> str:
        hinweis_html = f' <span class="menue-hinweis">{esc(hinweis)}</span>' if hinweis else ''
        leer = ' menue-leer' if zahl == 0 else ''
        return (f'<label class="menue-eintrag{klasse}{leer}">'
                f'<input type="checkbox" {attribut}="{esc(wert)}">'
                f'<span class="menue-text">{esc(text)}{hinweis_html}</span>'
                f'<span class="menue-anzahl">{zahl}</span></label>\n')

    menues = ''
    for kreis in Kreis:
        namen = [s.name for s in get_staedte_nach_kreis(kreis)]
        gesamt = sum(termine_je_stadt.get(n, 0) for n in namen)
        ueber = [n for n in UEBEROERTLICH if n in namen]
        kommunen = sorted(n for n in namen if n not in ueber)
        if kreis in SAMMELGEBIETE:
            # Sammelgebiet ohne Kreistag: Städte zuerst, dann die Verbände
            alle_text, oben, unten = SAMMELGEBIETE[kreis][0], kommunen + ueber, []
        else:
            alle_text, oben, unten = 'Ganzer Kreis', ueber, kommunen
        liste = eintrag('data-kreis', kreis.value, alle_text, '', gesamt, ' menue-alle')
        for n in oben:
            if n == kreis.value:
                liste += eintrag('data-ort', n, 'Nur Kreistag und Ausschüsse', '', termine_je_stadt.get(n, 0), ' menue-oben')
            else:
                hinweis = UEBEROERTLICH[n][1] if n in UEBEROERTLICH else ''
                liste += eintrag('data-ort', n, n, hinweis, termine_je_stadt.get(n, 0), ' menue-oben')
        if unten:
            liste += '<div class="menue-kommunen">\n'
            for n in unten:
                liste += eintrag('data-ort', n, n, '', termine_je_stadt.get(n, 0))
            liste += '</div>\n'
        kennung = 'menue-' + kreis.name.lower()
        menues += f'''<div class="menue" data-kreis="{esc(kreis.value)}">
<button type="button" class="menue-knopf" aria-expanded="false" aria-controls="{kennung}">
<span class="menue-name">{esc(kreis.value)}</span><span class="menue-wahl" hidden></span><span class="menue-pfeil" aria-hidden="true"></span>
</button>
<div class="menue-liste" id="{kennung}" role="group" aria-label="{esc(kreis.value)}" hidden>
{liste}</div>
</div>
'''
    return menues


def json_fuer_html(daten) -> str:
    """JSON für einen <script type="application/json">-Block: ohne <, > und &,
    damit kein Inhalt das Skript-Element beenden kann."""
    return (json.dumps(daten, ensure_ascii=False)
            .replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026'))


def dateiname_fuer_monat(jahr: int, monat: int) -> str:
    """Generiert den Dateinamen für einen Monat."""
    return f"termine_{jahr}_{monat:02d}.html"


def hole_alle_termine(jahr: int, monat: int) -> tuple[list[Termin], list[str]]:
    """Holt Termine von allen unterstützten Städten parallel.

    Returns:
        Tuple aus (Termine-Liste, Liste fehlgeschlagener Städtenamen)
    """
    termine = []
    fehler_staedte = []
    scraper_aufgaben = []

    # SessionNet-Städte
    for stadt in get_staedte_nach_typ(SystemTyp.SESSIONNET):
        scraper_aufgaben.append((SessionNetScraper(stadt.name, stadt.url), jahr, monat))

    # Ratsinfomanagement-Städte
    for stadt in get_staedte_nach_typ(SystemTyp.RATSINFO):
        scraper_aufgaben.append((RatsinfoScraper(stadt.name, stadt.url), jahr, monat))

    # ALLRIS-Städte
    for stadt in get_staedte_nach_typ(SystemTyp.ALLRIS):
        scraper_aufgaben.append((AllrisScraper(stadt.name, stadt.url), jahr, monat))

    # GremienInfo-Städte (more!rubin auf gremien.info)
    for stadt in get_staedte_nach_typ(SystemTyp.GREMIENINFO):
        scraper_aufgaben.append((GremienInfoScraper(stadt.name, stadt.url), jahr, monat))

    # Parallel abrufen
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {
            executor.submit(scraper.hole_termine, j, m): scraper
            for scraper, j, m in scraper_aufgaben
        }

        for future in as_completed(futures):
            scraper = futures[future]
            try:
                result = future.result()
                termine.extend(result)
                if result:
                    print(f"  {scraper.stadt_name}: {len(result)} Termine")
            except Exception as e:
                print(f"  Fehler bei {scraper.stadt_name}: {e}")
                fehler_staedte.append(scraper.stadt_name)

    # Nach Datum sortieren
    termine.sort()
    return termine, fehler_staedte


def generiere_kalender(jahr: int, monat: int, tage_mit_terminen: set[int]) -> str:
    """Generiert ein Kalenderblatt als HTML-Tabelle."""
    cal = calendar.Calendar(firstweekday=0)  # Montag = 0
    wochen = cal.monthdayscalendar(jahr, monat)

    html = '<table class="kalender" id="kalender">\n'
    html += '<tr>'
    for tag_name in ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']:
        html += f'<th>{tag_name}</th>'
    html += '</tr>\n'

    for woche in wochen:
        html += '<tr>'
        for tag in woche:
            if tag == 0:
                html += '<td></td>'
            elif tag in tage_mit_terminen:
                datum_key = f"{jahr}-{monat:02d}-{tag:02d}"
                html += f'<td><a href="#datum-{datum_key}" class="kal-link">{tag}</a></td>'
            else:
                html += f'<td class="kal-leer">{tag}</td>'
        html += '</tr>\n'

    html += '</table>'
    return html


def generiere_html(termine: list[Termin], jahr: int, monat: int,
                   verfuegbare_monate: list[tuple[int, int]]) -> str:
    """Generiert das HTML-Dashboard.

    Args:
        termine: Liste der Termine
        jahr: Aktuelles Jahr
        monat: Aktueller Monat
        verfuegbare_monate: Liste von (jahr, monat) Tupeln für die Navigation
    """
    monatsnamen = [
        '', 'Januar', 'Februar', 'März', 'April', 'Mai', 'Juni',
        'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'
    ]

    # Termine nach Datum gruppieren
    termine_nach_datum = {}
    for t in termine:
        datum_key = t.datum.strftime('%Y-%m-%d')
        if datum_key not in termine_nach_datum:
            termine_nach_datum[datum_key] = []
        termine_nach_datum[datum_key].append(t)

    # Alle Städte für Filter sammeln
    alle_staedte = sorted(set(t.stadt for t in termine))

    # Kreiszuordnung und Terminzahl je Quelle
    stadt_zu_kreis = {s.name: s.kreis for s in STAEDTE}
    termine_je_stadt = {}
    for t in termine:
        termine_je_stadt[t.stadt] = termine_je_stadt.get(t.stadt, 0) + 1

    # Termine-HTML generieren
    termine_html = ""
    for datum_key in sorted(termine_nach_datum.keys()):
        tage_termine = termine_nach_datum[datum_key]
        datum_obj = datetime.strptime(datum_key, '%Y-%m-%d')
        wochentag = WOCHENTAGE[datum_obj.weekday()]
        anzahl = len(tage_termine)
        anzahl_text = f"{anzahl} Termin" if anzahl == 1 else f"{anzahl} Termine"

        termine_html += f'''
        <section class="datum-gruppe" id="datum-{datum_key}">
            <h2 class="datum-header">
                <span class="datum-wochentag">{wochentag}</span>
                <span class="datum-tag">{datum_obj.day}. {monatsnamen[datum_obj.month]}</span>
                <span class="datum-zahl">{anzahl_text}</span>
            </h2>
            <div class="termine-liste">
        '''

        for t in sorted(tage_termine, key=lambda x: x.uhrzeit):
            abgesagt = '[ABGESAGT]' in t.gremium
            abgesagt_class = ' abgesagt' if abgesagt else ''
            gremium_clean = t.gremium.replace('[ABGESAGT]', '').strip()

            # KI-Analyse-Button nur bei spezifischen Sitzungs-URLs (nicht si0046-Monatsübersichten)
            ki_button = ''
            link = sicherer_link(t.link)
            if link and 'si0046' not in link:
                ki_url = f"https://ratsinfo-lesen.reporter.ruhr/?url={quote(link)}"
                ki_button = f'<a href="{ki_url}" class="ki-btn" title="Dokumente mit KI analysieren" target="_blank">🔍</a>'

            esc = html_mod.escape
            if link:
                gremium_html = f'<a href="{esc(link)}" target="_blank">{esc(gremium_clean)}</a>'
            else:
                gremium_html = esc(gremium_clean)
            kreis = stadt_zu_kreis.get(t.stadt)
            kreis_name = kreis.value if kreis else ''
            termine_html += f'''
                <div class="termin{abgesagt_class}" data-stadt="{esc(t.stadt)}" data-kreis="{esc(kreis_name)}" data-gremium="{esc(gremium_clean)}">
                    <div class="termin-zeit">{esc(t.uhrzeit)}</div>
                    <div class="termin-info">
                        <div class="termin-stadt">{esc(t.stadt)}</div>
                        <div class="termin-gremium">
                            {gremium_html}
                            {'<span class="abgesagt-marke">Abgesagt</span>' if abgesagt else ''}
                            {ki_button}
                        </div>
                        {f'<div class="termin-ort">{esc(t.ort)}</div>' if t.ort else ''}
                    </div>
                    <button type="button" class="ics-btn" title="Als Kalenderdatei (.ics) speichern">+ Kalender</button>
                </div>
            '''

        termine_html += '''
            </div>
            <div class="zurueck-link"><a href="#kalender">↑ Kalender</a></div>
        </section>
        '''

    menues_html = gebiets_menues(termine_je_stadt)

    css = lies_vorlage('ratsblick.css')
    js = lies_vorlage('ratsblick.js')
    daten_json = json_fuer_html(filter_daten())

    # Monatsnavigation
    prev_monat = monat - 1 if monat > 1 else 12
    prev_jahr = jahr if monat > 1 else jahr - 1
    next_monat = monat + 1 if monat < 12 else 1
    next_jahr = jahr if monat < 12 else jahr + 1

    # Prüfen ob vorheriger/nächster Monat verfügbar ist
    prev_verfuegbar = (prev_jahr, prev_monat) in verfuegbare_monate
    next_verfuegbar = (next_jahr, next_monat) in verfuegbare_monate

    prev_link = dateiname_fuer_monat(prev_jahr, prev_monat) if prev_verfuegbar else "#"
    next_link = dateiname_fuer_monat(next_jahr, next_monat) if next_verfuegbar else "#"

    prev_class = "" if prev_verfuegbar else " disabled"
    next_class = "" if next_verfuegbar else " disabled"

    # Kalenderblatt generieren
    tage_mit_terminen = set(int(k.split('-')[2]) for k in termine_nach_datum.keys())
    kalender_html = generiere_kalender(jahr, monat, tage_mit_terminen)

    html = f'''<!DOCTYPE html>
<html lang="de">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Ratsblick Emscher-Lippe - {monatsnamen[monat]} {jahr}</title>
    <link rel="alternate" type="application/rss+xml" title="Politikradar Emscher-Lippe" href="feed.xml">
    <style>
{css}
    </style>
</head>
<body>
    <div class="container" data-monat="{jahr}-{monat:02d}">
        <header>
            <p class="dachzeile">Politikradar &middot; Sitzungstermine aus {len(STAEDTE)} Räten, Verbänden und Behörden</p>
            <h1>Ratsblick Emscher-Lippe</h1>
            <div class="nav">
                <a href="{prev_link}" class="nav-btn{prev_class}">&larr; {monatsnamen[prev_monat]}</a>
                <span class="monat-titel">{monatsnamen[monat]} {jahr}</span>
                <a href="{next_link}" class="nav-btn{next_class}">{monatsnamen[next_monat]} &rarr;</a>
            </div>
        </header>

        <div class="layout">
            <aside class="seitenspalte" aria-label="Monatskalender">
                <details class="kal-klapp" id="kal-klapp" open>
                    <summary>Monatskalender</summary>
                    {kalender_html}
                </details>
            </aside>

            <div class="hauptspalte">
                <div class="filter-kopf">
                    <div class="zeitraum" id="zeitraum" role="group" aria-label="Zeitraum" hidden>
                        <button type="button" class="zeit-knopf" data-zeit="" aria-pressed="true">Ganzer Monat</button>
                        <button type="button" class="zeit-knopf" data-zeit="abheute" aria-pressed="false">Ab heute</button>
                        <button type="button" class="zeit-knopf" data-zeit="heute" aria-pressed="false">Heute</button>
                        <button type="button" class="zeit-knopf" data-zeit="morgen" aria-pressed="false">Morgen</button>
                        <button type="button" class="zeit-knopf" data-zeit="woche" aria-pressed="false">Diese Woche</button>
                    </div>
                    <div class="gebiete" id="gebiete" role="group" aria-label="Nach Gebiet und Kommune filtern">
                        {menues_html}
                    </div>
                </div>

                <div class="filter-container" id="filter">
                    <div class="suche">
                        <label class="sr-only" for="suche-eingabe">Kommune, Kreis oder Gremium suchen</label>
                        <input type="search" id="suche-eingabe" class="suche-eingabe"
                               placeholder="Kommune, Kreis oder Gremium suchen"
                               role="combobox" aria-expanded="false" aria-controls="suche-vorschlaege"
                               aria-autocomplete="list" autocomplete="off" spellcheck="false">
                        <ul id="suche-vorschlaege" class="suche-vorschlaege" role="listbox" hidden></ul>
                    </div>
                    <div class="filter-stats">
                        <div class="active-filters" id="active-filters"></div>
                        <div class="filter-rechts">
                            <button type="button" class="chip schalter" id="schalter-abgesagt" aria-pressed="false">Ohne Abgesagte</button>
                            <button type="button" class="filter-reset" id="filter-reset" hidden>Alle zurücksetzen</button>
                            <div class="stats" aria-live="polite">
                                <span id="termine-count">{len(termine)}</span> von {len(termine)} Terminen
                            </div>
                        </div>
                    </div>
                </div>

                <main id="termine-container">
                    {termine_html if termine else '<div class="keine-termine">Keine Termine gefunden</div>'}
                    <div class="keine-termine" id="keine-treffer" hidden>Keine Termine für diese Auswahl.</div>
                </main>
            </div>
        </div>

        <footer>
            Stand {datetime.now().strftime('%d.%m.%Y, %H:%M Uhr')} &middot; in diesem Monat Termine aus {len(alle_staedte)} Quellen<br>
            <a href="feed.xml" style="color: var(--accent-color); text-decoration: none;">&#x25CF; RSS-Feed</a>
        </footer>
    </div>

    <script type="application/json" id="rb-daten">{daten_json}</script>
    <script>
{js}
    </script>
</body>
</html>'''

    return html


def generiere_rss(alle_termine: list[Termin], jahr: int, monat: int) -> str:
    """Generiert einen RSS-Feed aus allen Terminen eines Monats."""
    monatsnamen = [
        '', 'Januar', 'Februar', 'März', 'April', 'Mai', 'Juni',
        'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'
    ]
    tz = ZoneInfo("Europe/Berlin")
    build_date = format_datetime(datetime.now(tz))

    items = ""
    for t in alle_termine:
        datum_mit_tz = t.datum.replace(tzinfo=tz)
        pub_date = format_datetime(datum_mit_tz)
        gremium_clean = t.gremium.replace('[ABGESAGT]', '').strip()
        abgesagt_prefix = "[ABGESAGT] " if '[ABGESAGT]' in t.gremium else ""
        title = f"{abgesagt_prefix}{gremium_clean} – {t.stadt}"
        beschreibung = f"{t.datum_formatiert()}, {t.uhrzeit} Uhr"
        if t.ort:
            beschreibung += f" | {t.ort}"
        link = sicherer_link(t.link)
        link_zeile = f"      <link>{xml_escape(link)}</link>\n" if link else ""
        guid = f"{t.stadt}-{t.datum.strftime('%Y%m%d')}-{t.uhrzeit}-{gremium_clean[:30]}"

        items += f"""    <item>
      <title>{xml_escape(title)}</title>
{link_zeile}      <description>{xml_escape(beschreibung)}</description>
      <pubDate>{pub_date}</pubDate>
      <guid isPermaLink="false">{xml_escape(guid)}</guid>
    </item>
"""

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>Politikradar Emscher-Lippe – {monatsnamen[monat]} {jahr}</title>
    <link>https://el-raete.reporter.ruhr/{dateiname_fuer_monat(jahr, monat)}</link>
    <description>Sitzungstermine aus Ratsinformationssystemen im Emscher-Lippe-Raum</description>
    <language>de-de</language>
    <lastBuildDate>{build_date}</lastBuildDate>
    <atom:link href="https://el-raete.reporter.ruhr/feed.xml" rel="self" type="application/rss+xml"/>
{items}  </channel>
</rss>"""


def berechne_monate(start_jahr: int, start_monat: int, anzahl: int) -> list[tuple[int, int]]:
    """Berechnet eine Liste von (jahr, monat) Tupeln."""
    monate = []
    jahr, monat = start_jahr, start_monat
    for _ in range(anzahl):
        monate.append((jahr, monat))
        monat += 1
        if monat > 12:
            monat = 1
            jahr += 1
    return monate


def main():
    """Hauptfunktion."""
    import sys

    # --no-browser Flag prüfen
    no_browser = '--no-browser' in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith('--')]

    # Parameter: Jahr, Monat, Anzahl Monate (optional)
    jetzt = datetime.now()
    jahr = int(args[0]) if len(args) > 0 else jetzt.year
    monat = int(args[1]) if len(args) > 1 else jetzt.month
    anzahl_monate = int(args[2]) if len(args) > 2 else 3

    # Liste der zu generierenden Monate
    monate_liste = berechne_monate(jahr, monat, anzahl_monate)

    print(f"Generiere {anzahl_monate} Monate ab {monat}/{jahr}...")
    print("=" * 50)

    basis_pfad = os.path.dirname(__file__)
    erster_dateiname = None
    alle_fehler = []

    # ALLRIS-Systeme hinter dem Bot-Schutz Anubis (LWL): Freigabe-Cookie holen,
    # Browserfenster nur, wenn das gespeicherte Cookie abläuft (~1x pro Woche)
    anubis.vorbereiten([AllrisScraper(s.name, s.url).kalender_url
                        for s in get_staedte_nach_typ(SystemTyp.ALLRIS)],
                       AllrisScraper.HEADERS)

    for idx, (j, m) in enumerate(monate_liste):
        monatsnamen = ['', 'Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun',
                       'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez']
        print(f"\n[{idx+1}/{anzahl_monate}] {monatsnamen[m]} {j}:")

        termine, fehler_staedte = hole_alle_termine(j, m)
        alle_fehler.extend(fehler_staedte)
        print(f"  → {len(termine)} Termine gefunden")

        # HTML generieren
        html = generiere_html(termine, j, m, monate_liste)

        # Datei speichern
        dateiname = dateiname_fuer_monat(j, m)
        ausgabe_pfad = os.path.join(basis_pfad, dateiname)
        with open(ausgabe_pfad, 'w', encoding='utf-8') as f:
            f.write(html)

        # RSS-Feed und index.html für den aktuellen Monat generieren
        if idx == 0:
            erster_dateiname = ausgabe_pfad
            rss = generiere_rss(termine, j, m)
            rss_pfad = os.path.join(basis_pfad, 'feed.xml')
            with open(rss_pfad, 'w', encoding='utf-8') as f:
                f.write(rss)
            print(f"  → RSS-Feed: feed.xml ({len(termine)} Einträge)")

            # index.html auf aktuellen Monat aktualisieren
            ziel = dateiname_fuer_monat(j, m)
            index_html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <meta http-equiv="refresh" content="0; url={ziel}">
  <title>Politikradar Emscher-Lippe</title>
</head>
<body>
  <p>Weiterleitung zu <a href="{ziel}">{ziel}</a></p>
</body>
</html>
"""
            index_pfad = os.path.join(basis_pfad, 'index.html')
            with open(index_pfad, 'w', encoding='utf-8') as f:
                f.write(index_html)
            print(f"  → index.html → {ziel}")

    print("\n" + "=" * 50)
    print(f"Fertig! {anzahl_monate} Dateien generiert.")

    # Fehlerbericht ausgeben
    if alle_fehler:
        eindeutige_fehler = sorted(set(alle_fehler))
        print(f"\nFEHLER: {len(eindeutige_fehler)} Städte nicht erreichbar: {', '.join(eindeutige_fehler)}")

    # Ersten Monat im Browser öffnen (außer bei --no-browser)
    if erster_dateiname and not no_browser:
        webbrowser.open(f'file://{erster_dateiname}')


if __name__ == '__main__':
    main()
