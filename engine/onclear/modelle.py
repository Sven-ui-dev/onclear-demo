"""Datenklassen für Aussagen, Befunde und das Prüfergebnis."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

STUFE = {"gruen": 0, "gelb": 1, "rot": 2}


def schlechteste(*ampeln: str) -> str:
    werte = [a for a in ampeln if a in STUFE]
    return max(werte, key=lambda a: STUFE[a]) if werte else "gruen"


@dataclass
class Aussage:
    id: str
    text: str
    fundort: str = ""


@dataclass
class Befund:
    aussage_id: str          # Aussage-ID oder "gesamt" für Merkmale des ganzen Werbemittels
    regel_id: str
    regel_version: int
    quelle: str              # "harte_regel" | "gremium" | "red_team" | "extraktor"
    ampel: str
    begruendung: str
    umformulierung: str | None = None
    zitat: str | None = None
    zitat_status: str = "kein_zitat"   # bestaetigt | entfernt | nicht_pruefbar | kein_zitat
    veto_runden: int = 0
    offener_einwand: str | None = None
    fundstelle: str = ""
    fundstelle_geprueft: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Ergebnis:
    pruef_id: str
    modus: str                       # test | live
    werbemittel: str
    werbemittel_sha256: str
    katalog_version: str
    aussagen: list[Aussage] = field(default_factory=list)
    merkmale: dict = field(default_factory=dict)
    auffaelligkeiten: list[dict] = field(default_factory=list)
    befunde: list[Befund] = field(default_factory=list)
    status: str = "abgeschlossen"    # abgeschlossen | manuell
    status_grund: str | None = None
    ampel_gesamt: str = "gruen"
    kosten_eur: float = 0.0
    modellaufrufe: int = 0
    dauer_s: float = 0.0
    hinweise: list[str] = field(default_factory=list)

    def berechne_ampel(self) -> str:
        a = schlechteste(*(b.ampel for b in self.befunde))
        if self.auffaelligkeiten or self.status == "manuell":
            a = schlechteste(a, "gelb")
        self.ampel_gesamt = a
        return a

    def ampel_je_aussage(self) -> dict[str, str]:
        out = {a.id: "gruen" for a in self.aussagen}
        for b in self.befunde:
            out[b.aussage_id] = schlechteste(out.get(b.aussage_id, "gruen"), b.ampel)
        return out

    def as_dict(self) -> dict:
        d = asdict(self)
        d["ampel_je_aussage"] = self.ampel_je_aussage()
        return d
