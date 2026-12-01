"""Konfiguration der Ratsinformationssysteme im Emscher-Lippe-Raum."""

from enum import Enum
from dataclasses import dataclass


class SystemTyp(Enum):
    SESSIONNET = "sessionnet"
    RATSINFO = "ratsinfo"
    ALLRIS = "allris"
    GREMIENINFO = "gremieninfo"
    NICHT_UNTERSTUETZT = "nicht_unterstuetzt"


class Kreis(Enum):
    """Gebiete im Emscher-Lippe-Raum, in der Reihenfolge der Filter-Menüs.

    Die Kreisverwaltung gehört zum Kreis Recklinghausen (seit 12/2026), damit
    der Filter "Ganzer Kreis" auch den Kreistag zeigt. Unter REGION stehen die
    überörtlichen Stellen: RVR, VRR, LWL und die drei Bezirksregierungen
    (Münster, Arnsberg, Düsseldorf; Entscheidung des Nutzers vom 01.12.2026).
    """
    RECKLINGHAUSEN = "Kreis Recklinghausen"
    STAEDTE = "Bottrop und Gelsenkirchen"
    REGION = "Region und Verbände"


@dataclass
class Stadt:
    name: str
    einwohner: int
    url: str
    typ: SystemTyp
    kreis: Kreis


def erkenne_systemtyp(url: str) -> SystemTyp:
    """Erkennt den Systemtyp anhand der URL."""
    if "si0046" in url:
        return SystemTyp.SESSIONNET
    if "ratsinfomanagement.net" in url:
        return SystemTyp.RATSINFO
    return SystemTyp.NICHT_UNTERSTUETZT


STAEDTE = [
    # Region und Verbände
    Stadt("Regionalverband Ruhr (RVR)", 0, "https://www.ruhrparlament.de", SystemTyp.GREMIENINFO, Kreis.REGION),
    Stadt("Verkehrsverbund Rhein-Ruhr (VRR)", 0, "https://zvis.vrr.de/bi/si0046.asp", SystemTyp.SESSIONNET, Kreis.REGION),
    # LWL: ALLRIS hinter dem Bot-Schutz Anubis (scraper/anubis.py, wie im Münsterland-Projekt)
    Stadt("LWL", 0, "https://allris.lwl.org/public/", SystemTyp.ALLRIS, Kreis.REGION),
    # Regionalräte der Bezirksregierungen (SD.NET RIM auf eigener Domain, 12/2026 ohne WAF)
    Stadt("Bezirksregierung Münster", 0, "https://www.regionalrat-muenster.nrw.de/", SystemTyp.RATSINFO, Kreis.REGION),
    Stadt("Bezirksregierung Arnsberg", 0, "https://www.regionalrat-arnsberg.nrw.de/", SystemTyp.RATSINFO, Kreis.REGION),
    Stadt("Bezirksregierung Düsseldorf", 0, "https://www.regionalrat-duesseldorf.nrw.de/", SystemTyp.RATSINFO, Kreis.REGION),
    # Kreisverwaltung
    Stadt("Kreis Recklinghausen", 620000, "https://kvrecklinghausen.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),

    # Emscher-Lippe-Städte
    Stadt("Bottrop", 116000, "https://ratsinfo-bottrop.de", SystemTyp.RATSINFO, Kreis.STAEDTE),
    Stadt("Castrop-Rauxel", 73000, "https://castroprauxel.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),
    Stadt("Datteln", 34000, "https://datteln.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),
    Stadt("Dorsten", 75000, "https://dorsten.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),
    Stadt("Gelsenkirchen", 261000, "https://ratsinformation.gelsenkirchen.de", SystemTyp.ALLRIS, Kreis.STAEDTE),
    Stadt("Gladbeck", 76000, "https://gladbeck.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),
    Stadt("Haltern am See", 37000, "https://haltern.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),
    Stadt("Herten", 61000, "https://herten.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),
    Stadt("Marl", 84000, "https://marl.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),
    Stadt("Oer-Erkenschwick", 29000, "https://oer-erkenschwick.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),
    Stadt("Recklinghausen", 112000, "https://stadt-recklinghausen.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),
    Stadt("Waltrop", 29000, "https://waltrop.gremien.info", SystemTyp.GREMIENINFO, Kreis.RECKLINGHAUSEN),
]


# Überörtliche Quellen: Name der Quelle ->
# (Kurzname für Auswahl-Tags und Suche, Erläuterung, weitere Suchwörter).
# Im Menü ihres Gebiets stehen sie getrennt von den Städten.
UEBEROERTLICH = {
    "Kreis Recklinghausen": ("Kreistag Recklinghausen", "nur Kreistag und Ausschüsse", "Kreisverwaltung Kreisausschuss Vest"),
    "Regionalverband Ruhr (RVR)": ("RVR", "Ruhrparlament", "Regionalverband Ruhr Verbandsversammlung"),
    "Verkehrsverbund Rhein-Ruhr (VRR)": ("VRR", "Zweckverband", "Verkehrsverbund Rhein-Ruhr Nahverkehr"),
    "LWL": ("LWL", "Landschaftsverband Westfalen-Lippe", "Landschaftsversammlung Landschaftsausschuss"),
    "Bezirksregierung Münster": ("Bezirksregierung Münster", "Regionalrat", "Regierungsbezirk"),
    "Bezirksregierung Arnsberg": ("Bezirksregierung Arnsberg", "Regionalrat", "Regierungsbezirk"),
    "Bezirksregierung Düsseldorf": ("Bezirksregierung Düsseldorf", "Regionalrat", "Regierungsbezirk"),
}

# Gebiete ohne eigenen Kreistag: Beschriftung des Eintrags für alles und
# Erläuterung in der Suche.
SAMMELGEBIETE = {
    Kreis.STAEDTE: ("Beide Städte", "kreisfreie Städte"),
    Kreis.REGION: ("Alle", "RVR, VRR, LWL und Bezirksregierungen"),
}


def get_staedte_nach_typ(typ: SystemTyp) -> list[Stadt]:
    """Gibt alle Städte eines bestimmten Systemtyps zurück."""
    return [s for s in STAEDTE if s.typ == typ]


def get_staedte_nach_kreis(kreis: Kreis) -> list[Stadt]:
    """Gibt alle Städte eines Kreises zurück."""
    return [s for s in STAEDTE if s.kreis == kreis]


def get_unterstuetzte_staedte() -> list[Stadt]:
    """Gibt alle Städte mit unterstütztem Systemtyp zurück."""
    return [s for s in STAEDTE if s.typ != SystemTyp.NICHT_UNTERSTUETZT]
