"""Suche und Filter der Monatsseite (Ratsblick, 12/2026).

Übernommen vom Ratsblick Münsterland: zwei Aufklappmenüs (Kreis Recklinghausen,
kreisfreie Städte und Verbände), Suchfeld mit Vorschlägen. Die Filterlogik
steht DOM-frei in vorlage/ratsblick.js und wird hier mit node geprüft.
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from app import filter_daten, generiere_html, json_fuer_html
from config import SAMMELGEBIETE, STAEDTE, UEBEROERTLICH, Kreis, get_staedte_nach_kreis
from scraper.base import Termin

JS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'vorlage', 'ratsblick.js')


def _termin(stadt, gremium='Rat', tag=10, ort=''):
    return Termin(stadt=stadt, datum=datetime(2026, 12, tag, 17), uhrzeit='17:00',
                  gremium=gremium, ort=ort, link='')


def _seite(termine):
    return generiere_html(termine, 2026, 12, [(2026, 12)])


# ---------- Datenmodell ----------

def test_kreisverwaltung_gehoert_zum_kreis():
    zuordnung = {s.name: s.kreis for s in STAEDTE}
    assert zuordnung['Kreis Recklinghausen'] is Kreis.RECKLINGHAUSEN
    assert zuordnung['Recklinghausen'] is Kreis.RECKLINGHAUSEN
    assert [s.name for s in get_staedte_nach_kreis(Kreis.STAEDTE)] == ['Bottrop', 'Gelsenkirchen']
    assert {s.name for s in get_staedte_nach_kreis(Kreis.REGION)} == {
        'Regionalverband Ruhr (RVR)', 'Verkehrsverbund Rhein-Ruhr (VRR)',
        'LWL', 'Bezirksregierung Münster', 'Bezirksregierung Arnsberg', 'Bezirksregierung Düsseldorf'}
    assert len(get_staedte_nach_kreis(Kreis.RECKLINGHAUSEN)) == 11
    # jedes Sammelgebiet ist ein Gebiet ohne gleichnamige Quelle
    assert set(SAMMELGEBIETE) == {Kreis.STAEDTE, Kreis.REGION}


def test_filter_daten_enthalten_alle_quellen():
    daten = filter_daten()
    assert [k['name'] for k in daten['kreise']] == [k.value for k in Kreis]
    assert sum(len(k['staedte']) for k in daten['kreise']) == len(STAEDTE)
    assert daten['kreise'][0]['hinweis'] == 'ganzer Kreis: 10 Kommunen und Kreistag'
    assert daten['kreise'][1]['hinweis'] == SAMMELGEBIETE[Kreis.STAEDTE][1]
    assert daten['kreise'][2]['hinweis'] == SAMMELGEBIETE[Kreis.REGION][1]
    assert [u['name'] for u in daten['ueberoertlich']] == list(UEBEROERTLICH)
    assert set(UEBEROERTLICH) <= {s.name for s in STAEDTE}


# ---------- Erzeugtes HTML ----------

def test_drei_menues_mit_ganzem_kreis_kreistag_und_kommunen():
    html = _seite([_termin('Kreis Recklinghausen', 'Kreistag'), _termin('Marl'), _termin('Bottrop')])
    assert '<select' not in html
    assert html.count('class="menue-knopf"') == len(Kreis) == 3
    for kreis in Kreis:
        assert f'<div class="menue" data-kreis="{kreis.value}">' in html
    re = html[html.index('<div class="menue" data-kreis="Kreis Recklinghausen">'):]
    re = re[:re.index('</div>\n</div>')]
    # Oben der ganze Kreis, dann der Kreis selbst, dann alle Städte (auch ohne Termine)
    assert re.index('data-kreis="Kreis Recklinghausen"><span class="menue-text">Ganzer Kreis</span>'
                    '<span class="menue-anzahl">2</span>') \
        < re.index('data-ort="Kreis Recklinghausen"><span class="menue-text">Nur Kreistag und Ausschüsse</span>'
                   '<span class="menue-anzahl">1</span>') \
        < re.index('data-ort="Marl"><span class="menue-text">Marl</span><span class="menue-anzahl">1</span>')
    assert 'data-ort="Recklinghausen"><span class="menue-text">Recklinghausen</span><span class="menue-anzahl">0</span>' in re
    assert re.count('data-ort=') == 11


def test_menues_staedte_und_region():
    html = _seite([_termin('Bottrop'), _termin('Regionalverband Ruhr (RVR)', 'Verbandsversammlung'),
                   _termin('Bezirksregierung Arnsberg', 'Regionalrat')])
    st = html[html.index('<div class="menue" data-kreis="Bottrop und Gelsenkirchen">'):]
    st = st[:st.index('</div>\n</div>')]
    assert st.index('>Beide Städte<') < st.index('data-ort="Bottrop"') < st.index('data-ort="Gelsenkirchen"')
    assert st.count('data-ort=') == 2
    rg = html[html.index('<div class="menue" data-kreis="Region und Verbände">'):]
    rg = rg[:rg.index('</div>\n</div>')]
    assert rg.index('>Alle<') < rg.index('data-ort="Regionalverband Ruhr (RVR)"') \
        < rg.index('data-ort="Verkehrsverbund Rhein-Ruhr (VRR)"') < rg.index('data-ort="LWL"') \
        < rg.index('data-ort="Bezirksregierung Münster"') \
        < rg.index('data-ort="Bezirksregierung Arnsberg"') < rg.index('data-ort="Bezirksregierung Düsseldorf"')
    assert 'Regionalverband Ruhr (RVR) <span class="menue-hinweis">Ruhrparlament</span>' in rg
    assert 'Bezirksregierung Arnsberg <span class="menue-hinweis">Regionalrat</span></span><span class="menue-anzahl">1</span>' in rg
    # jede Quelle steht in genau einem Menü
    assert html.count('<input type="checkbox" data-ort=') == len(STAEDTE) == 19


def test_termin_traegt_kreis_und_gremium():
    html = _seite([_termin('Kreis Recklinghausen', 'Kreistag [ABGESAGT]')])
    assert ('class="termin abgesagt" data-stadt="Kreis Recklinghausen" '
            'data-kreis="Kreis Recklinghausen" data-gremium="Kreistag"') in html


def test_termin_als_teaser_und_tag_als_bauchbinde():
    html = _seite([_termin('Marl', 'Rat', tag=10, ort='Rathaus'), _termin('Herten', 'Rat [ABGESAGT]', tag=10)])
    # Kommune steht als Dachzeile vor dem Gremium
    assert html.index('<div class="termin-stadt">Marl</div>') < html.index('<div class="termin-gremium">')
    assert '<span class="datum-wochentag">Donnerstag</span>' in html
    assert '<span class="datum-tag">10. Dezember</span>' in html
    assert '<span class="datum-zahl">2 Termine</span>' in html
    assert html.count('<span class="abgesagt-marke">Abgesagt</span>') == 1
    assert html.count('class="ics-btn"') == 2
    assert 'data-monat="2026-12"' in html
    assert '<h1>Ratsblick Emscher-Lippe</h1>' in html


def test_gremium_im_attribut_wird_escaped():
    html = _seite([_termin('Marl', 'Rat" onclick="x')])
    assert 'data-gremium="Rat&quot; onclick=&quot;x"' in html


def test_json_block_kann_das_skript_nicht_beenden():
    text = json_fuer_html({'kreise': [{'name': '</script><b>&', 'staedte': []}]})
    assert '<' not in text and '>' not in text and '&' not in text
    assert json.loads(text)['kreise'][0]['name'] == '</script><b>&'


def test_seite_bettet_vorlagen_ein():
    html = _seite([_termin('Marl')])
    assert 'function rbPasst(' in html
    assert '.menue-liste {' in html
    assert '{css}' not in html and '{js}' not in html
    assert 'var(--accent)' not in html


def test_js_schreibt_nie_per_innerhtml():
    with open(JS, encoding='utf-8') as f:
        code = '\n'.join(z for z in f.read().split('\n') if not z.lstrip().startswith('//'))
    assert 'innerHTML' not in code
    assert 'insertAdjacentHTML' not in code
    assert 'document.write' not in code


# ---------- Filterlogik (node) ----------

def _node(ausdruck: str):
    if not shutil.which('node'):
        pytest.skip('node nicht installiert')
    skript = f"""
        const rb = require({json.dumps(JS)});
        const z = q => rb.rbAusQuery(q);
        const t = (stadt, kreis, gremium, extra) => Object.assign({{
            stadt, kreis, gremium, abgesagt: false, tag: '2026-12-10',
            such: rb.rbSuchtext(stadt + ' ' + gremium)}}, extra || {{}});
        const kreise = [
            {{name: 'Münster und Region', hinweis: 'Stadt Münster, Bezirksregierung und LWL',
             staedte: ['Bezirksregierung Münster', 'LWL', 'Stadt Münster']}},
            {{name: 'Kreis Warendorf', hinweis: 'ganzer Kreis: 3 Kommunen und Kreistag', staedte: ['Ahlen', 'Beckum', 'Kreis Warendorf', 'Warendorf']}},
        ];
        const gremien = new Map([['Schulausschuss', 3], ['Rat', 9]]);
        const ueber = [
            {{name: 'LWL', kurz: 'LWL', hinweis: 'Landschaftsverband Westfalen-Lippe', alias: 'Landschaftsversammlung'}},
            {{name: 'Bezirksregierung Münster', kurz: 'Bezirksregierung', hinweis: 'Regionalrat Münster', alias: ''}},
            {{name: 'Kreis Warendorf', kurz: 'Kreistag Warendorf', hinweis: 'nur Kreistag und Ausschüsse', alias: 'Kreisverwaltung'}},
        ];
        console.log(JSON.stringify({ausdruck}));
    """
    aus = subprocess.run(['node', '-e', skript], capture_output=True, text=True, timeout=30)
    assert aus.returncode == 0, aus.stderr
    return json.loads(aus.stdout)


def test_kreis_filter_schliesst_kreisverwaltung_ein():
    assert _node("""[
        rb.rbPasst(t('Kreis Warendorf', 'Kreis Warendorf', 'Kreistag'), z('kreis=Kreis+Warendorf')),
        rb.rbPasst(t('Ahlen', 'Kreis Warendorf', 'Rat'), z('kreis=Kreis+Warendorf')),
        rb.rbPasst(t('Bocholt', 'Kreis Borken', 'Rat'), z('kreis=Kreis+Warendorf')),
    ]""") == [True, True, False]


def test_kreise_und_kommunen_oder_rest_und():
    assert _node("""[
        rb.rbPasst(t('Bocholt', 'Kreis Borken', 'Rat'), z('kreis=Kreis+Warendorf&ort=Bocholt')),
        rb.rbPasst(t('Bocholt', 'Kreis Borken', 'Rat'), z('ort=Bocholt&q=schul')),
        rb.rbPasst(t('Bocholt', 'Kreis Borken', 'Schulausschuss'), z('ort=Bocholt&q=schul')),
        rb.rbPasst(t('Bocholt', 'Kreis Borken', 'Schulausschuss'), z('gremium=Rat')),
        rb.rbPasst(t('Bocholt', 'Kreis Borken', 'Ausschuss für Schule und Sport'), z('q=sport+schule')),
    ]""") == [True, False, True, False, True]


def test_umlaute_in_beiden_schreibweisen():
    assert _node("""[
        rb.rbPasst(t('Stadt Münster', 'Stadt Münster', 'Rat'), z('q=muenster')),
        rb.rbPasst(t('Stadt Münster', 'Stadt Münster', 'Rat'), z('q=munster')),
        rb.rbPasst(t('Stadt Münster', 'Stadt Münster', 'Rat'), z('q=M%C3%9CNSTER')),
        rb.rbPasst(t('Stadt Münster', 'Stadt Münster', 'Hauptausschuß'), z('q=ausschuss')),
    ]""") == [True, True, True, True]


def test_schalter_abgesagt_und_ab_heute():
    assert _node("""[
        rb.rbPasst(t('Ahlen', 'Kreis Warendorf', 'Rat', {abgesagt: true}), z('abg=0')),
        rb.rbPasst(t('Ahlen', 'Kreis Warendorf', 'Rat', {abgesagt: true}), z('')),
        rb.rbPasst(t('Ahlen', 'Kreis Warendorf', 'Rat', {tag: '2026-12-09'}), z('zeit=abheute'), '2026-12-10'),
        rb.rbPasst(t('Ahlen', 'Kreis Warendorf', 'Rat', {tag: '2026-12-10'}), z('zeit=abheute'), '2026-12-10'),
    ]""") == [False, True, False, True]


def test_zeitraum_heute_morgen_woche():
    # 03.12.2026 ist ein Donnerstag, die Woche läuft von Montag 30.11. bis Sonntag 06.12.
    assert _node("""[
        rb.rbBereich('heute', '2026-12-03'),
        rb.rbBereich('morgen', '2026-12-31'),
        rb.rbBereich('woche', '2026-12-03'),
        rb.rbBereich('', '2026-12-03'),
        rb.rbAusQuery('zeit=unsinn').zeit,
    ]""") == [
        {'von': '2026-12-03', 'bis': '2026-12-03'},
        {'von': '2027-01-01', 'bis': '2027-01-01'},
        {'von': '2026-11-30', 'bis': '2026-12-06'},
        None,
        '',
    ]
    assert _node("""[
        rb.rbPasst(t('Ahlen', 'Kreis Warendorf', 'Rat', {tag: '2026-12-06'}), z('zeit=woche'), '2026-12-03'),
        rb.rbPasst(t('Ahlen', 'Kreis Warendorf', 'Rat', {tag: '2026-12-07'}), z('zeit=woche'), '2026-12-03'),
        rb.rbPasst(t('Ahlen', 'Kreis Warendorf', 'Rat', {tag: '2026-12-04'}), z('zeit=morgen'), '2026-12-03'),
    ]""") == [True, False, True]


def test_kalenderdatei():
    ics = _node("""rb.rbIcs({tag: '2026-12-10', uhrzeit: '17:00 Uhr', stadt: 'Ahlen',
        gremium: 'Rat; Haupt, A', ort: 'Rathaus\\nSaal', link: 'https://x.example/a', abgesagt: true})""")
    zeilen = ics.split('\r\n')
    assert zeilen[0] == 'BEGIN:VCALENDAR' and zeilen[-2] == 'END:VCALENDAR'
    assert 'DTSTART:20261210T170000' in zeilen and 'DTEND:20261210T190000' in zeilen
    assert 'SUMMARY:ABGESAGT: Rat\\; Haupt\\, A (Ahlen)' in zeilen
    assert 'LOCATION:Rathaus\\nSaal' in zeilen
    ganztag = _node("rb.rbIcs({tag: '2026-12-10', uhrzeit: '', stadt: 'Ahlen', gremium: 'Rat'})")
    assert 'DTSTART;VALUE=DATE:20261210' in ganztag and 'DTEND' not in ganztag


def test_vorschlaege_trennen_kreis_und_kreisverwaltung():
    v = _node("rb.rbVorschlaege('kreis waren', kreise, gremien, z(''), ueber).map(x => [x.typ, x.wert, x.text, x.hinweis])")
    assert v[0] == ['kreis', 'Kreis Warendorf', 'Kreis Warendorf', 'ganzer Kreis: 3 Kommunen und Kreistag']
    assert v[1] == ['ort', 'Kreis Warendorf', 'Kreistag Warendorf', 'nur Kreistag und Ausschüsse']
    assert v[-1][0] == 'text'


def test_ueberoertliche_quellen_direkt_suchbar():
    def erste(eingabe):
        return _node(f"rb.rbVorschlaege({json.dumps(eingabe)}, kreise, gremien, z(''), ueber)"
                     ".map(x => [x.typ, x.wert, x.gruppe])")[0]
    assert erste('lwl') == ['ort', 'LWL', 'Überörtlich']
    assert erste('landschaftsverband') == ['ort', 'LWL', 'Überörtlich']
    assert erste('bezirksreg') == ['ort', 'Bezirksregierung Münster', 'Überörtlich']
    assert erste('regionalrat') == ['ort', 'Bezirksregierung Münster', 'Überörtlich']
    assert erste('kreistag') == ['ort', 'Kreis Warendorf', 'Überörtlich']
    # Das Gebiet erscheint nur, wenn sein Name passt, nicht über seine Mitglieder
    v = _node("rb.rbVorschlaege('lwl', kreise, gremien, z(''), ueber).map(x => x.typ)")
    assert 'kreis' not in v


def test_vorschlaege_ohne_ort_beginnen_mit_volltext():
    v = _node("rb.rbVorschlaege('schul', kreise, gremien, z('')).map(x => [x.typ, x.wert])")
    assert v == [['text', 'schul'], ['gremium', 'Schulausschuss']]


def test_vorschlaege_stadt_muenster_nicht_doppelt_und_gewaehltes_fehlt():
    v = _node("rb.rbVorschlaege('stadt', kreise, gremien, z('')).map(x => [x.typ, x.text])")
    assert ['kreis', 'Stadt Münster'] not in v and ['ort', 'Stadt Münster'] in v
    v = _node("rb.rbVorschlaege('ahlen', kreise, gremien, z('ort=Ahlen')).map(x => x.typ)")
    assert v == ['text']
    assert _node("rb.rbVorschlaege('   ', kreise, gremien, z(''))") == []


def test_zustand_uebersteht_die_adresse():
    q = 'kreis=Kreis+Warendorf&ort=Bocholt&gremium=Rat&q=schul+sport&abg=0&zeit=woche'
    assert _node(f"rb.rbZuQuery(z({json.dumps(q)}))") == q
    assert _node("rb.rbZuQuery(z(''))") == ''
