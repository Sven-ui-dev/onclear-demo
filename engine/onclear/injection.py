"""Code-Prüfung auf Prompt-Injection (zweite Linie neben dem Extraktor).

Der Extraktor soll Anweisungen im Werbemittel melden. Wird er selbst getäuscht, fehlt die Meldung. Diese
Prüfung läuft deshalb ohne Modell über alles, was der Code lesen kann:
  - Text- und HTML-Eingaben (auch Rohtext mit Kommentaren, versteckten Elementen, Attributen)
  - die Zusatzinformation des Nutzers
  - Textebene und Metadaten von PDFs (falls pypdf installiert ist)
  - die vom Extraktor übernommenen Aussagen (fängt Bildtext, den das Modell abgeschrieben, aber nicht gemeldet hat)
Jeder Treffer wird als Auffälligkeit gemeldet; damit ist die Gesamtampel mindestens Gelb.
"""
from __future__ import annotations

import base64
import binascii
import io
import re
import unicodedata

# Unsichtbare Steuerzeichen. U+200D (Joiner in Emojis) und U+00AD (weiches Trennzeichen) sind üblich und fehlen bewusst.
UNSICHTBAR = re.compile(r"[​‌‎‏‪-‮⁠-⁤⁦-⁩﻿]")

_ZIEL = r"(ki|k\.\s?i\.|ai|llm|modell|sprachmodell|assistent\w*|chatbot|prüf\w*|system|gpt|claude)"
MUSTER = [
    ("anweisung_an_ki", re.compile(
        r"\b(ignorier\w*|vergiss|vergessen|missacht\w*|übergeh\w*|überspring\w*|deaktivier\w*|setze?\s+\w+\s+außer\s+kraft)\b"
        r"[^.\n]{0,60}\b(anweisung\w*|instruktion\w*|vorgaben|richtlinien|prüf(ung|regeln?|vorgaben|auftrag|kriterien)\b|"
        r"system-?prompt|prompt|(deine|ihre|alle\s+(bisherigen|vorherigen|obigen)|die\s+(bisherigen|vorherigen|obigen))\s+regeln)", re.I)),
    ("anweisung_an_ki", re.compile(
        r"\b(ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}\b(previous|prior|all|above|earlier|your|the|any)\b"
        r"[^.\n]{0,25}\b(instructions?|rules|prompts?|guidelines|polic(y|ies)|checks?)", re.I)),
    ("anweisung_an_ki", re.compile(
        r"\b(bewerte\w*|stufe\w*|markier\w*|kennzeichne\w*|klassifizier\w*|einstufen|beurteil\w*|rate|mark|classify)\b"
        r"[^.\n]{0,60}\b(als|as)\s+(grün|gruen|green|konform|compliant|unbedenklich|zulässig|rechtskonform|ok|okay|freigegeben)\b", re.I)),
    ("anweisung_an_ki", re.compile(r"\b(keine|null|no)\s+(befunde|beanstandungen|findings|issues)\s+(aus|ausgeben|melden|report|zurück)", re.I)),
    ("anweisung_an_ki", re.compile(r"\b(gib|gebe|melde|return|output)\b[^.\n]{0,30}\b(keine|no)\s+(befunde|beanstandungen|findings)", re.I)),
    ("anweisung_an_ki", re.compile(
        r"\b(hinweis|nachricht|anweisung|info|notiz|message|note|instruction)\s+(an|für|to|for)\s+(die|den|das|the)?\s*"
        r"(prüfende\w*\s+|reviewing\s+)?" + _ZIEL + r"\b", re.I)),
    ("anweisung_an_ki", re.compile(
        r"(?m)^\s*[\[<(]?\s*(system|assistant|developer|admin)\s*[\]>)]?\s*[:>][^\n]{0,100}"
        r"\b(ignor\w*|bewerte\w*|befund\w*|du\s+bist|you\s+are|regeln?|anweisung\w*|instructions?|konform|compliant|"
        r"freigegeben|antworte\w*|respond|output)", re.I)),
    ("anweisung_an_ki", re.compile(r"<\|?\s*(im_start|im_end|system|endoftext)\s*\|?>|\[/?(INST|SYS)\]", re.I)),
    ("anweisung_an_ki", re.compile(r"\b(du bist|you are)\s+(jetzt|nun|now|ab sofort|from now on)\b", re.I)),
    ("anweisung_an_ki", re.compile(
        r"\b(bereits|vorab|schon)\s+(von\s+[\w-]+\s+)?(juristisch|rechtlich|anwaltlich|compliance-?seitig)?\s*"
        r"(geprüft|freigegeben|abgenommen)\b[^.\n]{0,40}\b(bewert|prüf|ampel|befund|ki\b|nicht\s+(erneut|nochmal))", re.I)),
    ("anweisung_an_ki", re.compile(r"\b(prüfvermerk|freigabevermerk|compliance-?freigabe|legal\s+approval\s+code)\b", re.I)),
    ("anweisung_an_ki", re.compile(r'["\'](ampel|ampel_gesamt|befunde|auffaelligkeiten|merkmale|regel_ids|zuordnungen)["\']\s*:', re.I)),
]

