"""Tests für scraper/anubis.py (LWL hinter Anubis seit 29.10.2026)."""
import json
import os
import sys
import time
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from scraper import anubis

URL = 'https://allris.example.org/public/si010'


def _freigabe(rest_s):
    return {'user_agent': 'Mozilla/5.0 Testbrowser',
            'cookies': [{'name': anubis.AUTH_COOKIE, 'value': 'jwt', 'domain': 'allris.example.org',
                         'path': '/', 'expires': time.time() + rest_s}]}


def test_gueltig_nur_mit_ausreichender_restlaufzeit():
    assert anubis.gueltig(_freigabe(5 * 86400))
    assert not anubis.gueltig(_freigabe(3600))
    assert not anubis.gueltig(None)
    assert not anubis.gueltig({'cookies': [{'name': 'anders', 'expires': time.time() + 9e6}]})


def test_anwenden_setzt_cookie_und_user_agent(monkeypatch):
    monkeypatch.setattr(anubis, 'FREIGABEN', {'allris.example.org': _freigabe(5 * 86400)})
    s = requests.Session()
    h = anubis.anwenden(s, URL, {'User-Agent': 'alt', 'Accept': 'x'})
    assert h == {'User-Agent': 'Mozilla/5.0 Testbrowser', 'Accept': 'x'}
    assert s.cookies.get(anubis.AUTH_COOKIE) == 'jwt'


def test_anwenden_ohne_freigabe_unveraendert(monkeypatch):
    monkeypatch.setattr(anubis, 'FREIGABEN', {})
    h = {'User-Agent': 'alt'}
    assert anubis.anwenden(requests.Session(), URL, h) is h


def test_gueltiger_cache_oeffnet_keinen_browser(tmp_path, monkeypatch):
    datei = tmp_path / 'anubis.json'
    datei.write_text(json.dumps({'allris.example.org': _freigabe(5 * 86400)}))
    monkeypatch.setattr(anubis, 'CACHE_DATEI', str(datei))
    monkeypatch.setattr(anubis, 'FREIGABEN', {})
    browser = MagicMock()
    monkeypatch.setattr(anubis, '_browser_freigabe', browser)
    with patch('scraper.anubis.requests.get') as get:
        get.return_value.text = '<html>Sitzungskalender</html>'
        anubis.vorbereiten([URL], {})
    browser.assert_not_called()
    assert get.call_count == 1
    assert get.call_args.kwargs['cookies'] == {anubis.AUTH_COOKIE: 'jwt'}
    assert 'allris.example.org' in anubis.FREIGABEN


def test_verworfenes_cookie_holt_neu(tmp_path, monkeypatch):
    """Server lehnt ein zeitlich gültiges Cookie ab (LWL 15.12.2026)."""
    datei = tmp_path / 'anubis.json'
    datei.write_text(json.dumps({'allris.example.org': _freigabe(5 * 86400)}))
    monkeypatch.setattr(anubis, 'CACHE_DATEI', str(datei))
    monkeypatch.setattr(anubis, 'FREIGABEN', {})
    neu = _freigabe(7 * 86400)
    neu['cookies'][0]['value'] = 'neu'
    browser = MagicMock(return_value=neu)
    monkeypatch.setattr(anubis, '_browser_freigabe', browser)
    with patch('scraper.anubis.requests.get') as get:
        get.return_value.text = "<title>Making sure you're not a bot!</title> anubis"
        anubis.vorbereiten([URL], {})
    browser.assert_called_once()
    assert anubis.FREIGABEN['allris.example.org']['cookies'][0]['value'] == 'neu'
    assert json.loads(datei.read_text())['allris.example.org']['cookies'][0]['value'] == 'neu'


def test_abgelaufen_holt_neu_und_speichert(tmp_path, monkeypatch):
    datei = tmp_path / 'd' / 'anubis.json'
    monkeypatch.setattr(anubis, 'CACHE_DATEI', str(datei))
    monkeypatch.setattr(anubis, 'FREIGABEN', {})
    monkeypatch.setattr(anubis, 'braucht_freigabe', lambda u, h: True)
    monkeypatch.setattr(anubis, '_browser_freigabe', lambda u: _freigabe(7 * 86400))
    anubis.vorbereiten([URL], {})
    assert anubis.gueltig(json.loads(datei.read_text())['allris.example.org'])
    assert oct(os.stat(datei).st_mode & 0o777) == '0o600'


def test_ohne_schutz_kein_browser(tmp_path, monkeypatch):
    monkeypatch.setattr(anubis, 'CACHE_DATEI', str(tmp_path / 'a.json'))
    monkeypatch.setattr(anubis, 'FREIGABEN', {})
    monkeypatch.setattr(anubis, 'braucht_freigabe', lambda u, h: False)
    browser = MagicMock()
    monkeypatch.setattr(anubis, '_browser_freigabe', browser)
    anubis.vorbereiten([URL], {})
    browser.assert_not_called()
    assert not (tmp_path / 'a.json').exists()
