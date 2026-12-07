"""Prüfprotokoll als JSONL mit SHA-256-Hash-Kette.

h_n = SHA256(h_{n-1} || kanonisch(e_n)), h_0 = 64 Nullen.
Inhalte (Ein- und Ausgaben der Modelle) liegen getrennt in artefakte/; das Protokoll enthält nur ihre Hashes.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

NULL_HASH = "0" * 64


def kanonisch(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def sha(text: str | bytes) -> str:
    if isinstance(text, str):
        text = text.encode("utf-8")
    return hashlib.sha256(text).hexdigest()


class Protokoll:
    def __init__(self, ordner: Path):
        self.ordner = ordner
        self.datei = ordner / "protokoll.jsonl"
        self.artefakte = ordner / "artefakte"
        self.artefakte.mkdir(parents=True, exist_ok=True)
        self.seq = 0
        self.prev = NULL_HASH
        self._lock = threading.Lock()

    def eintrag(self, ereignis: str, daten: dict | None = None, inhalt=None) -> dict:
        """Hängt einen Eintrag an. `inhalt` wird als Artefakt gespeichert und nur gehasht protokolliert."""
        with self._lock:
            self.seq += 1
            e = {"seq": self.seq, "zeit": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                 "ereignis": ereignis, "daten": daten or {}, "inhalt_hash": None, "prev_hash": self.prev}
            if inhalt is not None:
                text = kanonisch(inhalt)
                e["inhalt_hash"] = sha(text)
                (self.artefakte / f"{self.seq:04d}-{ereignis}.json").write_text(text, encoding="utf-8")
            e["hash"] = sha(self.prev + kanonisch(e))
            self.prev = e["hash"]
            with self.datei.open("a", encoding="utf-8") as f:
                f.write(kanonisch(e) + "\n")
            return e


def pruefe_kette(datei: Path, artefakte: bool = True) -> tuple[bool, list[str]]:
    """Rechnet die Kette nach. Gibt (ok, Fehlerliste) zurück."""
    fehler: list[str] = []
    prev = NULL_HASH
    erwartet_seq = 1
    ordner = datei.parent / "artefakte"
    for nr, zeile in enumerate(datei.read_text(encoding="utf-8").splitlines(), 1):
        try:
            e = json.loads(zeile)
        except json.JSONDecodeError:
            fehler.append(f"Zeile {nr}: kein gültiges JSON")
            break
        h = e.pop("hash", None)
        if e.get("seq") != erwartet_seq:
            fehler.append(f"Zeile {nr}: seq {e.get('seq')} statt {erwartet_seq}")
        if e.get("prev_hash") != prev:
            fehler.append(f"Zeile {nr}: prev_hash passt nicht zur vorherigen Zeile")
        if sha(prev + kanonisch(e)) != h:
            fehler.append(f"Zeile {nr}: Hash stimmt nicht, Eintrag wurde verändert")
        if artefakte and e.get("inhalt_hash"):
            f = ordner / f"{e['seq']:04d}-{e['ereignis']}.json"
            if not f.exists():
                fehler.append(f"Zeile {nr}: Artefakt {f.name} fehlt (gelöscht?)")
            elif sha(f.read_text(encoding="utf-8")) != e["inhalt_hash"]:
                fehler.append(f"Zeile {nr}: Artefakt {f.name} wurde verändert")
        prev = h
        erwartet_seq += 1
    return (not fehler), fehler
