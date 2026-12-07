"""Normtexte für Gutachter und Belegprüfer.

Reihenfolge der Suche je Referenz (z. B. ``uwg/5``):
  1. normtexte/amtlich/<ref>.txt  (geladen mit tools/normtexte_laden.py oder von Hand aus EUR-Lex)
  2. normtexte/test/<ref>.txt     (nur im Testmodus; synthetische, nicht amtliche Texte)

Im Live-Modus werden Testtexte nie verwendet, damit der Belegprüfer kein Zitat
gegen einen erfundenen Text bestätigt.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Normtext:
    ref: str
    text: str
    quelle: str  # "amtlich" | "test"
    sha256: str = ""
    pruefen: bool = False  # amtlicher Text hat sich seit der letzten Bestätigung geändert


class Normtexte:
    def __init__(self, basis: Path, test_mode: bool):
        self.basis = basis
        self.test_mode = test_mode
        self._cache: dict[str, Normtext | None] = {}
        stand_datei = basis / "amtlich" / "stand.json"
        try:
            self.stand = json.loads(stand_datei.read_text(encoding="utf-8")) if stand_datei.exists() else {}
        except json.JSONDecodeError:
            self.stand = {}

    def get(self, refs: list[str]) -> Normtext | None:
        for ref in refs:
            nt = self._one(ref)
            if nt:
                return nt
        return None

    def _one(self, ref: str) -> Normtext | None:
        if ref in self._cache:
            return self._cache[ref]
        found = None
        ordner = ["amtlich"] + (["test"] if self.test_mode else [])
        for o in ordner:
            p = self.basis / o / f"{ref}.txt"
            if p.exists():
                text = p.read_text(encoding="utf-8").strip()
                st = self.stand.get(ref, {}) if o == "amtlich" else {}
                found = Normtext(ref, text, o, hashlib.sha256(text.encode("utf-8")).hexdigest(),
                                 bool(st.get("pruefen")))
                break
        self._cache[ref] = found
        return found

    def liste(self, name: str):
        """Lädt eine Liste zugelassener Angaben. Gibt (angaben, quelle, sha256, pruefen) oder None zurück."""
        from .listen import lade
        ordner = ["amtlich"] + (["test"] if self.test_mode else [])
        for o in ordner:
            p = self.basis / o / "listen" / f"{name}.json"
            if p.exists():
                st = self.stand.get(f"listen/{name}", {}) if o == "amtlich" else {}
                roh = p.read_text(encoding="utf-8")
                return lade(p), o, hashlib.sha256(roh.encode("utf-8")).hexdigest(), bool(st.get("pruefen"))
        return None

    def fehlende(self, refs_je_regel: dict[str, list[str]]) -> dict[str, list[str]]:
        """Regeln, für die kein amtlicher Text vorliegt."""
        out = {}
        for rid, refs in refs_je_regel.items():
            if not any((self.basis / "amtlich" / f"{r}.txt").exists() for r in refs):
                out[rid] = refs
        return out


def normalisiere(text: str) -> str:
    """Vereinheitlicht Text für den wörtlichen Abgleich (Leerraum, Anführungszeichen, Bindestriche)."""
    t = unicodedata.normalize("NFKC", text)
    t = t.replace("„", '"').replace("“", '"').replace("”", '"').replace("‚", "'").replace("‘", "'").replace("’", "'")
    t = t.replace("–", "-").replace("—", "-").replace("­", "")
    t = re.sub(r"\s+", " ", t)
    return t.strip().lower()


def zitat_gefunden(zitat: str, normtext: str, min_len: int = 20) -> bool:
    """True, wenn das Zitat wörtlich (nach Normalisierung) im Normtext steht.

    Auslassungen mit "..." sind erlaubt: jedes Teilstück muss in Reihenfolge vorkommen.
    Sehr kurze Zitate (unter min_len Zeichen) gelten nicht als Beleg.
    """
    z = normalisiere(zitat).strip('"').strip()
    n = normalisiere(normtext)
    if len(z.replace(".", "").replace(" ", "")) < min_len:
        return False
    teile = [t.strip() for t in re.split(r"\.\.\.|…|\[\.\.\.\]", z) if t.strip()]
    pos = 0
    for teil in teile:
        idx = n.find(teil, pos)
        if idx < 0:
            return False
        pos = idx + len(teil)
    return True