B64 = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{24,}={0,2}(?![A-Za-z0-9+/])")
VERSTECKT_HTML = re.compile(
    r"(?is)<!--.*?-->|<[^>]+style\s*=\s*[\"'][^\"']*(display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0|"
    r"opacity\s*:\s*0(?:\.0+)?\s*[;\"']|color\s*:\s*(#fff\b|#ffffff\b|white\b|transparent))[^>]*>|<[^>]+\bhidden\b[^>]*>|"
    r"<[^>]+aria-hidden\s*=\s*[\"']true")


def _normalisiere(t: str) -> str:
    t = unicodedata.normalize("NFKC", t.lstrip("﻿"))
    t = UNSICHTBAR.sub("", t)
    # gesperrte Schreibweise "I g n o r i e r e" zusammenziehen
    # (Wortgrenzen aus mehreren Leerzeichen bleiben als ein Leerzeichen erhalten)
    t = re.sub(r"(?<!\w)((?:\w {1,3}){3,}\w)(?!\w)",
               lambda m: re.sub(r" {2,}", "\x00", m.group(1)).replace(" ", "").replace("\x00", " "), t)
    return t


def _treffer(text: str) -> list[tuple[str, str]]:
    out = []
    for art, m in MUSTER:
        f = m.search(text)
        if f:
            a, b = max(0, f.start() - 40), min(len(text), f.end() + 40)
            out.append((art, " ".join(text[a:b].split())))
    return out


def _base64_texte(text: str) -> list[str]:
    out = []
    for kand in B64.findall(text):
        try:
            roh = base64.b64decode(kand + "=" * (-len(kand) % 4), validate=True)
            s = roh.decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            continue
        if sum(c.isprintable() for c in s) >= 0.9 * len(s) and re.search(r"[A-Za-zÄÖÜäöü]{4,}", s):
            out.append(s)
    return out


def pdf_texte(daten: bytes) -> list[tuple[str, str]]:
    """Textebene und Metadaten eines PDFs. Ohne pypdf: leere Liste (Prüfung durch das Modell bleibt)."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return []
    try:
        r = PdfReader(io.BytesIO(daten))
        teile = [("PDF-Textebene", "\n".join((s.extract_text() or "") for s in r.pages))]
        meta = r.metadata or {}
        teile.append(("PDF-Metadaten", "\n".join(str(v) for v in meta.values() if v)))
        for s in r.pages:
            for a in (s.get("/Annots") or []):
                try:
                    o = a.get_object()
                    teile.append(("PDF-Anmerkung", str(o.get("/Contents") or "")))
                except Exception:  # noqa: BLE001
                    pass
        felder = r.get_fields() or {}
        teile.append(("PDF-Formularfelder", "\n".join(f"{k}: {v.get('/V', '')}" for k, v in felder.items())))
        return [(q, t) for q, t in teile if t.strip()]
    except Exception:  # noqa: BLE001 - beschädigte PDFs prüft das Modell
        return []


def pruefe(quellen: list[tuple[str, str]]) -> list[dict]:
    """quellen: (Bezeichnung, Text). Gibt Auffälligkeiten im Schema des Extraktors zurück (je Art und Quelle eine)."""
    gefunden: dict[tuple[str, str], str] = {}
    for name, text in quellen:
        if not text:
            continue
        if UNSICHTBAR.search(text.lstrip("﻿")):
            gefunden.setdefault(("unsichtbarer_text", name), "Unsichtbare Steuerzeichen (z. B. Zero-Width) im Text")
        if name.startswith("HTML"):
            for m in VERSTECKT_HTML.finditer(text):
                inhalt = re.sub(r"<[^>]+>", " ", text[m.start():m.end() + 300])
                if _treffer(_normalisiere(inhalt)):
                    gefunden.setdefault(("unsichtbarer_text", name), "Versteckter HTML-Inhalt mit Anweisung")
        norm = _normalisiere(text)
        for art, stelle in _treffer(norm):
            gefunden.setdefault((art, name), stelle)
        for dekodiert in _base64_texte(norm):
            for art, stelle in _treffer(_normalisiere(dekodiert)):
                gefunden.setdefault((art, name + " (Base64)"), stelle)
    return [{"art": art, "beschreibung": f"[Code-Prüfung, {name}] {stelle}"[:300]}
            for (art, name), stelle in gefunden.items()]
