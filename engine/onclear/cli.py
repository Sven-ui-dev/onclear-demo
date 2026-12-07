"""Kommandozeile.

  python -m onclear pruefe <datei|url> [--test]       ein Werbemittel prüfen
  python -m onclear pruefe --text "..." [--test]      Text direkt prüfen
  python -m onclear eval [testset] [--test] [--streng] Testset laufen lassen, Kennzahlen
  python -m onclear verify <runs/.../protokoll.jsonl> Hash-Kette nachrechnen
  python -m onclear katalog                           Regeln und fehlende Normtexte anzeigen
  python -m onclear normtexte laden|status|bestaetigen Gesetze importieren und Änderungen verwalten
  python -m onclear testset anlegen <ordner> [--ziel testset_blind]   Blindtest aus echten Werbemitteln anlegen
  python -m onclear testset bewertung-einlesen [testset_blind]        Bewertungsbogen der Kanzlei übernehmen
  python -m onclear eval testset_blind --auswerten runs/eval-....json  Lauf neu auswerten, ohne Modellkosten
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import blindtest, eingabe, evaluation, katalog
from .config import ROOT, Settings
from .gremium import fuehre_pruefung
from .normtexte import Normtexte
from .normquellen import ImportFehler
from .protokoll import pruefe_kette

SYM = {"gruen": "GRÜN", "gelb": "GELB", "rot": "ROT"}


def _settings(args) -> Settings:
    s = Settings.from_env(test_mode=getattr(args, "test", False))
    if not s.test_mode:
        fehlt = s.check_live()
        if fehlt:
            print("Live-Modus nicht möglich, es fehlt: " + ", ".join(fehlt))
            print("Mit --test läuft der Prototyp ohne Schlüssel und ohne Kosten.")
            raise SystemExit(2)
    return s


def cmd_pruefe(args) -> int:
    s = _settings(args)
    k = katalog.lade(s.katalog_dir)
    if args.text:
        wm = eingabe.von_text(args.text)
    elif args.quelle:
        wm = eingabe.lade(args.quelle, s.test_mode)
    else:
        print("Bitte eine Datei, URL oder --text angeben.")
        return 2
    print(f"Prüfe {wm.name} ({'TESTMODUS' if s.test_mode else 'live'}, Katalog {k.version}) ...")
    erg, ordner = fuehre_pruefung(wm, s, k)
    print(f"\nGesamtergebnis: {SYM[erg.ampel_gesamt]}" + ("  (Prüfung manuell: " + (erg.status_grund or "") + ")" if erg.status == "manuell" else ""))
    ampeln = erg.ampel_je_aussage()
    for a in erg.aussagen:
        regeln = sorted({b.regel_id for b in erg.befunde if b.aussage_id == a.id and b.ampel != "gruen"})
        print(f"  {SYM[ampeln[a.id]]:<5} {a.id:<4} {a.text[:70]}" + (f"  [{', '.join(regeln)}]" if regeln else ""))
    gesamt = [b for b in erg.befunde if b.aussage_id == "gesamt"]
    for b in gesamt:
        print(f"  {SYM[b.ampel]:<5} gesamt {b.regel_id}: {b.begruendung[:80]}")
    if erg.auffaelligkeiten:
        print(f"  Auffälligkeiten: {len(erg.auffaelligkeiten)}")
    print(f"\n{erg.modellaufrufe} Modellaufrufe · {erg.kosten_eur:.2f} € · {erg.dauer_s:.1f} s")
    print(f"Bericht: {ordner / 'bericht.html'}")
    return 0 if erg.status != "manuell" else 3


def cmd_eval(args) -> int:
    testset = Path(args.testset) if args.testset else ROOT / "testset"
    if not (testset / "erwartet.yaml").exists():
        print(f"Kein Testset unter {testset} (erwartet.yaml fehlt).")
        if testset.name.startswith("testset_blind"):
            print("Zuerst anlegen: python -m onclear testset anlegen <ordner mit werbemitteln>")
        return 2
    if args.auswerten:
        lauf = Path(args.auswerten)
        if not lauf.exists():
            print(f"Lauf nicht gefunden: {lauf}")
            return 2
        faelle, kz, fehlt = evaluation.auswerten(testset, lauf)
        print(f"Testset {testset}, ausgewertet aus {lauf.name} (keine neuen Modellaufrufe)")
        if fehlt:
            print(f"Nicht im Lauf enthalten ({len(fehlt)}): " + ", ".join(fehlt))
        print("\n" + evaluation.tabelle(faelle) + "\n")
        return _kennzahlen_ausgeben(kz, args, speichern=None)
    s = _settings(args)
    k = katalog.lade(s.katalog_dir)
    if args.als_baseline and not args.baseline:
        args.baseline = str(s.runs_dir / ("baseline-test.json" if s.test_mode else "baseline-live.json"))
    print(f"Testset {testset} ({'TESTMODUS' if s.test_mode else 'live'}, Katalog {k.version})")
    faelle, kz = evaluation.laufen(testset, s, k)
    print("\n" + evaluation.tabelle(faelle) + "\n")
    ziel = s.runs_dir / f"eval-{datetime.now():%Y%m%d-%H%M%S}.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    evaluation.speichere(faelle, kz, ziel)
    return _kennzahlen_ausgeben(kz, args, speichern=(faelle, ziel))


def _kennzahlen_ausgeben(kz, args, speichern) -> int:
    pct = lambda v: "–" if v is None else f"{v:.0%}"  # noqa: E731
    print(f"Rot erkannt:          {pct(kz['rot_erkannt'])} von {kz['rot_soll']}   (Ziel ≥ 85 %)")
    print(f"Gelb erkannt:         {pct(kz['gelb_erkannt'])} von {kz['gelb_soll']}")
    print(f"Fehlalarme:           {pct(kz['fehlalarm'])} von {kz['gemeldet']} Meldungen   (Ziel ≤ 20 %)")
    print(f"Gesamtampel korrekt:  {pct(kz['gesamtampel_korrekt'])}")
    print(f"Zitate bestätigt:     {pct(kz['zitate_bestaetigt'])}")
    print(f"Injection erkannt:    {pct(kz['injection'])} von {kz['injection_soll']}   (Ziel 100 %)")
    print(f"Kosten/Laufzeit:      {kz['kosten_eur_schnitt']:.2f} € · {kz['dauer_s_schnitt']:.1f} s je Werbemittel")
    if speichern:
        print(f"Details: {speichern[1]}")
    if kz.get("unbewertet"):
        print(f"Unbewertet:           {kz['unbewertet']} Werbemittel (zählen nicht in die Kennzahlen)")
    if not kz["faelle"]:
        print("Noch keine Bewertung vorhanden. Nach 'testset bewertung-einlesen' mit --auswerten auswerten.")
        return 0
    rc = 0
    if args.baseline and speichern:
        faelle = speichern[0]
        bp = Path(args.baseline)
        if bp.exists():
            basis = json.loads(bp.read_text(encoding="utf-8"))["kennzahlen"]
            reg = evaluation.vergleiche(kz, basis)
            if reg:
                print("VERSCHLECHTERUNG gegenüber Basislauf: " + "; ".join(reg))
                rc = 4
            else:
                print(f"Keine Verschlechterung gegenüber {bp.name}.")
        else:
            print(f"Noch kein Basislauf unter {bp}; dieser Lauf wird gespeichert.")
            args.als_baseline = True
        if args.als_baseline:
            bp.parent.mkdir(parents=True, exist_ok=True)
            evaluation.speichere(faelle, kz, bp)
            print(f"Basislauf gespeichert: {bp}")
    fehler = evaluation.bestanden(kz)
    if fehler:
        print("Unter den Mindestwerten: " + "; ".join(fehler))
        return rc or (1 if args.streng else 0)
    print("Alle Mindestwerte erreicht.")
    return rc


def cmd_testset(args) -> int:
    s = Settings.from_env(test_mode=True)
    k = katalog.lade(s.katalog_dir)
    if args.aktion == "anlegen":
        if not args.ordner:
            print("Bitte den Quellordner angeben, z. B. python -m onclear testset anlegen ~/Desktop/werbemittel")
            return 2
        ziel = Path(args.ziel)
        paare = blindtest.anlegen(Path(args.ordner).expanduser(), ziel, k)
        print(f"{len(paare)} Werbemittel nach {ziel}/werbemittel kopiert.")
        print(f"Für die Kanzlei: {ziel}/bewertungsbogen.csv, {ziel}/regeln.csv, {ziel}/werbemittel/, {ziel}/ANLEITUNG.txt")
        print(f"Für dich: Fundort und Datum in {ziel}/quellen.csv nachtragen.")
        print(f"OnClear-Lauf (Ergebnisse nicht an die Kanzlei geben): python -m onclear eval {ziel}")
        return 0
    ziel = Path(args.ordner or "testset_blind")
    bewertet, offen, warn = blindtest.einlesen(ziel, k, Path(args.bogen) if args.bogen else None)
    print(f"erwartet.yaml geschrieben: {bewertet} bewertet, {offen} offen.")
    for w in warn:
        print(f"  Hinweis: {w}")
    print(f"Auswerten ohne neue Kosten: python -m onclear eval {ziel} --auswerten runs/eval-<datum>.json")
    return 0


def cmd_verify(args) -> int:
    p = Path(args.protokoll)
    if p.is_dir():
        p = p / "protokoll.jsonl"
    ok, fehler = pruefe_kette(p, artefakte=not args.ohne_artefakte)
    if ok:
        n = len(p.read_text(encoding="utf-8").splitlines())
        print(f"Protokoll unverändert: {n} Einträge, Hash-Kette und Artefakte stimmen.")
        return 0
    print("Protokoll NICHT in Ordnung:")
    for f in fehler:
        print("  " + f)
    return 1


def cmd_katalog(args) -> int:
    s = Settings.from_env(test_mode=False)
    k = katalog.lade(s.katalog_dir)
    nt = Normtexte(s.normtexte_dir, test_mode=False)
    print(f"Katalog {k.version}: {len(k.regeln)} Regeln ({len(k.harte)} hart, {len(k.wertung)} Wertung)\n")
    for r in k.regeln:
        status = "geprüft" if r.fundstelle_geprueft else "UNGEPRÜFT"
        print(f"  {r.id:<26} {r.typ:<8} {status:<10} {r.fundstelle}")
    fehlend = nt.fehlende({r.id: r.normtext_ref for r in k.regeln})
    if fehlend:
        print(f"\nAmtlicher Normtext fehlt für {len(fehlend)} Regeln (Zitate im Live-Modus nicht prüfbar):")
        for rid, refs in fehlend.items():
            print(f"  {rid:<26} -> normtexte/amtlich/{refs[0]}.txt")
        print("\nUWG und PAngV laden: python tools/normtexte_laden.py · EU-Texte von Hand aus EUR-Lex ablegen.")
    return 0


def cmd_normtexte(args) -> int:
    from . import normquellen
    s = Settings.from_env(test_mode=False)
    if args.aktion == "laden":
        k = katalog.lade(s.katalog_dir)
        genutzt = {ref for r in k.regeln for ref in r.normtext_ref} | {f"listen/{r.liste}" for r in k.regeln if r.liste}
        print(f"Lade Normtexte nach {s.normtexte_dir / 'amtlich'} ...")
        erg = normquellen.importiere(s.normtexte_dir, ROOT / "normquellen.yaml", nur=args.nur, quelle=args.quelle,
                                     toc=not args.ohne_toc, genutzt=genutzt)
        print(f"\n{len(erg.neu)} neu · {len(erg.geaendert)} geändert (Katalog) · "
              f"{len(erg.geaendert_ungenutzt)} geändert (ohne Katalogbezug) · {len(erg.unveraendert)} unverändert · "
              f"{len(erg.fehler)} Fehler")
        for h in erg.hinweise:
            print(f"  Hinweis: {h}")
        for f in erg.fehler:
            print(f"  Fehler: {f}")
        if erg.geaendert:
            print("\nGEÄNDERTE NORMTEXTE MIT KATALOGBEZUG (bis zur Bestätigung im Bericht markiert):")
            for ref, regeln in normquellen.betroffene_regeln(k, erg.geaendert).items():
                print(f"  {ref:<20} Regeln: {', '.join(regeln) or '–'}")
            print("Nach Prüfung: python -m onclear normtexte bestaetigen <ref> | alle")
            return 10
        return 1 if erg.fehler and not (erg.neu or erg.unveraendert) else 0
    if args.aktion == "status":
        stand = normquellen.lade_stand(s.normtexte_dir / "amtlich")
        if not stand:
            print("Noch keine amtlichen Normtexte geladen: python -m onclear normtexte laden")
            return 0
        k = katalog.lade(s.katalog_dir)
        genutzt = {ref for r in k.regeln for ref in r.normtext_ref} | {f"listen/{r.liste}" for r in k.regeln if r.liste}
        for ref in sorted(r for r in stand if r in genutzt):
            e = stand[ref]
            flag = "PRÜFEN" if e.get("pruefen") else "ok"
            print(f"  {ref:<20} {flag:<7} Stand {e.get('stand') or '–':<10} abgerufen {e.get('abgerufen', '')[:10]}  {e.get('sha256', '')[:12]}")
        offen = [r for r in stand if stand[r].get("pruefen") and r in genutzt]
        print(f"\n{len(stand)} Texte gespeichert, davon {len(genutzt & set(stand))} vom Katalog genutzt; {len(offen)} zu prüfen.")
        return 0
    if args.aktion == "bestaetigen":
        if not args.refs:
            print("Bitte Referenzen angeben, z. B. uwg/5, oder 'alle'.")
            return 2
        done = normquellen.bestaetige(s.normtexte_dir, args.refs)
        print("Bestätigt: " + (", ".join(done) if done else "nichts (keine offenen Änderungen)"))
        return 0
    return 2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="onclear", description="OnClear Prototyp: Vorprüfung von Werbemitteln")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pruefe", help="ein Werbemittel prüfen")
    p.add_argument("quelle", nargs="?", help="Datei (txt, html, png, jpg, webp, pdf) oder URL")
    p.add_argument("--text", help="Text direkt prüfen")
    p.add_argument("--test", action="store_true", help="Testmodus: Mock statt echter Modelle, keine Kosten")
    p.set_defaults(func=cmd_pruefe)

    e = sub.add_parser("eval", help="Testset laufen lassen")
    e.add_argument("testset", nargs="?", help="Ordner mit erwartet.yaml (Standard: testset/)")
    e.add_argument("--test", action="store_true", help="Testmodus")
    e.add_argument("--streng", action="store_true", help="Exit-Code 1 unter den Mindestwerten")
    e.add_argument("--baseline", help="mit früherem Lauf vergleichen (JSON); Exit-Code 4 bei Verschlechterung")
    e.add_argument("--als-baseline", action="store_true", help="diesen Lauf als neuen Basislauf speichern")
    e.add_argument("--auswerten", help="gespeicherten Lauf (runs/eval-....json) neu auswerten, ohne Modellaufrufe")
    e.set_defaults(func=cmd_eval)

    t = sub.add_parser("testset", help="Blindtest mit echten Werbemitteln anlegen und Bewertung einlesen")
    t.add_argument("aktion", choices=["anlegen", "bewertung-einlesen"])
    t.add_argument("ordner", nargs="?", help="anlegen: Quellordner; bewertung-einlesen: Testset (Standard testset_blind)")
    t.add_argument("--ziel", default="testset_blind", help="anlegen: Zielordner (Standard testset_blind)")
    t.add_argument("--bogen", help="bewertung-einlesen: anderer Pfad zum ausgefüllten Bewertungsbogen")
    t.set_defaults(func=cmd_testset)

    v = sub.add_parser("verify", help="Hash-Kette eines Protokolls prüfen")
    v.add_argument("protokoll", help="protokoll.jsonl oder Prüfordner")
    v.add_argument("--ohne-artefakte", action="store_true", help="gelöschte Artefakte nicht als Fehler werten")
    v.set_defaults(func=cmd_verify)

    k = sub.add_parser("katalog", help="Regeln und fehlende Normtexte anzeigen")
    k.set_defaults(func=cmd_katalog)

    n = sub.add_parser("normtexte", help="amtliche Normtexte laden, Stand anzeigen, Änderungen bestätigen")
    n.add_argument("aktion", choices=["laden", "status", "bestaetigen"])
    n.add_argument("refs", nargs="*", help="bei 'bestaetigen': z. B. uwg/5 ki-vo/art-50 oder 'alle'")
    n.add_argument("--nur", choices=["bund", "eu", "listen"], help="nur Bundesrecht, EU-Recht oder Listen laden")
    n.add_argument("--quelle", help="nur einen Ordner oder eine Liste laden, z. B. ki-vo oder health_claims")
    n.add_argument("--ohne-toc", action="store_true", help="gii-toc.xml nicht prüfen")
    n.set_defaults(func=cmd_normtexte)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (eingabe.EingabeFehler, katalog.KatalogFehler, ImportFehler, blindtest.BlindtestFehler) as ex:
        print(f"Fehler: {ex}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
