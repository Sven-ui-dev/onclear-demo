"""Orchestrierung des Prüfgremiums als feste Zustandsmaschine.

Zustände: hochgeladen -> extraktion -> harte_regeln -> zuordnung -> gutachten <-> red_team -> bericht
          -> abgeschlossen | manuell
Kein Modell steuert den Ablauf. Ein Rot aus harten Regeln ist endgültig.
"""
from __future__ import annotations

import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from . import harte_regeln, injection, listen, rollen
from .config import Settings
from .eingabe import Werbemittel
from .katalog import Katalog, Regel
from .modelle import Aussage, Befund, Ergebnis, schlechteste
from .normtexte import Normtexte, zitat_gefunden
from .protokoll import Protokoll, sha
from .providers import BudgetExceeded, Ledger, ProviderError, build_providers

MAX_VETO_RUNDEN = 3


def _blocks_fuer_protokoll(blocks: list[dict]) -> list[dict]:
    out = []
    for b in blocks:
        if b.get("type") in ("image", "pdf"):
            out.append({"type": b["type"], "sha256": hashlib.sha256(b["data"]).hexdigest(), "bytes": len(b["data"])})
        else:
            out.append(b)
    return out


class Gremium:
    def __init__(self, settings: Settings, katalog: Katalog, ordner: Path):
        self.s = settings
        self.k = katalog
        self.ordner = ordner
        self.nt = Normtexte(settings.normtexte_dir, settings.test_mode)
        self.ledger = Ledger(settings.max_calls, settings.max_cost_eur, settings.price, settings.usd_eur)
        self.providers = build_providers(settings, self.ledger)
        self.prot = Protokoll(ordner)
        for prov, _ in self.providers.values():
            prov.hook = self._hook

    # ---- Protokoll -------------------------------------------------------------
    def _hook(self, rolle, modell, pv, system, blocks, data, rec):
        self.prot.eintrag("modellaufruf",
                          {"rolle": rolle, "anbieter": rec.anbieter, "modell": modell, "prompt_version": pv,
                           "token_ein": rec.input_tokens, "token_aus": rec.output_tokens,
                           "kosten_eur": rec.kosten_eur, "dauer_ms": rec.dauer_ms},
                          inhalt={"system_sha256": sha(system), "eingabe": _blocks_fuer_protokoll(blocks), "ausgabe": data})

    def _status(self, zustand: str, **daten):
        self.prot.eintrag("status", {"zustand": zustand, **daten})

    # ---- Ablauf ----------------------------------------------------------------
    def pruefe(self, wm: Werbemittel) -> Ergebnis:
        t0 = time.time()
        erg = Ergebnis(pruef_id=self.ordner.name, modus="test" if self.s.test_mode else "live",
                       werbemittel=wm.name, werbemittel_sha256=wm.sha256, katalog_version=self.k.version)
        self._status("hochgeladen", werbemittel=wm.name, sha256=wm.sha256, katalog=self.k.version,
                     modus=erg.modus, katalog_hash=self.k.hash)
        self._normstand = {}
        for r in self.k.regeln:
            nt = self.nt.get(r.normtext_ref)
            self._normstand[r.id] = ({"ref": nt.ref, "quelle": nt.quelle, "sha256": nt.sha256, "pruefen": nt.pruefen}
                                     if nt else None)
        self._listen = {}
        for name in sorted({r.liste for r in self.k.regeln if r.liste}):
            l = self.nt.liste(name)
            self._listen[name] = l
            self._normstand[f"liste:{name}"] = ({"quelle": l[1], "sha256": l[2], "pruefen": l[3], "anzahl": len(l[0])}
                                                if l else None)
        self.prot.eintrag("normtexte", {"anzahl_mit_text": sum(1 for v in self._normstand.values() if v)},
                          inhalt=self._normstand)
        try:
            self._ablauf(wm, erg)
        except (BudgetExceeded, ProviderError) as e:
            erg.status, erg.status_grund = "manuell", str(e)
            self._status("manuell", grund=str(e))
        erg.kosten_eur = self.ledger.cost_eur
        erg.modellaufrufe = self.ledger.calls
        erg.dauer_s = round(time.time() - t0, 2)
        erg.berechne_ampel()
        self._hinweise(erg)
        return erg

    def abschliessen(self, erg: Ergebnis) -> None:
        if erg.status != "manuell":
            self._status("abgeschlossen", ampel=erg.ampel_gesamt)
        else:
            self._status("uebergabe_manuell", ampel=erg.ampel_gesamt)

    def _ablauf(self, wm: Werbemittel, erg: Ergebnis) -> None:
        # 1. Extraktion
        self._status("extraktion")
        prov, modell = self.providers["extraktor"]
        blocks = [{"type": "text", "text": wm.text}] if self.s.test_mode else wm.blocks
        ex, _ = rollen.extraktor(prov, modell, self.s.prompts_dir, blocks)
        erg.aussagen = [Aussage(a["id"], a["text"], a.get("fundort", "")) for a in ex["aussagen"]]
        erg.merkmale = ex["merkmale"]
        erg.auffaelligkeiten = list(ex["auffaelligkeiten"])
        # Zweite Linie ohne Modell: Muster für Prompt-Injection in allem, was der Code lesen kann
        code_auff = injection.pruefe(self._injection_quellen(wm, erg.aussagen))
        if not erg.aussagen and (wm.blocks[0]["type"] in ("image", "pdf") or len((wm.text or "").strip()) >= 60):
            code_auff.append({"art": "sonstiges", "beschreibung": "[Code-Prüfung] Der Extraktor hat aus einem nicht "
                              "leeren Werbemittel keine einzige Aussage übernommen. Manuell prüfen."})
        if code_auff:
            self.prot.eintrag("injection_code", {"anzahl": len(code_auff)}, inhalt=code_auff)
            erg.auffaelligkeiten.extend(code_auff)
        korrekturen = harte_regeln.merkmale_nachbearbeiten(erg.merkmale, wm.text or "")
        if korrekturen:
            self.prot.eintrag("merkmale_korrigiert", {"anzahl": len(korrekturen)}, inhalt=korrekturen)
        self._wm_text = "\n".join(a.text for a in erg.aussagen) + "\n" + (wm.text or "")
        if erg.auffaelligkeiten:
            self.prot.eintrag("auffaelligkeit", {"anzahl": len(erg.auffaelligkeiten)}, inhalt=erg.auffaelligkeiten)

        # 2. Harte Regeln (ohne KI)
        self._status("harte_regeln")
        hart = harte_regeln.pruefe_alle(self.k, erg.aussagen, erg.merkmale, wm.text or "")
        for b in hart:
            self.prot.eintrag("befund", {"quelle": b.quelle, "regel": b.regel_id, "aussage": b.aussage_id, "ampel": b.ampel})
        erg.befunde.extend(hart)

        if not erg.aussagen:
            return

        # 3. Zuordnung zu Wertungsregeln: Muster (Code) + Rechercheur (Modell)
        self._status("zuordnung")
        zuo = harte_regeln.zuordnung_per_muster(self.k, erg.aussagen)
        if self.k.wertung:
            prov, modell = self.providers["rechercheur"]
            r, _ = rollen.rechercheur(prov, modell, self.s.prompts_dir, erg.aussagen, self.k)
            gueltig = {x.id for x in self.k.wertung if not x.nur_muster}
            texte = {a.id: a.text for a in erg.aussagen}
            for z in r["zuordnungen"]:
                aid = z["aussage_id"]
                if aid not in zuo:
                    continue
                for i in z["regel_ids"]:
                    if i not in gueltig:
                        continue
                    if self.k.get(i).ausgeschlossen(texte[aid]):
                        self.prot.eintrag("zuordnung_verworfen", {"aussage": aid, "regel": i,
                                                                  "grund": "Ausnahmemuster greift"})
                        continue
                    zuo[aid].add(i)

        # 4. Gutachten je Aussage (parallel)
        self._status("gutachten")
        aussagen = {a.id: a for a in erg.aussagen}
        gremium: dict[str, list[Befund]] = {}
        zu_pruefen = {aid: rids for aid, rids in zuo.items() if rids}
        gremium.update(self._gutachten_parallel(aussagen, zu_pruefen, erg.merkmale, {}))

        # 5. Red-Team mit Veto-Schleife
        offen = set(aussagen)
        einwaende_letzte: dict[str, dict] = {}
        for runde in range(1, MAX_VETO_RUNDEN + 1):
            self._status("red_team", runde=runde, aussagen=sorted(offen))
            eintraege = []
            for aid in sorted(offen):
                bf = [b for b in hart if b.aussage_id in (aid, "gesamt")] + gremium.get(aid, [])
                eintraege.append({"id": aid, "text": aussagen[aid].text,
                                  "befunde": [{"regel_id": b.regel_id, "quelle": b.quelle, "ampel": b.ampel,
                                               "begruendung": b.begruendung} for b in bf]})
            prov, modell = self.providers["redteam"]
            rt, _ = rollen.redteam(prov, modell, self.s.prompts_dir, eintraege, self.k, erg.merkmale)
            vetos = {e["aussage_id"]: e for e in rt["einwaende"] if e.get("veto") and e["aussage_id"] in offen}
            for aid, v in vetos.items():
                self.prot.eintrag("veto", {"runde": runde, "aussage": aid, "regel": v.get("regel_id"),
                                           "ampel_vorschlag": v.get("ampel_vorschlag")}, inhalt=v)
            einwaende_letzte = vetos
            if not vetos:
                break
            neu_gutachten: dict[str, set[str]] = {}
            for aid, v in vetos.items():
                regel = self.k.get(v.get("regel_id") or "")
                bisher = {b.regel_id for b in gremium.get(aid, [])}
                if regel and regel.typ == "wertung" and regel.ausgeschlossen(aussagen[aid].text):
                    self.prot.eintrag("veto_verworfen", {"aussage": aid, "regel": regel.id,
                                                         "grund": "Ausnahmemuster greift"})
                    continue
                if regel and regel.typ == "wertung" and regel.nur_muster and regel.id not in zuo.get(aid, set()):
                    self.prot.eintrag("veto_verworfen", {"aussage": aid, "regel": regel.id,
                                                         "grund": "Regel nur per Muster zuordenbar"})
                    continue
                if regel and regel.typ == "wertung":
                    zuo.setdefault(aid, set()).add(regel.id)
                    neu_gutachten[aid] = zuo[aid]
                elif regel is None and bisher:
                    neu_gutachten[aid] = zuo[aid]
                else:
                    # Harte oder unbekannte Regel: Hinweis des Red-Teams, höchstens Gelb.
                    # Harte Regeln entscheidet der Code; das Red-Team kann nur auf eine Lücke hinweisen.
                    vorschlag = v.get("ampel_vorschlag") or "gelb"
                    ampel = "gelb" if vorschlag in ("gelb", "rot") else "gruen"
                    if ampel == "gruen":
                        continue
                    erg.befunde.append(Befund(aid, v.get("regel_id") or "RED-TEAM", regel.version if regel else 0,
                                              "red_team", ampel,
                                              f"Hinweis des Red-Teams (bitte prüfen): {v.get('grund', '')}",
                                              fundstelle=regel.fundstelle if regel else ""))
            if runde == MAX_VETO_RUNDEN or not neu_gutachten:
                break
            self._status("gutachten", runde=runde + 1, aussagen=sorted(neu_gutachten))
            neu = self._gutachten_parallel(aussagen, neu_gutachten, erg.merkmale, vetos)
            for aid, bf in neu.items():
                for b in bf:
                    b.veto_runden = runde
                gremium[aid] = bf
            offen = set(neu_gutachten)

        # Offene Einwände nach der letzten Runde -> mindestens Gelb
        for aid, v in einwaende_letzte.items():
            for b in gremium.get(aid, []):
                if v.get("regel_id") in (None, b.regel_id):
                    b.ampel = schlechteste(b.ampel, "gelb")
                    b.offener_einwand = v.get("grund")
                    b.veto_runden = max(b.veto_runden, MAX_VETO_RUNDEN)

        # 6. Belegprüfer
        self._status("belegpruefung")
        for bf in gremium.values():
            for b in bf:
                self._belegpruefung(b)
                self.prot.eintrag("befund", {"quelle": b.quelle, "regel": b.regel_id, "aussage": b.aussage_id,
                                             "ampel": b.ampel, "zitat_status": b.zitat_status,
                                             "veto_runden": b.veto_runden})
                erg.befunde.append(b)

        # 6b. Widerspruch auflösen: Krankheitsbezug nur aus dem Extraktor-Merkmal (kein Krankheitswort in einer
        #     Aussage, daher "gesamt"), während alle gesundheitsbezogenen Aussagen wörtlich zugelassenen Angaben
        #     (VO 432/2012) entsprechen -> der Merkmalswert ist ein Fehlgriff, LMIV-7 wird verworfen.
        #     LMIV-7 auf einer konkreten Aussage (Krankheitswort gefunden) bleibt immer stehen.
        hcvo = [b for b in erg.befunde if b.regel_id == "HCVO-10-GESUNDHEIT"]
        if hcvo and all(b.ampel == "gruen" for b in hcvo) and any(b.quelle == "liste" for b in hcvo):
            weg = [b for b in erg.befunde if b.regel_id == "LMIV-7-KRANKHEITSBEZUG" and b.aussage_id == "gesamt"]
            if weg:
                erg.befunde = [b for b in erg.befunde if b not in weg]
                self.prot.eintrag("befund_verworfen", {"regel": "LMIV-7-KRANKHEITSBEZUG", "anzahl": len(weg),
                                                       "grund": "kein Krankheitswort; gesundheitsbezogene Aussagen "
                                                                "entsprechen zugelassenen Angaben"})

        # 7. Doppelmeldungen zusammenfassen: Krankheitsbezug (LMIV Art. 7 Abs. 3) ist strenger als HCVO
        krank = {b.aussage_id for b in erg.befunde
                 if b.regel_id == "LMIV-7-KRANKHEITSBEZUG" and b.ampel == "rot" and b.aussage_id != "gesamt"}
        if krank:
            weg = [b for b in erg.befunde if b.regel_id == "HCVO-10-GESUNDHEIT" and b.aussage_id in krank]
            if weg:
                erg.befunde = [b for b in erg.befunde if b not in weg]
                self.prot.eintrag("befund_zusammengefasst", {"regel": "HCVO-10-GESUNDHEIT", "anzahl": len(weg),
                                                             "grund": "gleiche Aussage bereits als Krankheitsbezug rot"})

    @staticmethod
    def _injection_quellen(wm: Werbemittel, aussagen: list[Aussage]) -> list[tuple[str, str]]:
        art = wm.blocks[0]["type"] if wm.blocks else "text"
        quellen = [("Werbemittel" if art == "text" else "Zusatzinformation", wm.text or "")]
        if wm.name.lower().endswith((".html", ".htm")) or wm.daten[:200].lstrip().lower().startswith((b"<!doctype", b"<html")):
            quellen.append(("HTML-Quelltext", wm.daten.decode("utf-8", "replace")))
        if wm.daten[:5] == b"%PDF-":
            quellen += injection.pdf_texte(wm.daten)
        quellen.append(("übernommene Aussagen", "\n".join(a.text for a in aussagen)))
        return quellen

    def _gutachten_parallel(self, aussagen, zuordnung: dict[str, set[str]], merkmale, vetos) -> dict[str, list[Befund]]:
        prov, modell = self.providers["gutachter"]
        kat = merkmale.get("produktkategorie", "sonstiges")

        def eins(aid: str) -> tuple[str, list[Befund]]:
            regeln: list[Regel] = [r for r in (self.k.get(i) for i in sorted(zuordnung[aid])) if r]
            out: list[Befund] = []
            zusatz: dict[str, dict] = {}
            for r in list(regeln):
                if not r.liste:
                    continue
                b, z = self._listenabgleich(r, aussagen[aid], kat)
                if b:
                    out.append(b)
                    regeln.remove(r)
                elif z:
                    zusatz[r.id] = z
            if not regeln:
                return aid, out
            res, _ = rollen.gutachter(prov, modell, self.s.prompts_dir, aussagen[aid], kat, regeln, self.nt.get,
                                      vetos.get(aid), zusatz)
            je_regel = {b["regel_id"]: b for b in res["befunde"]}
            for r in regeln:
                b = je_regel.get(r.id)
                if b is None:
                    out.append(Befund(aid, r.id, r.version, "gremium", r.ergebnis_bei_zweifel,
                                      "Gutachter hat zu dieser Regel nichts gesagt; vorsorglich Gelb.",
                                      fundstelle=r.fundstelle, fundstelle_geprueft=r.fundstelle_geprueft))
                    continue
                out.append(Befund(aid, r.id, r.version, "gremium", b["ampel"], b["begruendung"],
                                  umformulierung=b.get("umformulierung"), zitat=b.get("zitat"),
                                  fundstelle=r.fundstelle, fundstelle_geprueft=r.fundstelle_geprueft))
            return aid, out

        ids = sorted(zuordnung)
        if not ids:
            return {}
        with ThreadPoolExecutor(max_workers=max(1, self.s.workers)) as pool:
            return dict(pool.map(eins, ids))

    def _listenabgleich(self, r: Regel, a: Aussage, kat: str) -> tuple[Befund | None, dict | None]:
        """Grün durch Code bei wörtlicher Übereinstimmung mit einer zugelassenen Angabe, sonst Kandidaten."""
        geladen = self._listen.get(r.liste) if hasattr(self, "_listen") else None
        if not geladen:
            return None, {"kandidaten": None, "hinweis": f"Liste {r.liste} nicht geladen"}
        angaben = geladen[0]
        stoffe, treffer = listen.abgleich(angaben, a.text, getattr(self, "_wm_text", a.text))
        bester = treffer[0] if treffer else None
        self.prot.eintrag("listenabgleich", {"regel": r.id, "aussage": a.id, "naehrstoffe": sorted(stoffe),
                                              "bester_score": bester.score if bester else None})
        if (kat in ("lebensmittel", "nahrungsergaenzung") and bester and bester.score >= listen.SCHWELLE_GRUEN
                and bester.angabe.naehrstoff in stoffe):
            bed = bester.angabe.bedingungen or "–"
            vorsatz = listen.vorsatz(a.text)
            zusatz = (f" Die vorangestellte allgemeine Aussage \u201e{vorsatz}\u201c ist nur zusammen mit dieser "
                      f"zugelassenen Angabe zulässig (Art. 10 Abs. 3 VO (EG) Nr. 1924/2006).") if vorsatz else ""
            return Befund(a.id, r.id, r.version, "liste", "gruen",
                          f"Entspricht der zugelassenen Angabe für {bester.angabe.naehrstoff}: "
                          f"\u201e{bester.angabe.angabe}\u201c (Übereinstimmung {bester.score:.0%}). "
                          f"Verwendungsbedingungen beachten: {bed}{zusatz}",
                          fundstelle="Anhang VO (EU) Nr. 432/2012", fundstelle_geprueft=False), None
        return None, {"naehrstoffe_im_werbemittel": sorted(stoffe),
                      "kandidaten": [{"naehrstoff": t.angabe.naehrstoff, "angabe": t.angabe.angabe,
                                      "bedingungen": t.angabe.bedingungen, "aehnlichkeit": t.score} for t in treffer]}

    def _belegpruefung(self, b: Befund) -> None:
        if not b.zitat:
            b.zitat_status = "kein_zitat"
            return
        regel = self.k.get(b.regel_id)
        nt = self.nt.get(regel.normtext_ref) if regel else None
        if nt is None:
            b.zitat_status, b.zitat = "nicht_pruefbar", None
        elif zitat_gefunden(b.zitat, nt.text):
            b.zitat_status = "bestaetigt"
        else:
            self.prot.eintrag("zitat_entfernt", {"regel": b.regel_id, "aussage": b.aussage_id}, inhalt={"zitat": b.zitat})
            b.zitat_status, b.zitat = "entfernt", None

    def _hinweise(self, erg: Ergebnis) -> None:
        h = erg.hinweise
        h.append("Vorprüfung, keine Rechtsberatung. Verbindlich ist nur die Freigabe durch eine Kanzlei.")
        ungeprueft = [r.id for r in self.k.regeln if not r.fundstelle_geprueft]
        if ungeprueft:
            h.append(f"Katalog {self.k.version}: {len(ungeprueft)} von {len(self.k.regeln)} Fundstellen sind nicht von einer Kanzlei geprüft.")
        if self.s.test_mode:
            h.append("TESTMODUS: Bewertungen stammen aus einem Mock und synthetischen Normtexten, nicht aus echten Modellen.")
        else:
            prov_main, _ = self.providers["gutachter"]
            prov_red, _ = self.providers["redteam"]
            if prov_main is prov_red:
                h.append("Red-Team läuft auf derselben Modellfamilie wie der Gutachter (REDTEAM_PROVIDER setzen).")
            ohne_liste = [n for n, l in getattr(self, "_listen", {}).items() if not l]
            if ohne_liste:
                h.append(f"Liste zugelassener Angaben nicht geladen ({', '.join(ohne_liste)}): python -m onclear normtexte laden")
            fehlend = self.nt.fehlende({r.id: r.normtext_ref for r in self.k.regeln})
            if fehlend:
                h.append(f"Für {len(fehlend)} Regeln fehlt der amtliche Normtext; Zitate dazu sind nicht prüfbar.")
        geaendert = sorted({v.get("ref", k) for k, v in getattr(self, "_normstand", {}).items() if v and v.get("pruefen")})
        if geaendert:
            h.append("Normtext geändert seit letzter Bestätigung: " + ", ".join(geaendert)
                     + ". Betroffene Regeln von der Kanzlei prüfen lassen.")
        if erg.auffaelligkeiten:
            h.append("Im Werbemittel wurden Auffälligkeiten gefunden (z. B. Anweisungen an KI-Systeme); Ergebnis mindestens Gelb.")


def neuer_ordner(runs_dir: Path, wm: Werbemittel) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    o = runs_dir / f"{stamp}-{wm.sha256[:8]}"
    n = 1
    while o.exists():
        n += 1
        o = runs_dir / f"{stamp}-{wm.sha256[:8]}-{n}"
    o.mkdir(parents=True)
    return o


def fuehre_pruefung(wm: Werbemittel, settings: Settings, katalog: Katalog) -> tuple[Ergebnis, Path]:
    """Kompletter Durchlauf: Prüfung, Bericht, Protokollabschluss."""
    from . import bericht
    ordner = neuer_ordner(settings.runs_dir, wm)
    g = Gremium(settings, katalog, ordner)
    erg = g.pruefe(wm)
    bericht.schreibe(erg, katalog, ordner, g.prot, g.ledger.records)
    g.abschliessen(erg)
    return erg, ordner
