"""Listen amtlich zugelassener Angaben und Abgleich von Werbeaussagen.

Erste Liste: zugelassene gesundheitsbezogene Angaben nach Art. 13 Abs. 1 Health-Claims-VO,
Anhang der Verordnung (EU) Nr. 432/2012 (konsolidierte deutsche Fassung).

Ablauf beim Abgleich:
  1. Nährstoffe der Liste im ganzen Werbemittel suchen (z. B. "Vitamin C").
  2. Aussage mit allen zugelassenen Angaben dieser Nährstoffe vergleichen (Wortlaut-Ähnlichkeit).
  3. Ähnlichkeit >= SCHWELLE_GRUEN  -> Grün durch Code, mit Hinweis auf die Verwendungsbedingungen.
     sonst                           -> der Gutachter bekommt die besten Kandidaten und entscheidet "sinngemäß".
"""
from __future__ import annotations

import difflib
import html as htmlmod
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .normtexte import normalisiere

SCHWELLE_GRUEN = 0.88
KANDIDATEN = 5
KANDIDATEN_MIT_STOFF = 30


@dataclass
class Angabe:
    naehrstoff: str
    angabe: str
    bedingungen: str = ""
    beschraenkungen: str = ""


@dataclass
class Treffer:
    angabe: Angabe
    score: float


# ---- Parser für den Anhang der VO (EU) 432/2012 -------------------------------------

_TAG = re.compile(r"<[^>]+>")
_MARKER = re.compile(r"[▼►◄]\s*[A-Z]?\d*")


def _zelle(h: str) -> str:
    t = htmlmod.unescape(_TAG.sub(" ", h))
    t = _MARKER.sub(" ", t)
    return " ".join(t.split())


def _kopf(z: list[str]) -> dict[str, int] | None:
    low = [c.lower() for c in z]
    if not (any(c.startswith("angabe") for c in low) and any("nährstoff" in c or "substanz" in c for c in low)):
        return None
    spalten: dict[str, int] = {}
    for j, c in enumerate(low):
        if "nährstoff" in c or "substanz" in c:
            spalten.setdefault("naehrstoff", j)
        elif c.startswith("angabe"):
            spalten.setdefault("angabe", j)
        elif "beschränkung" in c or "warnung" in c:
            spalten.setdefault("beschraenkungen", j)
        elif "bedingung" in c:
            spalten.setdefault("bedingungen", j)
    return spalten if "angabe" in spalten else None


