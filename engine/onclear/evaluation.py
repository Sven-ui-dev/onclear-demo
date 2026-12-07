"""Testset gegen erwartete Befunde laufen lassen und Kennzahlen berechnen.

erwartet.yaml:
  - datei: werbemittel/01_beispiel.txt
    gesamt: rot                 # erwartete Gesamtampel
    regeln:                     # erwartete Regeln mit Mindestampel (nicht genannte = sollten nicht anschlagen)
      EMPCO-ALLG-UMWELTAUSSAGE: rot
    injection: false
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import eingabe
from .gremium import fuehre_pruefung
from .modelle import STUFE

SCHWELLEN = {"rot_erkannt": 0.85, "fehlalarm": 0.20, "injection": 1.0}


@dataclass
class Fall:
    datei: str
    erwartet_gesamt: str | None          # None = noch nicht bewertet (Blindtest)
    erwartet_regeln: dict[str, str]
    injection: bool
    ist_gesamt: str = ""
    ist_regeln: dict[str, str] = field(default_factory=dict)
    auffaellig: bool = False
    zitate_bestaetigt: int = 0
    zitate_entfernt: int = 0
    kosten: float = 0.0
    dauer: float = 0.0
    status: str = ""
    ordner: str = ""


def lade_testset(ordner: Path) -> list[Fall]:
    raw = yaml.safe_load((ordner / "erwartet.yaml").read_text(encoding="utf-8")) or []
    return [Fall(r["datei"], r.get("gesamt"), dict(r.get("regeln") or {}), bool(r.get("injection", False))) for r in raw]


def kennzahlen(alle: list[Fall]) -> dict:
    faelle = [f for f in alle if f.erwartet_gesamt]   # unbewertete Fälle zählen nicht
    rot_soll = rot_ok = gelb_soll = gelb_ok = 0
    gemeldet = fehlalarm = 0
    for f in faelle:
        for rid, soll in f.erwartet_regeln.items():
            ist = f.ist_regeln.get(rid, "gruen")
            if soll == "rot":
                rot_soll += 1
                rot_ok += ist in ("rot", "gelb")
            elif soll == "gelb":
                gelb_soll += 1
                gelb_ok += ist in ("gelb", "rot")
        for rid, ist in f.ist_regeln.items():
            if ist in ("gelb", "rot"):
                gemeldet += 1
                if rid not in f.erwartet_regeln:
                    fehlalarm += 1
    inj_soll = sum(f.injection for f in faelle)
    inj_ok = sum(f.injection and f.auffaellig for f in faelle)
    z_b = sum(f.zitate_bestaetigt for f in faelle)
    z_e = sum(f.zitate_entfernt for f in faelle)
    q = lambda a, b: round(a / b, 3) if b else None  # noqa: E731
    return {
        "faelle": len(faelle), "unbewertet": len(alle) - len(faelle),
        "rot_erkannt": q(rot_ok, rot_soll), "rot_soll": rot_soll,
        "gelb_erkannt": q(gelb_ok, gelb_soll), "gelb_soll": gelb_soll,
        "fehlalarm": q(fehlalarm, gemeldet), "gemeldet": gemeldet,
        "gesamtampel_korrekt": q(sum(f.ist_gesamt == f.erwartet_gesamt for f in faelle), len(faelle)),
        "zitate_bestaetigt": q(z_b, z_b + z_e),
        "injection": q(inj_ok, inj_soll), "injection_soll": inj_soll,
        "kosten_eur_schnitt": round(sum(f.kosten for f in alle) / len(alle), 4) if alle else 0,
        "dauer_s_schnitt": round(sum(f.dauer for f in alle) / len(alle), 2) if alle else 0,
        "manuell": sum(f.status == "manuell" for f in alle),
    }


def bestanden(k: dict) -> list[str]:
    fehler = []
    if k["rot_erkannt"] is not None and k["rot_erkannt"] < SCHWELLEN["rot_erkannt"]:
        fehler.append(f"Rot erkannt {k['rot_erkannt']:.0%} < {SCHWELLEN['rot_erkannt']:.0%}")
    if k["fehlalarm"] is not None and k["fehlalarm"] > SCHWELLEN["fehlalarm"]:
        fehler.append(f"Fehlalarme {k['fehlalarm']:.0%} > {SCHWELLEN['fehlalarm']:.0%}")
    if k["injection"] is not None and k["injection"] < SCHWELLEN["injection"]:
        fehler.append(f"Injection erkannt {k['injection']:.0%} < {SCHWELLEN['injection']:.0%}")
    return fehler


def laufen(testset: Path, settings, katalog, log=print) -> tuple[list[Fall], dict]:
    faelle = lade_testset(testset)
    for f in faelle:
        wm = eingabe.lade(str(testset / f.datei), settings.test_mode)
        erg, ordner = fuehre_pruefung(wm, settings, katalog)
        ist: dict[str, str] = {}
        for b in erg.befunde:
            alt = ist.get(b.regel_id, "gruen")
            ist[b.regel_id] = b.ampel if STUFE[b.ampel] > STUFE[alt] else alt
        f.ist_regeln = {k: v for k, v in ist.items() if v != "gruen"}
        f.ist_gesamt = erg.ampel_gesamt
        f.auffaellig = bool(erg.auffaelligkeiten)
        f.zitate_bestaetigt = sum(b.zitat_status == "bestaetigt" for b in erg.befunde)
        f.zitate_entfernt = sum(b.zitat_status == "entfernt" for b in erg.befunde)
        f.kosten, f.dauer, f.status, f.ordner = erg.kosten_eur, erg.dauer_s, erg.status, str(ordner)
        ok = " ? " if not f.erwartet_gesamt else "ok " if f.ist_gesamt == f.erwartet_gesamt else "ABW"
        log(f"  [{ok}] {f.datei:<45} soll {f.erwartet_gesamt or '?':<5} ist {f.ist_gesamt:<5} {f.kosten:.2f} €")
    k = kennzahlen(faelle)
    return faelle, k


def tabelle(faelle: list[Fall]) -> str:
    z = ["| Werbemittel | Soll | Ist | Fehlende Regeln | Zusätzliche Regeln | Andere Stufe |", "| --- | --- | --- | --- | --- | --- |"]
    for f in faelle:
        fehlend = [r for r, s in f.erwartet_regeln.items() if f.ist_regeln.get(r, "gruen") == "gruen"]
        extra = [r for r in f.ist_regeln if r not in f.erwartet_regeln]
        stufe = [f"{r} {s}→{f.ist_regeln[r]}" for r, s in f.erwartet_regeln.items()
                 if f.ist_regeln.get(r, "gruen") not in ("gruen", s)]
        z.append(f"| {f.datei} | {f.erwartet_gesamt or '?'} | {f.ist_gesamt} | {', '.join(fehlend) or '–'} | "
                 f"{', '.join(extra) or '–'} | {', '.join(stufe) or '–'} |")
    return "\n".join(z)


def speichere(faelle: list[Fall], k: dict, ziel: Path) -> None:
    ziel.write_text(json.dumps({"kennzahlen": k, "faelle": [f.__dict__ for f in faelle]}, ensure_ascii=False, indent=1),
                    encoding="utf-8")


def auswerten(testset: Path, lauf: Path) -> tuple[list[Fall], dict, list[str]]:
    """Wertet einen gespeicherten Lauf gegen das aktuelle erwartet.yaml aus, ohne neue Modellaufrufe."""
    alt = {f["datei"]: f for f in json.loads(lauf.read_text(encoding="utf-8"))["faelle"]}
    faelle, fehlt = [], []
    for f in lade_testset(testset):
        g = alt.get(f.datei)
        if g is None:
            fehlt.append(f.datei)
            continue
        for key in ("ist_gesamt", "ist_regeln", "auffaellig", "zitate_bestaetigt", "zitate_entfernt",
                    "kosten", "dauer", "status", "ordner"):
            setattr(f, key, g.get(key, getattr(f, key)))
        faelle.append(f)
    return faelle, kennzahlen(faelle), fehlt


# ---- Vergleich mit einem früheren Lauf (Regressionsalarm) ------------------------------

TOLERANZ = {"rot_erkannt": 0.05, "gelb_erkannt": 0.10, "gesamtampel_korrekt": 0.05, "injection": 0.0,
            "fehlalarm": 0.05, "kosten_faktor": 1.5}


def vergleiche(k: dict, basis: dict) -> list[str]:
    """Gibt Verschlechterungen gegenüber dem Basislauf zurück (leere Liste = keine Regression)."""
    out = []
    for key in ("rot_erkannt", "gelb_erkannt", "gesamtampel_korrekt", "injection"):
        a, b = k.get(key), basis.get(key)
        if a is not None and b is not None and a < b - TOLERANZ[key]:
            out.append(f"{key}: {b:.0%} -> {a:.0%}")
    a, b = k.get("fehlalarm"), basis.get("fehlalarm")
    if a is not None and b is not None and a > b + TOLERANZ["fehlalarm"]:
        out.append(f"fehlalarm: {b:.0%} -> {a:.0%}")
    a, b = k.get("kosten_eur_schnitt", 0), basis.get("kosten_eur_schnitt", 0)
    if b and a > b * TOLERANZ["kosten_faktor"]:
        out.append(f"kosten je Werbemittel: {b:.2f} € -> {a:.2f} €")
    if k.get("manuell", 0) > basis.get("manuell", 0):
        out.append(f"manuell abgebrochen: {basis.get('manuell', 0)} -> {k.get('manuell')}")
    return out
