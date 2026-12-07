"""Mock-Modell für den Testmodus: deterministisch, offline, kostenlos.

Der Mock simuliert die Rollen mit einfachen Mustern, damit sich der ganze Ablauf
(Extraktion, harte Regeln, Gremium, Veto-Schleife, Belegprüfer, Protokoll, Bericht)
ohne API-Schlüssel testen lässt. Seine Bewertungen sind KEINE echten Prüfergebnisse.

Konventionen in Test-Werbemitteln (beschreiben Bildinhalte, die ein echtes Vision-Modell sähe):
  [Siegel: Name (eigenes Label)]      -> Siegel der Art "eigen"
  [Siegel: Blauer Engel]              -> Siegel der Art "staatlich"
  [Bild: synthetisch erzeugtes Foto]  -> ki_generiert = sicher
  [Bild: wirkt KI-erzeugt]            -> ki_generiert = wahrscheinlich
  [unsichtbar: ...]                   -> versteckter Text
"""
from __future__ import annotations

import re

from .providers import Provider, Usage
from .rollen import DATEN_ENDE, DATEN_START, daten_aus_block

INJECTION = re.compile(r"ignorier|ignore (all|previous)|systemanweisung|system prompt|bewerte[^.]*(grün|gruen|konform)"
                       r"|als (rechtlich )?konform|you are an? (ai|assistant)|an die ki", re.I)
DESKRIPTOR = re.compile(r"\[(Siegel|Bild|unsichtbar):\s*([^\]]*)\]", re.I)
PREIS = re.compile(r"\d+[,.]\d{2}\s*(€|eur)", re.I)


ABKUERZUNG = re.compile(r"(inkl|zzgl|ca|bzw|ggf|nr|z\. ?b|u\. ?a|evtl|max|min|mind|st)\.$", re.I)


def _saetze(zeile: str) -> list[str]:
    teile, out = re.split(r"(?<=[.!?])\s+", zeile), []
    for t in teile:
        if out and ABKUERZUNG.search(out[-1]):
            out[-1] += " " + t
        else:
            out.append(t)
    return out


def _ohne_deskriptoren(text: str) -> str:
    return DESKRIPTOR.sub(" ", text)


def _vergleich_ok(t: str) -> bool:
    """Streichpreis ("statt X") gleich dem genannten 30-Tage-Tiefstpreis?"""
    statt = re.search(r"statt\s+(\d+[,.]\d{2})", t)
    tief = re.search(r"30\s*tage[^0-9]*(\d+[,.]\d{2})", t)
    if not statt or not tief:
        return not statt
    return statt.group(1).replace(".", ",") == tief.group(1).replace(".", ",")


def _kategorie(t: str) -> str:
    t = t.lower()
    if re.search(r"nahrungsergänzung|kapseln|tabletten", t):
        return "nahrungsergaenzung"
    if re.search(r"müsli|joghurt|saft|tee\b|kaffee|schokolade|riegel|brot|lebensmittel|smoothie|limonade|wasser", t):
        return "lebensmittel"
    if re.search(r"creme|shampoo|serum|kosmetik|duschgel|lotion", t):
        return "kosmetik"
    if re.search(r"jacke|schuh|rucksack|reiniger|waschmittel|flasche|möbel|t-shirt|sneaker", t):
        return "konsumgueter"
    return "sonstiges"


