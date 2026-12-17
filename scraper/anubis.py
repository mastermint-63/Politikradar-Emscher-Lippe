"""Freigabe-Cookie für Ratsinfosysteme hinter dem Bot-Schutz Anubis.

Der LWL (allris.lwl.org) prüft seit 29.10.2026 jeden Client per JavaScript-
Rechenaufgabe ("Dein Browser wird geprüft!"), auch ehrliche User-Agents.
Ein normales Chromium-Fenster besteht die Prüfung in ~1 s und erhält ein
Cookie (techaro.lol-anubis-auth), das 7 Tage gilt. Mit diesem Cookie und dem
User-Agent des Browsers kommt requests durch (Test 01.12.2026).

Deshalb: Cookie zwischenspeichern (data/anubis.json) und das Browserfenster
nur öffnen, wenn kein Cookie mehr mindestens MINDEST_REST_S gilt. Praktisch
also etwa einmal pro Woche statt bei jedem Lauf.
"""
import json
import os
import time
from urllib.parse import urlparse

import requests

ANUBIS_MARKER = 'anubis'
AUTH_COOKIE = 'techaro.lol-anubis-auth'
MINDEST_REST_S = 36 * 3600
PRUEF_TIMEOUT_S = 60
OFFSCREEN_ARGS = ["--window-position=-2400,-2400", "--window-size=1280,900"]
CACHE_DATEI = os.environ.get(
    'POLITIKRADAR_ANUBIS_DATEI',
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'anubis.json'),
)

# host -> {"user_agent": str, "cookies": [{name, value, domain, path, expires}]}
FREIGABEN: dict[str, dict] = {}


def _lade_cache() -> dict:
    try:
        with open(CACHE_DATEI, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _speichere_cache(daten: dict) -> None:
    os.makedirs(os.path.dirname(CACHE_DATEI), exist_ok=True)
    tmp = CACHE_DATEI + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CACHE_DATEI)


def gueltig(freigabe: dict | None, jetzt: float | None = None) -> bool:
    """Gilt das Auth-Cookie noch mindestens MINDEST_REST_S?"""
    if not freigabe:
        return False
    jetzt = time.time() if jetzt is None else jetzt
    for c in freigabe.get('cookies', []):
        if c.get('name') == AUTH_COOKIE:
            return c.get('expires', 0) - jetzt >= MINDEST_REST_S
    return False


def braucht_freigabe(url: str, headers: dict, freigabe: dict | None = None) -> bool:
    """Liefert der Server statt der Seite die Anubis-Prüfung?

    Mit freigabe wird deren Cookie mitgeschickt: So fällt auf, wenn der Server
    ein Cookie vor dessen Ablauf verwirft (LWL 15.12.2026, neuer Schlüssel)."""
    if freigabe:
        headers = {**headers, 'User-Agent': freigabe['user_agent']}
        cookies = {c['name']: c['value'] for c in freigabe.get('cookies', [])}
    else:
        cookies = None
    try:
        r = requests.get(url, headers=headers, cookies=cookies, timeout=15)
    except requests.RequestException:
        return False  # Erreichbarkeit meldet der Scraper selbst
    text = r.text.lower()
    return ANUBIS_MARKER in text or 'within.website' in text


def _browser_freigabe(url: str) -> dict:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, args=OFFSCREEN_ARGS)
        try:
            ctx = browser.new_context(locale='de-DE')
            page = ctx.new_page()
            page.goto(url, timeout=30000)
            ende = time.monotonic() + PRUEF_TIMEOUT_S
            while True:
                cookies = ctx.cookies()
                if any(c['name'] == AUTH_COOKIE for c in cookies):
                    break
                if time.monotonic() > ende:
                    raise RuntimeError(f"Anubis-Prüfung nicht bestanden ({urlparse(url).hostname})")
                time.sleep(1)
            ua = page.evaluate('navigator.userAgent')
        finally:
            browser.close()
    return {
        'user_agent': ua,
        'cookies': [
            {k: c[k] for k in ('name', 'value', 'domain', 'path', 'expires')}
            for c in cookies if 'JSESSIONID' not in c['name']
        ],
    }


def vorbereiten(urls: list[str], headers: dict, log=print) -> None:
    """Sorgt für gültige Freigaben aller Hosts, die Anubis vorschalten.

    Muss vor dem parallelen Abruf laufen (ein Browser, nacheinander)."""
    cache = _lade_cache()
    geaendert = False
    for url in dict.fromkeys(urls):
        host = urlparse(url).hostname or ''
        if gueltig(cache.get(host)):
            if not braucht_freigabe(url, headers, cache[host]):
                FREIGABEN[host] = cache[host]
                continue
            log(f"Anubis: {host} verwirft das gespeicherte Cookie vor Ablauf")
        elif not braucht_freigabe(url, headers):
            continue
        log(f"Anubis: {host} verlangt Browserprüfung, hole Freigabe per Chromium...")
        try:
            cache[host] = _browser_freigabe(url)
            FREIGABEN[host] = cache[host]
            geaendert = True
            log(f"Anubis: Freigabe für {host} erhalten")
        except Exception as e:  # Scraper meldet die Quelle dann als Fehler
            log(f"  FEHLER bei Anubis-Freigabe {host}: {e}")
    if geaendert:
        _speichere_cache(cache)


def anwenden(session: requests.Session, url: str, headers: dict) -> dict:
    """Setzt Cookies der Freigabe in die Session, gibt passende Header zurück."""
    freigabe = FREIGABEN.get(urlparse(url).hostname or '')
    if not freigabe:
        return headers
    for c in freigabe['cookies']:
        session.cookies.set(c['name'], c['value'], domain=c['domain'], path=c['path'])
    return {**headers, 'User-Agent': freigabe['user_agent']}
