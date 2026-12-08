"""Harte Regeln: entscheiden ohne KI anhand von Mustern und extrahierten Merkmalen.

Ein Rot aus einer harten Regel kann im Gremium nicht überstimmt werden.
"""
from __future__ import annotations

import re

from .katalog import Katalog, Regel
from .modelle import Aussage, Befund


def _bedingung(wenn: dict, merkmale: dict) -> bool:
    for key, soll in wenn.items():
        ist = merkmale.get(key)
        if isinstance(soll, list):
            if ist not in soll:
                return False
        elif soll is False:
            # Nur ein ausdrücklich verneintes Merkmal löst aus; fehlend heißt unbekannt.
            if ist is not False:
                return False
        elif ist != soll:
            return False
    return True


def _befund(regel: Regel, aussage_id: str, ampel: str, grund: str) -> Befund:
    return Befund(aussage_id=aussage_id, regel_id=regel.id, regel_version=regel.version,
                  quelle="harte_regel", ampel=ampel, begruendung=grund,
                  umformulierung=regel.umformulierung or None, fundstelle=regel.fundstelle,
                  fundstelle_geprueft=regel.fundstelle_geprueft)


def pruefe_regel(regel: Regel, aussagen: list[Aussage], merkmale: dict, text: str = "") -> list[Befund]:
    art = regel.pruefung.get("art")
    out: list[Befund] = []
    # Ausnahme, die irgendwo im Werbemittel stehen darf (z. B. eine Fundstelle in der Fußnote)
    gesamt_muster = regel.pruefung.get("ausnahme_gesamt_muster", [])
    einzel_ausnahme: list[str] = []
    if gesamt_muster:
        treffer = [a for a in aussagen if regel.trifft_text(a.text)]
        if len(treffer) <= 1:
            # Eine einzige betroffene Aussage: die Ausnahme darf irgendwo stehen (z. B. Fußnote)
            gesamt = text + "\n" + "\n".join(a.text for a in aussagen)
            if any(re.search(m, gesamt, re.IGNORECASE) for m in gesamt_muster):
                return out
        else:
            # Mehrere betroffene Aussagen (z. B. zwei Testurteile): jede braucht ihre eigene Ausnahme
            einzel_ausnahme = gesamt_muster

    if art == "muster_ohne_merkmal":
        if merkmale.get(regel.pruefung["merkmal"]) is True:
            return []
        ausnahmen = [re.compile(m, re.IGNORECASE) for m in regel.pruefung.get("ausnahme_muster", []) + einzel_ausnahme]
        for a in aussagen:
            if any(x.search(a.text) for x in ausnahmen):
                continue
            hits = regel.trifft_text(a.text)
            if hits:
                out.append(_befund(regel, a.id, regel.ergebnis,
                                   f"Gefunden: „{hits[0]}“. {regel.hinweis}"))

    elif art == "muster_mit_bedingung":
        bed = [m.lower() for m in regel.pruefung.get("bedingung_muster", [])]
        gesamt = " ".join(a.text for a in aussagen).lower()
        bedingung = any(b in gesamt for b in bed) or merkmale.get(regel.pruefung.get("oder_merkmal", "")) is True
        if bedingung:
            for a in aussagen:
                hits = regel.trifft_text(a.text)
                if hits:
                    out.append(_befund(regel, a.id, regel.ergebnis,
                                       f"„{hits[0]}“ in Verbindung mit Kompensation. {regel.hinweis}"))

    elif art == "siegel":
        for s in merkmale.get("siegel") or []:
            if s.get("art") == "eigen":
                out.append(_befund(regel, "gesamt", "rot", f"Eigenes Siegel „{s.get('name')}“. {regel.hinweis}"))
            elif s.get("art") == "unbekannt":
                out.append(_befund(regel, "gesamt", "gelb",
                                   f"Siegel „{s.get('name')}“: Zertifizierungssystem nicht erkennbar, Nachweis anfordern."))

    elif art == "merkmal_stufen":
        bezug = [re.compile(m, re.IGNORECASE) for m in regel.pruefung.get("bezug_muster", [])]
        for stufe in regel.pruefung.get("stufen", []):
            if _bedingung(stufe["wenn"], merkmale):
                ziele = [a.id for a in aussagen if any(p.search(a.text) for p in bezug)] if bezug else []
                for aid in ziele or ["gesamt"]:
                    out.append(_befund(regel, aid, stufe["ergebnis"], stufe.get("hinweis", regel.hinweis)))
                break
    else:
        raise ValueError(f"Unbekannte Prüfart '{art}' in Regel {regel.id}")
    return out