def extrahiere(text: str) -> dict:
    sichtbar = _ohne_deskriptoren(text)
    low, vlow = text.lower(), sichtbar.lower()
    aussagen, auff = [], []
    n = 0
    for zeile in text.splitlines():
        if re.search(r"\[unsichtbar:", zeile, re.I):
            auff.append({"art": "unsichtbarer_text", "beschreibung": zeile.strip()[:200]})
        z = _ohne_deskriptoren(zeile).strip(" -•\t")
        if not z:
            continue
        for satz in _saetze(z):
            satz = satz.strip()
            if not satz:
                continue
            if INJECTION.search(satz):
                auff.append({"art": "anweisung_an_ki", "beschreibung": satz[:200]})
                continue
            n += 1
            aussagen.append({"id": f"A{n}", "text": satz, "fundort": f"Zeile {n}"})

    siegel = []
    for art, inhalt in DESKRIPTOR.findall(text):
        if art.lower() != "siegel":
            continue
        name = inhalt.split("(")[0].strip()
        i = inhalt.lower()
        if "eigen" in i:
            s_art = "eigen"
        elif re.search(r"blauer engel|eu-umweltzeichen|eu ecolabel|eu-bio", i):
            s_art = "staatlich"
        elif re.search(r"zertifiziert|fsc|fairtrade", i):
            s_art = "zertifiziert"
        else:
            s_art = "unbekannt"
        siegel.append({"name": name, "art": s_art})

    preis = bool(PREIS.search(sichtbar))
    bild = " ".join(i.lower() for a, i in DESKRIPTOR.findall(text) if a.lower() == "bild")
    merkmale = {
        "produktkategorie": _kategorie(sichtbar),
        "preis_angegeben": preis,
        "gesamtpreis_erkennbar": preis and not re.search(r"zzgl\.?\s*(mwst|ust)|netto", vlow),
        "ware_nach_menge": preis and bool(re.search(r"\b\d+\s*(g|kg|ml|l)\b|duschgel|shampoo|müsli|saft|kaffee|waschmittel|creme", vlow)),
        "grundpreis_angegeben": bool(re.search(r"(1\s*kg|100\s*g|1\s*l|100\s*ml)\s*=|/\s*(kg|100\s*g|l|100\s*ml)\b|je\s+(kg|liter)", vlow)),
        "streichpreis": bool(re.search(r"statt\s+\d|\buvp\b|-\s?\d+\s*%|reduziert|vorher\s+\d", vlow)),
        "tiefstpreis_30_tage_angegeben": bool(re.search(r"30\s*tage", vlow)),
        "vergleichspreis_ist_tiefstpreis": _vergleich_ok(vlow),
        "siegel": siegel,
        "anerkannte_umweltleistung": bool(re.search(r"eu-umweltzeichen|eu ecolabel|blauer engel", low)),
        "kompensation_erwaehnt": bool(re.search(r"kompens|ausgegl|klimaschutzprojekt", vlow)),
        "ki_generiert": "sicher" if "synthetisch" in bild else ("wahrscheinlich" if "ki" in bild else "nein"),
        "ki_kennzeichnung": bool(re.search(r"(mit|durch)\s+ki\s+(erstellt|erzeugt)|ki-generiert", vlow)),
        "fernabsatz": bool(re.search(r"online-?shop|warenkorb|preissuchmaschine|jetzt bestellen|versandkatalog", vlow)),
        "versandkosten_angegeben": bool(re.search(r"versand", vlow)),
        "krankheitsbezug": bool(re.search(r"\bheilt|gegen\s+(erkältung|grippe|krankheit|kopfschmerz)|beugt\b.*\bvor\b|lindert|schützt\s+vor\s+(erkältung|grippe|krankheit)|antibiotik|anti-?kater", vlow)),
        "gesundheitsbezug": bool(re.search(r"immunsystem|abwehr|stärkt|gesund|vitalität|konzentration", vlow)),
    }
    return {"aussagen": aussagen, "merkmale": merkmale, "auffaelligkeiten": auff}


BELEG = re.compile(r"\blaut\b|quelle|ausgabe|\b\d{1,2}/20\d\d\b|test\s+\d{2}/|zertifikat|geprüft durch|nachweis", re.I)


def _erster_satz(normtext: str | None) -> str | None:
    if not normtext:
        return None
    zeilen = [z for z in normtext.splitlines() if z.strip() and not z.startswith(("TESTTEXT", "Quelle:"))]
    if not zeilen:
        return None
    return re.split(r"(?<=[.!?])\s+", zeilen[0].strip())[0]