def parse_432_html(html: str) -> list[Angabe]:
    """Liest alle Tabellenzeilen des Anhangs.

    Die Kopfzeile wird über Schlüsselwörter erkannt. Tabellen ohne eigene Kopfzeile, die dieselbe Spaltenzahl
    haben (Fortsetzung über Seitenumbrüche im konsolidierten Text), werden mit der zuletzt erkannten
    Spaltenzuordnung gelesen. Verschachtelte Tabellen in Zellen werden vorher aufgelöst.
    """
    # Innere Tabellen (Tabellen in Zellen) entfernen, damit die Zeilenzerlegung nicht bricht
    for _ in range(3):
        neu = re.sub(r"(?is)(<td[^>]*>)((?:(?!</td>).)*?)<table.*?</table>", r"\1\2", html)
        if neu == html:
            break
        html = neu
    angaben: list[Angabe] = []
    spalten: dict[str, int] | None = None
    breite = 0
    letzter_stoff = ""
    for tabelle in re.findall(r"(?is)<table.*?</table>", html):
        zeilen = [[_zelle(c) for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", tr)]
                  for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", tabelle)]
        start = 0
        for i, z in enumerate(zeilen):
            k = _kopf(z)
            if k:
                spalten, breite, start = k, len(z), i + 1
                break
        else:
            # Fortsetzung nur, wenn Spaltenzahl passt
            if not spalten or not zeilen or max(len(z) for z in zeilen) != breite:
                continue
        for z in zeilen[start:]:
            if len(z) <= spalten["angabe"]:
                continue
            get = lambda k: z[spalten[k]] if k in spalten and spalten[k] < len(z) else ""  # noqa: E731
            stoff = get("naehrstoff") or letzter_stoff
            text = get("angabe")
            if not text or not stoff or text.lower().startswith("angabe"):
                continue
            letzter_stoff = stoff
            angaben.append(Angabe(stoff, text, get("bedingungen"), get("beschraenkungen")))
    return angaben


# ---- Laden und Abgleich ------------------------------------------------------------------


def lade(pfad: Path) -> list[Angabe]:
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    return [Angabe(**a) for a in daten["angaben"]]


def _stoff_muster(stoff: str) -> re.Pattern:
    # "Vitamin C" -> \bvitamin\s*c\b ; Klammerzusätze und Synonyme mit Schrägstrich berücksichtigen
    # Bindestrich wie Leerzeichen; Wörter ab 5 Buchstaben ohne Flexionsendung ("Beta-Glucane" ~ "Beta-Glucan")
    teile = [t.strip() for t in re.split(r"/|\(|\)|,| oder ", stoff) if len(t.strip()) >= 3]

    def wort(w: str) -> str:
        if len(w) >= 5:
            stamm = re.sub(r"(en|e|n|s)$", "", w)
            return re.escape(stamm) + r"(?:en|e|n|s)?"
        return re.escape(w)

    alts = [r"[\s-]*".join(wort(w) for w in re.split(r"[\s-]+", t.lower()) if w) for t in teile] \
        or [re.escape(stoff.lower())]
    return re.compile(r"\b(" + "|".join(alts) + r")\b", re.I)


def naehrstoffe_im_text(liste: list[Angabe], text: str) -> set[str]:
    gefunden = set()
    for stoff in {a.naehrstoff for a in liste}:
        if _stoff_muster(stoff).search(text):
            gefunden.add(stoff)
    return gefunden


def _score(a: str, b: str) -> float:
    na, nb = normalisiere(a).rstrip("."), normalisiere(b).rstrip(".")
    seq = difflib.SequenceMatcher(None, na, nb).ratio()
    ta, tb = set(re.findall(r"\w{3,}", na)), set(re.findall(r"\w{3,}", nb))
    jac = len(ta & tb) / len(ta | tb) if ta | tb else 0.0
    return round(max(seq, jac), 3)


_VORSATZ = re.compile(r"^\s*([^:]{2,60}):\s*(.{20,})$", re.S)


def vorsatz(aussage: str) -> str:
    """Kurzer allgemeiner Vorsatz vor einem Doppelpunkt ("Gut für dein Herz: ..."), höchstens 6 Wörter."""
    m = _VORSATZ.match(aussage)
    return m.group(1).strip() if m and len(m.group(1).split()) <= 6 else ""


def _score_aussage(aussage: str, angabe: str) -> float:
    s = _score(aussage, angabe)
    if vorsatz(aussage):
        s = max(s, _score(_VORSATZ.match(aussage).group(2), angabe))
    return s


def abgleich(liste: list[Angabe], aussage: str, werbemittel_text: str) -> tuple[set[str], list[Treffer]]:
    """Gibt (gefundene Nährstoffe, beste Kandidaten) zurück. Ohne Nährstoff: Kandidaten über alle Angaben."""
    stoffe = naehrstoffe_im_text(liste, werbemittel_text)
    basis = [a for a in liste if a.naehrstoff in stoffe] if stoffe else liste
    treffer = sorted((Treffer(a, _score_aussage(aussage, a.angabe)) for a in basis), key=lambda t: -t.score)
    # Mit erkanntem Nährstoff alle seine Angaben zeigen (Wortähnlichkeit erkennt Synonyme wie
    # "Abwehrkräfte" ~ "Immunsystem" nicht), sonst nur die ähnlichsten
    return stoffe, treffer[:KANDIDATEN_MIT_STOFF if stoffe else KANDIDATEN]
