"""Blindtest mit echten Werbemitteln.

Ablauf:
  1. testset anlegen <quellordner>        Werbemittel kopieren, nummerieren, Bewertungsbogen erzeugen
  2. Bewertungsbogen von der Kanzlei ausfüllen lassen (ohne OnClear-Ergebnisse zu zeigen)
  3. eval testset_blind                     OnClear prüft; unbewertete Fälle zählen nicht in die Kennzahlen
  4. testset bewertung-einlesen             Bewertungsbogen -> erwartet.yaml
  5. eval testset_blind --auswerten <lauf>  Lauf aus Schritt 3 neu auswerten, ohne neue Modellkosten

Nur veröffentlichte Werbemittel verwenden. Unveröffentlichte Kampagnen Dritter nicht ohne Zustimmung prüfen.
"""
from __future__ import annotations

import csv
import hashlib
import re
import shutil
import unicodedata
from datetime import date
from pathlib import Path

import yaml

from .eingabe import BILD, TEXT
from .katalog import Katalog

ENDUNGEN = set(BILD) | TEXT | {".html", ".htm", ".pdf"}
AMPELN = {"rot", "gelb", "gruen"}
BOGEN = "bewertungsbogen.csv"
SPALTEN = ["Nr", "Datei", "Gesamtampel (rot/gelb/gruen)", "Regeln mit Ampel (z. B. UWG-5A-TEST-FUNDSTELLE=rot)",
           "Weitere Verstöße ohne Regel im Katalog", "Begründung", "Bewertet von", "Datum"]


class BlindtestFehler(ValueError):
    pass


def _slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_").lower()
    return s[:40] or "werbemittel"


def _ampel(wert: str) -> str:
    w = wert.strip().lower().replace("ü", "ue")
    if w in ("grün",):
        w = "gruen"
    return w


def anlegen(quelle: Path, ziel: Path, katalog: Katalog) -> list[tuple[str, str]]:
    """Kopiert alle unterstützten Dateien aus `quelle` nach `ziel/werbemittel` und legt die Vorlagen an.

    Gibt (neuer Name, Originalname) je Werbemittel zurück. Doppelte Dateien (gleicher Inhalt) werden übersprungen.
    """
    if not quelle.is_dir():
        raise BlindtestFehler(f"Quellordner nicht gefunden: {quelle}")
    if ziel.exists() and any(ziel.iterdir()):
        raise BlindtestFehler(f"Zielordner {ziel} ist nicht leer. Bitte einen neuen Namen mit --ziel angeben.")
    def ist_begleitdatei(p: Path) -> bool:
        return p.suffix.lower() == ".txt" and Path(p.stem).suffix.lower() in set(BILD) | {".pdf"}

    dateien = sorted(p for p in quelle.rglob("*")
                     if p.is_file() and p.suffix.lower() in ENDUNGEN and not p.name.startswith(".")
                     and not ist_begleitdatei(p))
    if not dateien:
        raise BlindtestFehler(f"Keine Werbemittel in {quelle} (erlaubt: {', '.join(sorted(ENDUNGEN))}).")

    (ziel / "werbemittel").mkdir(parents=True)
    gesehen: set[str] = set()
    paare: list[tuple[str, str, str]] = []
    for p in dateien:
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        if sha in gesehen:
            continue
        gesehen.add(sha)
        neu = f"{len(paare) + 1:02d}_{_slug(p.stem)}{p.suffix.lower()}"
        shutil.copy2(p, ziel / "werbemittel" / neu)
        begleit = p.with_suffix(p.suffix + ".txt")
        if begleit.exists():
            shutil.copy2(begleit, ziel / "werbemittel" / (neu + ".txt"))
        paare.append((neu, str(p.relative_to(quelle)), sha))

    with (ziel / "quellen.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Nr", "Datei", "Original", "SHA-256", "Fundort (URL, Prospekt, Kanal)", "Veröffentlicht am"])
        for i, (neu, alt, sha) in enumerate(paare, 1):
            w.writerow([i, neu, alt, sha, "", ""])

    with (ziel / BOGEN).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(SPALTEN)
        for i, (neu, _, _) in enumerate(paare, 1):
            w.writerow([i, f"werbemittel/{neu}", "", "", "", "", "", ""])

    with (ziel / "regeln.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Regel-ID", "Titel", "Fundstelle", "Art"])
        for r in katalog.regeln:
            w.writerow([r.id, r.titel, r.fundstelle, "Code" if r.typ == "hart" else "Wertung"])

    (ziel / "erwartet.yaml").write_text(
        "# Wird mit 'python -m onclear testset bewertung-einlesen' aus dem Bewertungsbogen erzeugt.\n"
        + yaml.safe_dump([{"datei": f"werbemittel/{neu}", "gesamt": None, "regeln": {}} for neu, _, _ in paare],
                         allow_unicode=True, sort_keys=False),
        encoding="utf-8")
    (ziel / "ANLEITUNG.txt").write_text(ANLEITUNG.format(anzahl=len(paare), datum=date.today().isoformat()),
                                        encoding="utf-8")
    return [(n, a) for n, a, _ in paare]


