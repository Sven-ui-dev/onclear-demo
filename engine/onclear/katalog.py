"""Regelkatalog laden, prüfen und versionieren."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PFLICHT = ["id", "titel", "modul", "version", "gueltig_ab", "typ", "fundstelle", "normtext_ref"]


class KatalogFehler(ValueError):
    pass


@dataclass
class Regel:
    id: str
    titel: str
    modul: str
    version: int
    gueltig_ab: str
    typ: str  # hart | wertung
    fundstelle: str
    fundstelle_geprueft: bool
    normtext_ref: list[str]
    muster: list[re.Pattern] = field(default_factory=list)
    merkmale: list[str] = field(default_factory=list)
    pruefung: dict = field(default_factory=dict)
    ergebnis: str = "rot"
    pruefauftrag: str = ""
    ergebnis_bei_zweifel: str = "gelb"
    hinweis: str = ""
    umformulierung: str = ""
    abgenommen_von: str | None = None
    liste: str | None = None   # Name einer Liste zugelassener Angaben, z. B. "health_claims"
    nur_muster: bool = False   # Zuordnung nur über Muster; Rechercheur und Red-Team dürfen sie nicht ergänzen
    ausnahmen: list[re.Pattern] = field(default_factory=list)

    def ausgeschlossen(self, text: str) -> bool:
        """True, wenn ein Ausnahmemuster greift. Gilt auch für Zuordnungen durch Modelle."""
        return any(x.search(text) for x in self.ausnahmen)

    def trifft_text(self, text: str) -> list[str]:
        """Gibt die gefundenen Textstellen zurück (leer, wenn kein Muster passt oder eine Ausnahme greift)."""
        if self.ausgeschlossen(text):
            return []
        hits = []
        for p in self.muster:
            m = p.search(text)
            if m:
                hits.append(m.group(0))
        return hits

    def kurz(self) -> dict:
        return {"id": self.id, "titel": self.titel, "typ": self.typ, "fundstelle": self.fundstelle}


@dataclass
class Katalog:
    regeln: list[Regel]
    hash: str
    quelle: Path

    def get(self, regel_id: str) -> Regel | None:
        return next((r for r in self.regeln if r.id == regel_id), None)

    @property
    def harte(self) -> list[Regel]:
        return [r for r in self.regeln if r.typ == "hart"]

    @property
    def wertung(self) -> list[Regel]:
        return [r for r in self.regeln if r.typ == "wertung"]

    @property
    def version(self) -> str:
        return f"v1-{self.hash[:10]}"


def _regel(raw: dict, datei: Path) -> Regel:
    for key in PFLICHT:
        if key not in raw:
            raise KatalogFehler(f"{datei.name}: Regel {raw.get('id', '?')} ohne Feld '{key}'")
    if raw["typ"] not in ("hart", "wertung"):
        raise KatalogFehler(f"{raw['id']}: typ muss 'hart' oder 'wertung' sein")
    aus = raw.get("ausloeser") or {}
    try:
        muster = [re.compile(m, re.IGNORECASE) for m in aus.get("muster", [])]
    except re.error as e:
        raise KatalogFehler(f"{raw['id']}: ungültiges Muster ({e})") from None
    if raw["typ"] == "hart" and not raw.get("pruefung"):
        raise KatalogFehler(f"{raw['id']}: harte Regel ohne 'pruefung'")
    if raw["typ"] == "wertung" and not raw.get("pruefauftrag"):
        raise KatalogFehler(f"{raw['id']}: Wertungsregel ohne 'pruefauftrag'")
    refs = raw["normtext_ref"]
    return Regel(
        id=raw["id"], titel=raw["titel"], modul=raw["modul"], version=int(raw["version"]),
        gueltig_ab=str(raw["gueltig_ab"]), typ=raw["typ"], fundstelle=raw["fundstelle"],
        fundstelle_geprueft=bool(raw.get("fundstelle_geprueft", False)),
        normtext_ref=refs if isinstance(refs, list) else [refs],
        muster=muster, merkmale=list(aus.get("merkmale", [])), pruefung=raw.get("pruefung") or {},
        ergebnis=raw.get("ergebnis", "rot"), pruefauftrag=(raw.get("pruefauftrag") or "").strip(),
        ergebnis_bei_zweifel=raw.get("ergebnis_bei_zweifel", "gelb"), hinweis=raw.get("hinweis", ""),
        umformulierung=raw.get("umformulierung", ""), abgenommen_von=raw.get("abgenommen_von"),
        liste=raw.get("liste"), nur_muster=bool(raw.get("nur_muster", False)),
        ausnahmen=[re.compile(m, re.IGNORECASE) for m in aus.get("ausnahme_muster", [])],
    )


def lade(katalog_dir: Path, module: list[str] | None = None) -> Katalog:
    dateien = sorted(katalog_dir.glob("*/*.yaml"))
    if module:
        dateien = [d for d in dateien if d.parent.name in module]
    if not dateien:
        raise KatalogFehler(f"Keine Katalogdateien in {katalog_dir}")
    regeln: list[Regel] = []
    h = hashlib.sha256()
    for d in dateien:
        text = d.read_text(encoding="utf-8")
        h.update(d.relative_to(katalog_dir).as_posix().encode() + b"\0" + text.encode())
        for raw in yaml.safe_load(text) or []:
            regeln.append(_regel(raw, d))
    ids = [r.id for r in regeln]
    doppelt = {i for i in ids if ids.count(i) > 1}
    if doppelt:
        raise KatalogFehler(f"Doppelte Regel-IDs: {sorted(doppelt)}")
    return Katalog(regeln, h.hexdigest(), katalog_dir)


def katalog_json(k: Katalog) -> str:
    return json.dumps([r.kurz() for r in k.regeln], ensure_ascii=False, indent=1)