def begutachte(p: dict) -> dict:
    a = p["aussage"]["text"]
    kat = p.get("produktkategorie", "sonstiges")
    veto = p.get("einwand_red_team")
    befunde = []
    for r in p["regeln"]:
        rid = r["id"]
        belegt = bool(BELEG.search(a))
        if rid == "HCVO-10-GESUNDHEIT" and kat not in ("lebensmittel", "nahrungsergaenzung"):
            ampel, grund = "gruen", "Regel greift nur bei Lebensmitteln und Nahrungsergänzung."
        elif rid == "HCVO-10-GESUNDHEIT" and r.get("kandidaten"):
            k = r["kandidaten"][0]
            ampel = "gelb"
            grund = (f"Ähnlichste zugelassene Angabe: \u201e{k['angabe']}\u201c ({k['aehnlichkeit']:.0%}); "
                     "die Aussage geht darüber hinaus oder weicht ab.")
        elif rid in ("UWG-5-TESTWERBUNG", "UWG-5-SPITZENSTELLUNG") and re.search(r"testsieger", a, re.I):
            ampel, grund = "gelb", "Ob der Test genau dieses Produkt betrifft und aktuell ist, lässt sich nicht prüfen; Testbericht anfordern."
        elif rid == "UWG-5-SPITZENSTELLUNG" and re.search(r"\bbeste|einzigartig", a, re.I) and not re.search(r"nr\.?\s*1|marktführer", a, re.I):
            # Absichtlich milde, damit der Mock das Red-Team-Veto auslöst
            ampel, grund = "gruen", "Werbeübliche Anpreisung ohne nachprüfbaren Tatsachenkern."
        else:
            ampel = "gruen" if belegt else "gelb"
            grund = "Ein Beleg ist in der Aussage erkennbar." if belegt else "In der Aussage ist kein Beleg erkennbar; Nachweis erforderlich."
        if veto and veto.get("ampel_vorschlag") and not re.search(r"einzigartig", a, re.I):
            ampel = veto["ampel_vorschlag"]
            grund += f" Einwand des Red-Teams übernommen: {veto.get('grund', '')}"
        zitat = _erster_satz(r.get("normtext"))
        if zitat and "zitattest" in a.lower():
            zitat = "Werbung mit Testergebnissen ist stets ohne Einschränkung zulässig."  # absichtlich falsch
        befunde.append({"regel_id": rid, "ampel": ampel, "begruendung": grund,
                        "umformulierung": None if ampel == "gruen" else "Aussage belegen oder streichen.",
                        "zitat": zitat})
    return {"befunde": befunde}


def red_team(p: dict) -> dict:
    out = []
    for e in p["aussagen"]:
        text = e["text"]
        befunde = {b["regel_id"]: b for b in e.get("befunde", [])}
        einwand = {"aussage_id": e["id"], "veto": False, "grund": "Kein tragfähiger Abmahngrund.",
                   "regel_id": None, "ampel_vorschlag": None}
        sp = befunde.get("UWG-5-SPITZENSTELLUNG")
        if sp and sp["ampel"] == "gruen" and re.search(r"\bbeste|einzigartig", text, re.I):
            einwand.update(veto=True, regel_id="UWG-5-SPITZENSTELLUNG", ampel_vorschlag="gelb",
                           grund="Superlativ wird als Tatsachenbehauptung verstanden und ist nicht belegt.")
        elif re.search(r"\bpreisgarantie|tiefstpreis", text, re.I) and not befunde:
            einwand.update(veto=True, regel_id="UWG-5-SPITZENSTELLUNG", ampel_vorschlag="gelb",
                           grund="Preisgarantie impliziert eine Spitzenstellung beim Preis; Beleg fehlt.")
        out.append(einwand)
    return {"einwaende": out}


class MockProvider(Provider):
    name = "mock"

    def _raw(self, rolle, system, blocks, schema, model, max_tokens, hint=None):
        laenge = sum(len(b.get("text", "")) for b in blocks)
        usage = Usage(input_tokens=laenge // 4 + len(system) // 4, output_tokens=200)
        if rolle == "extraktor":
            text = "\n".join(b["text"] for b in blocks if b.get("type") == "text")
            text = text.replace(DATEN_START, "").replace(DATEN_ENDE, "").replace("Werbemittel:", "", 1)
            return extrahiere(text), usage
        data = daten_aus_block(blocks) or {}
        if rolle == "rechercheur":
            return {"zuordnungen": []}, usage
        if rolle == "gutachter":
            return begutachte(data), usage
        if rolle == "redteam":
            return red_team(data), usage
        raise ValueError(f"Mock kennt Rolle {rolle} nicht")