def einlesen(ziel: Path, katalog: Katalog, bogen: Path | None = None) -> tuple[int, int, list[str]]:
    """Liest den ausgefüllten Bewertungsbogen und schreibt erwartet.yaml.

    Gibt (bewertet, offen, Warnungen) zurück. Fehler in der Ampel oder unbekannte Regel-IDs brechen ab.
    """
    bogen = bogen or ziel / BOGEN
    if not bogen.exists():
        raise BlindtestFehler(f"Bewertungsbogen nicht gefunden: {bogen}")
    roh = bogen.read_bytes().decode("utf-8-sig", errors="replace")
    trenner = ";" if roh.splitlines()[0].count(";") >= roh.splitlines()[0].count(",") else ","
    zeilen = list(csv.reader(roh.splitlines(), delimiter=trenner))
    ids = {r.id for r in katalog.regeln}
    fehler, warnungen, eintraege = [], [], []
    bewertet = offen = 0
    for nr, z in enumerate(zeilen[1:], 2):
        if not z or not any(x.strip() for x in z):
            continue
        z = z + [""] * (len(SPALTEN) - len(z))
        datei, gesamt, regeln_roh, weitere = z[1].strip(), _ampel(z[2]), z[3], z[4].strip()
        if not datei:
            continue
        if not (ziel / datei).exists():
            fehler.append(f"Zeile {nr}: Datei {datei} fehlt im Testset")
            continue
        if not gesamt:
            offen += 1
            eintraege.append({"datei": datei, "gesamt": None, "regeln": {}})
            continue
        if gesamt not in AMPELN:
            fehler.append(f"Zeile {nr}: Gesamtampel '{z[2]}' ist nicht rot, gelb oder gruen")
            continue
        regeln: dict[str, str] = {}
        for teil in re.split(r"[,\n]+", regeln_roh):
            if not teil.strip():
                continue
            if "=" not in teil:
                fehler.append(f"Zeile {nr}: '{teil.strip()}' ohne '=ampel'")
                continue
            rid, amp = (x.strip() for x in teil.split("=", 1))
            amp = _ampel(amp)
            if rid not in ids:
                fehler.append(f"Zeile {nr}: Regel '{rid}' gibt es nicht (siehe regeln.csv)")
            elif amp not in AMPELN:
                fehler.append(f"Zeile {nr}: Ampel '{amp}' bei {rid}")
            elif amp != "gruen":
                regeln[rid] = amp
        stufen = {"gruen": 0, "gelb": 1, "rot": 2}
        hoechste = max((stufen[a] for a in regeln.values()), default=0)
        if weitere:
            warnungen.append(f"{datei}: Verstoß außerhalb des Katalogs – {weitere}")
        elif hoechste != stufen[gesamt]:
            warnungen.append(f"{datei}: Gesamtampel {gesamt}, aber höchste Regelampel "
                             f"{[k for k, v in stufen.items() if v == hoechste][0]}")
        e = {"datei": datei, "gesamt": gesamt, "regeln": regeln}
        if weitere:
            e["ausserhalb_katalog"] = weitere
        eintraege.append(e)
        bewertet += 1
    if fehler:
        raise BlindtestFehler("Bewertungsbogen fehlerhaft:\n  " + "\n  ".join(fehler))
    (ziel / "erwartet.yaml").write_text(
        f"# Erzeugt aus {bogen.name} am {date.today().isoformat()}. Änderungen bitte im Bewertungsbogen.\n"
        + yaml.safe_dump(eintraege, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return bewertet, offen, warnungen


ANLEITUNG = """Blindtest OnClear – {anzahl} Werbemittel, angelegt am {datum}

Für die Kanzlei
1. Jedes Werbemittel unter werbemittel/ wie eine Freigabe im Mandat beurteilen.
2. In bewertungsbogen.csv (öffnet in Excel) je Zeile eintragen:
   - Gesamtampel: rot (unzulässig), gelb (Beleg oder Klärung nötig), gruen (freigabefähig)
   - Regeln mit Ampel: IDs aus regeln.csv, getrennt durch Komma, z. B. UWG-5A-TEST-FUNDSTELLE=rot, PANGV-4-GRUNDPREIS=rot
   - Verstöße, für die es keine Regel im Katalog gibt: in die Spalte "Weitere Verstöße" mit Rechtsgrundlage
   - Kurze Begründung, Name, Datum
3. Bitte ohne OnClear-Ergebnisse bewerten.

Für dich
- Fundort und Veröffentlichungsdatum in quellen.csv nachtragen.
- Nur veröffentlichte Werbemittel verwenden.
- Bilder und PDFs: optional eine Begleitdatei <datei>.txt mit Zusatzinfos (z. B. Kleingedrucktes).
- Danach: python -m onclear testset bewertung-einlesen <dieser Ordner>
"""