def pruefe_alle(katalog: Katalog, aussagen: list[Aussage], merkmale: dict, text: str = "") -> list[Befund]:
    befunde: list[Befund] = []
    for r in katalog.harte:
        befunde.extend(pruefe_regel(r, aussagen, merkmale, text))
    return befunde


ANERKANNT = re.compile(r"blaue[nmr]?\s+engel|eu[- ]?ecolabel|eu-umweltzeichen|nordic\s+swan|nordischer\s+schwan|"
                       r"österreichische[sn]?\s+umweltzeichen", re.I)
TESTURTEIL = re.compile(r"stiftung\s+warentest|öko-?test|testsieger|testurteil|\btest\b|kundenbewertung|trusted\s+shops", re.I)


MENGE = re.compile(r"(?<![\d.,=])(\d{1,4}(?:[.,]\d{1,3})?)\s*(kg|g|l|ml)\b(?!\s*=)", re.I)


def _ist_eine_einheit(zahl: str, einheit: str) -> bool:
    z = zahl.replace(".", "").replace(",", ".") if "," in zahl or zahl.count(".") == 1 and len(zahl.split(".")[1]) == 3 else zahl
    try:
        wert = float(z)
    except ValueError:
        return False
    e = einheit.lower()
    return (e in ("kg", "l") and wert == 1) or (e in ("g", "ml") and wert == 1000)


def merkmale_nachbearbeiten(merkmale: dict, text: str) -> list[str]:
    """Korrigiert Merkmale des Extraktors mit festen Listen. Gibt die Korrekturen zurück (fürs Protokoll)."""
    korr = []
    siegel = []
    for s in merkmale.get("siegel") or []:
        name = s.get("name", "")
        if TESTURTEIL.search(name):
            korr.append(f"Siegel '{name}' ist ein Testurteil, kein Nachhaltigkeitssiegel")
            continue
        if ANERKANNT.search(name) and s.get("art") != "staatlich":
            korr.append(f"Siegel '{name}' als staatlich anerkanntes Umweltzeichen eingestuft")
            s = {**s, "art": "staatlich"}
        siegel.append(s)
    merkmale["siegel"] = siegel
    if merkmale.get("ware_nach_menge") and merkmale.get("grundpreis_angegeben") is False:
        mengen = MENGE.findall(text)
        if mengen and all(_ist_eine_einheit(z, e) for z, e in mengen):
            merkmale["grundpreis_angegeben"] = True
            korr.append("grundpreis_angegeben = true: Menge entspricht genau 1 kg/1 l, Grundpreis = Gesamtpreis (§ 4 Abs. 1 PAngV)")
    if any(ANERKANNT.search(s.get("name", "")) for s in siegel) and not merkmale.get("anerkannte_umweltleistung"):
        merkmale["anerkannte_umweltleistung"] = True
        korr.append("anerkannte_umweltleistung = true wegen anerkanntem Umweltzeichen")
    return korr


def zuordnung_per_muster(katalog: Katalog, aussagen: list[Aussage]) -> dict[str, set[str]]:
    """Ordnet Aussagen Wertungsregeln über Muster zu (Rechercheur, Teil ohne KI)."""
    out: dict[str, set[str]] = {a.id: set() for a in aussagen}
    for r in katalog.wertung:
        for a in aussagen:
            if r.trifft_text(a.text):
                out[a.id].add(r.id)
    return out
