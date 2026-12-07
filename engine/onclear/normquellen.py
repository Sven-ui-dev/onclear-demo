"""Automatischer Import amtlicher Normtexte und Änderungsprüfung.

Quellen (normquellen.yaml):
  - Bundesrecht: gesetze-im-internet.de, XML-Gesamtausgabe je Gesetz (xml.zip), Verzeichnis gii-toc.xml
  - EU-Recht:    Cellar (Publications Office) per CELEX mit Content Negotiation; neueste konsolidierte
                 Fassung über den SPARQL-Endpunkt; Fallback EUR-Lex-HTML

Ergebnis: normtexte/amtlich/<ordner>/<datei>.txt und normtexte/amtlich/stand.json mit SHA-256 je Text.
Ändert sich ein Text, wird er in stand.json als "pruefen" markiert und in aenderungen.jsonl vermerkt,
bis er mit `python -m onclear normtexte bestaetigen <ref>` bestätigt wird.

Alle Basis-URLs lassen sich per Umgebungsvariable umstellen (Tests, Spiegel):
  GII_BASE, GII_TOC, CELLAR_BASE, EURLEX_BASE, SPARQL_URL
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from .eingabe import html_zu_text

UA = {"user-agent": "OnClear-Normimport/0.2 (+Vorpruefung; kontakt im Impressum)"}


class ImportFehler(RuntimeError):
    pass


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default).rstrip("/")


def _get(url: str, headers: dict | None = None, timeout: int = 60) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---- Bundesrecht (gesetze-im-internet.de) ------------------------------------------


def dateiname(enbez: str) -> str | None:
    e = enbez.strip()
    m = re.match(r"§+\s*(\d+[a-z]?)", e)
    if m:
        return m.group(1)
    if re.match(r"(Anhang|Anlage)", e, re.IGNORECASE):
        return "anhang"
    return None


def _gii_text(elem: ET.Element) -> str:
    teile = []
    for p in elem.iter():
        if p.tag in ("P", "DT", "DD", "LA", "title") and (p.text or len(p)):
            t = " ".join("".join(p.itertext()).split())
            if t:
                teile.append(t)
    if not teile:
        teile = [" ".join("".join(elem.itertext()).split())]
    seen, out = set(), []
    for t in teile:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return "\n".join(out)


def parse_gii_xml(xml_bytes: bytes) -> tuple[dict[str, str], str | None]:
    """Gibt ({dateiname: text}, stand) zurück. stand = jüngstes builddate der Normen, falls vorhanden."""
    root = ET.fromstring(xml_bytes)
    out: dict[str, str] = {}
    builds = []
    for norm in root.iter("norm"):
        if norm.get("builddate"):
            builds.append(norm.get("builddate"))
        enbez = norm.findtext("metadaten/enbez") or ""
        name = dateiname(enbez)
        if not name:
            continue
        textelem = norm.find("textdaten/text")
        if textelem is None:
            continue
        text = _gii_text(textelem)
        if not text.strip():
            continue
        kopf = f"{enbez} {norm.findtext('metadaten/titel') or ''}".strip()
        out[name] = (out[name] + "\n" if name in out else "") + f"{kopf}\n{text}"
    return out, (max(builds) if builds else None)


# Rückwärtskompatibel zu tools/normtexte_laden.py
parse_xml = lambda b: parse_gii_xml(b)[0]  # noqa: E731


def gii_toc() -> set[str]:
    """Kürzel aller Gesetze laut gii-toc.xml (für die Prüfung, ob ein Kürzel noch existiert)."""
    status, _, body = _get(_env("GII_TOC", "https://www.gesetze-im-internet.de/gii-toc.xml"))
    if status != 200:
        raise ImportFehler(f"gii-toc.xml nicht abrufbar (HTTP {status})")
    root = ET.fromstring(body)
    kuerzel = set()
    for link in root.iter("link"):
        m = re.search(r"gesetze-im-internet\.de/([^/]+)/xml\.zip", link.text or "")
        if m:
            kuerzel.add(m.group(1))
    return kuerzel


def lade_bund(slug: str) -> tuple[dict[str, str], dict]:
    url = f"{_env('GII_BASE', 'https://www.gesetze-im-internet.de')}/{slug}/xml.zip"
    status, _, body = _get(url)
    if status != 200:
        raise ImportFehler(f"{url}: HTTP {status}")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        name = next((n for n in z.namelist() if n.endswith(".xml")), None)
        if not name:
            raise ImportFehler(f"{url}: keine XML-Datei im Archiv")
        texte, stand = parse_gii_xml(z.read(name))
    if not texte:
        raise ImportFehler(f"{url}: keine Paragrafen gefunden")
    return texte, {"quelle": url, "stand": stand}


# ---- EU-Recht (Cellar / EUR-Lex) ----------------------------------------------------

SPARQL_KONSOLIDIERT = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?celex WHERE {{
  ?w cdm:resource_legal_id_celex ?celex .
  FILTER(STRSTARTS(STR(?celex), "0{basis}-"))
}}"""


def neueste_konsolidierung(celex: str, heute: date | None = None) -> str | None:
    """Sucht die neueste konsolidierte Fassung (CELEX 0<basis>-JJJJMMTT) mit Datum <= heute."""
    heute = heute or date.today()
    basis = celex[1:] if celex.startswith(("3", "0")) else celex
    q = SPARQL_KONSOLIDIERT.format(basis=basis)
    url = _env("SPARQL_URL", "https://publications.europa.eu/webapi/rdf/sparql") + "?" + urllib.parse.urlencode(
        {"query": q, "format": "application/sparql-results+json"})
    letzter: Exception | None = None
    for _ in range(2):
        try:
            status, _, body = _get(url, {"accept": "application/sparql-results+json"}, timeout=60)
            if status == 200:
                break
            letzter = ImportFehler(f"SPARQL HTTP {status}")
        except Exception as e:  # noqa: BLE001
            letzter = e
    else:
        raise letzter or ImportFehler("SPARQL nicht erreichbar")
    daten = json.loads(body)
    kandidaten = []
    for b in daten.get("results", {}).get("bindings", []):
        c = b.get("celex", {}).get("value", "")
        m = re.fullmatch(rf"0{re.escape(basis)}-(\d{{8}})", c)
        if m:
            d = datetime.strptime(m.group(1), "%Y%m%d").date()
            if d <= heute:
                kandidaten.append((d, c))
    return max(kandidaten)[1] if kandidaten else None


def _cellar(celex: str) -> tuple[str, str]:
    """Holt das Dokument per Content Negotiation. Gibt (html, url) zurück."""
    url = f"{_env('CELLAR_BASE', 'https://publications.europa.eu')}/resource/celex/{celex}"
    letzter = ""
    for sprache in ("deu", "de"):
        headers = {"accept": "application/xhtml+xml, text/html;q=0.9", "accept-language": sprache}
        status, _, body = _get(url, headers)
        if status == 200:
            return body.decode("utf-8", "replace"), url
        if status == 300:
            # Mehrere Manifestationen: Liste der Links, (X)HTML bevorzugen
            links = re.findall(r'href="([^"]+)"', body.decode("utf-8", "replace"))
            links = [urllib.parse.urljoin(url, l) for l in links]
            wahl = next((l for l in links if re.search(r"xhtml|\.html?|/DOC_\d", l, re.I)), links[0] if links else None)
            if wahl:
                s2, _, b2 = _get(wahl, headers)
                if s2 == 200:
                    return b2.decode("utf-8", "replace"), wahl
        letzter = f"HTTP {status}"
    raise ImportFehler(f"Cellar {celex}: {letzter}")


def _eurlex_html(celex: str) -> tuple[str, str]:
    url = f"{_env('EURLEX_BASE', 'https://eur-lex.europa.eu')}/legal-content/DE/TXT/HTML/?uri=CELEX:{celex}"
    status, _, body = _get(url)
    text = body.decode("utf-8", "replace")
    if status != 200 or re.search(r"challenge|captcha|awswaf", text[:5000], re.I):
        raise ImportFehler(f"EUR-Lex {celex}: HTTP {status} oder Bot-Schutz; bitte Text von Hand ablegen")
    return text, url


ART = re.compile(r"^Artikel\s+(\d+[a-z]?)\s*$")
ANHANG = re.compile(r"^ANHANG\s*([IVXLC]+)?\s*$")
MARKER = re.compile(r"[▼►◄]\s*[A-Z]?\d*")


def teile_eu_text(html: str) -> dict[str, str]:
    """Teilt ein EU-Dokument in Artikel und Anhänge: {"art-50": text, "anhang-i": text}."""
    zeilen = [MARKER.sub("", z).strip() for z in html_zu_text(html).splitlines()]
    zeilen = [z for z in zeilen if z]
    out: dict[str, list[str]] = {}
    aktuell = None
    for z in zeilen:
        m, a = ART.match(z), ANHANG.match(z)
        if m:
            aktuell = f"art-{m.group(1)}"
        elif a:
            aktuell = f"anhang-{(a.group(1) or 'i').lower()}"
        if aktuell:
            out.setdefault(aktuell, []).append(z)
    return {k: "\n".join(v) for k, v in out.items()}


def _hole_eu(eintrag: dict, letzte_celex: str | None = None) -> tuple[str, dict]:
    """Lädt ein EU-Dokument (konsolidiert, wenn verfügbar). Gibt (html, meta) zurück.

    Scheitert die Suche nach der neuesten konsolidierten Fassung, wird die zuletzt geladene konsolidierte
    Fassung erneut verwendet, damit ein Ausfall des SPARQL-Endpunkts nie auf die Originalfassung zurückstuft.
    """
    celex = str(eintrag["celex"])
    modus = str(eintrag.get("konsolidiert", "auto"))
    hinweise = []
    ziel = celex
    if modus == "auto":
        try:
            ziel = neueste_konsolidierung(celex) or celex
            if ziel == celex:
                hinweise.append("keine konsolidierte Fassung gefunden, Originalfassung verwendet")
        except Exception as e:  # noqa: BLE001
            if letzte_celex and letzte_celex.startswith("0"):
                ziel = letzte_celex
                hinweise.append(f"Suche nach konsolidierter Fassung fehlgeschlagen ({e}), letzte bekannte Fassung {ziel} verwendet")
            else:
                hinweise.append(f"Suche nach konsolidierter Fassung fehlgeschlagen ({e}), Originalfassung verwendet")
    elif modus not in ("nein", "no", "false"):
        ziel = modus
    try:
        html, url = _cellar(ziel)
        weg = "cellar"
    except ImportFehler as e:
        hinweise.append(str(e))
        html, url = _eurlex_html(ziel)
        weg = "eurlex"
    return html, {"quelle": url, "celex": ziel, "weg": weg,
                  "stand": ziel.split("-")[1] if "-" in ziel else None, "hinweise": hinweise}


def lade_eu(eintrag: dict, letzte_celex: str | None = None) -> tuple[dict[str, str], dict]:
    html, meta = _hole_eu(eintrag, letzte_celex)
    teile = teile_eu_text(html)
    fehlend = [n for n in eintrag.get("erwartet", []) if f"art-{n}" not in teile]
    if not teile or fehlend:
        raise ImportFehler(f"{meta['celex']}: Artikel {fehlend or 'keine'} nicht gefunden; Format geändert?")
    return teile, meta


def lade_liste(eintrag: dict, letzte_celex: str | None = None, ablage: Path | None = None) -> tuple[list[dict], dict]:
    """Lädt eine Liste zugelassener Angaben (derzeit: health_claims aus VO (EU) 432/2012)."""
    from .listen import parse_432_html
    if eintrag["name"] != "health_claims":
        raise ImportFehler(f"Unbekannte Liste {eintrag['name']}")
    html, meta = _hole_eu(eintrag, letzte_celex)
    angaben = [a.__dict__ for a in parse_432_html(html)]
    mindestens = int(eintrag.get("mindestens", 1))
    if len(angaben) < mindestens:
        hinweis = ""
        if ablage:
            ablage.mkdir(parents=True, exist_ok=True)
            roh = ablage / f"{eintrag['name']}.fehler.html"
            roh.write_text(html, encoding="utf-8")
            hinweis = f"; Rohdaten in {roh}"
        raise ImportFehler(f"{meta['celex']}: nur {len(angaben)} Angaben gefunden (erwartet ≥ {mindestens}){hinweis}")
    return angaben, meta


# ---- Stand und Änderungen ---------------------------------------------------------------


@dataclass
class Ergebnis:
    neu: list[str] = field(default_factory=list)
    geaendert: list[str] = field(default_factory=list)          # vom Katalog genutzt -> markiert
    geaendert_ungenutzt: list[str] = field(default_factory=list)  # nur protokolliert
    unveraendert: list[str] = field(default_factory=list)
    fehler: list[str] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)


def lade_stand(amtlich: Path) -> dict:
    p = amtlich / "stand.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def speichere_stand(amtlich: Path, stand: dict) -> None:
    amtlich.mkdir(parents=True, exist_ok=True)
    (amtlich / "stand.json").write_text(json.dumps(stand, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def _schreibe(amtlich: Path, ordner: str, texte: dict[str, str], meta: dict, stand: dict, erg: Ergebnis,
              genutzt: set[str] | None = None) -> None:
    jetzt = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (amtlich / ordner).mkdir(parents=True, exist_ok=True)
    for name, text in sorted(texte.items()):
        ref = f"{ordner}/{name}"
        h = sha(text)
        alt = stand.get(ref)
        kopf = f"Quelle: {meta['quelle']}" + (f" · Stand {meta['stand']}" if meta.get("stand") else "")
        (amtlich / f"{ref}.txt").write_text(f"{kopf}\n\n{text}\n", encoding="utf-8")
        eintrag = {"sha256": h, "quelle": meta["quelle"], "stand": meta.get("stand"), "abgerufen": jetzt,
                   "celex": meta.get("celex")}
        if alt is None:
            eintrag.update(pruefen=False, geaendert_am=None)
            erg.neu.append(ref)
        elif alt.get("sha256") != h:
            relevant = genutzt is None or ref in genutzt
            eintrag.update(pruefen=relevant or alt.get("pruefen", False), geaendert_am=jetzt,
                           sha256_vorher=alt.get("sha256"))
            (erg.geaendert if relevant else erg.geaendert_ungenutzt).append(ref)
            with (amtlich / "aenderungen.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"zeit": jetzt, "ref": ref, "vorher": alt.get("sha256"), "nachher": h,
                                    "celex_vorher": alt.get("celex"), "celex_nachher": meta.get("celex"),
                                    "quelle": meta["quelle"], "stand": meta.get("stand"), "katalog": relevant},
                                   ensure_ascii=False) + "\n")
        else:
            eintrag.update(pruefen=alt.get("pruefen", False), geaendert_am=alt.get("geaendert_am"))
            erg.unveraendert.append(ref)
        stand[ref] = eintrag


def _schreibe_liste(amtlich: Path, name: str, angaben: list[dict], meta: dict, stand: dict, erg: Ergebnis) -> None:
    jetzt = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ref = f"listen/{name}"
    inhalt = json.dumps(angaben, ensure_ascii=False, sort_keys=True)
    h = sha(inhalt)
    (amtlich / "listen").mkdir(parents=True, exist_ok=True)
    (amtlich / f"{ref}.json").write_text(json.dumps(
        {"quelle": meta["quelle"], "celex": meta.get("celex"), "stand": meta.get("stand"), "abgerufen": jetzt,
         "anzahl": len(angaben), "angaben": angaben}, ensure_ascii=False, indent=1), encoding="utf-8")
    alt = stand.get(ref)
    eintrag = {"sha256": h, "quelle": meta["quelle"], "stand": meta.get("stand"), "abgerufen": jetzt,
               "celex": meta.get("celex"), "anzahl": len(angaben)}
    if alt is None:
        eintrag.update(pruefen=False, geaendert_am=None)
        erg.neu.append(ref)
    elif alt.get("sha256") != h:
        eintrag.update(pruefen=True, geaendert_am=jetzt, sha256_vorher=alt.get("sha256"))
        erg.geaendert.append(ref)
        with (amtlich / "aenderungen.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"zeit": jetzt, "ref": ref, "vorher": alt.get("sha256"), "nachher": h,
                                "anzahl_vorher": alt.get("anzahl"), "anzahl_nachher": len(angaben)},
                               ensure_ascii=False) + "\n")
    else:
        eintrag.update(pruefen=alt.get("pruefen", False), geaendert_am=alt.get("geaendert_am"))
        erg.unveraendert.append(ref)
    stand[ref] = eintrag


def _letzte_celex(stand: dict, prefix: str) -> str | None:
    for ref, e in stand.items():
        if ref.startswith(prefix) and e.get("celex"):
            return e["celex"]
    return None


def importiere(basis: Path, quellen_datei: Path, nur: str | None = None, quelle: str | None = None,
               toc: bool = True, log=print, genutzt: set[str] | None = None) -> Ergebnis:
    amtlich = basis / "amtlich"
    cfg = yaml.safe_load(quellen_datei.read_text(encoding="utf-8")) or {}
    stand = lade_stand(amtlich)
    erg = Ergebnis()

    if nur in (None, "bund"):
        bund = [b for b in cfg.get("bund", []) if not quelle or b["ordner"] == quelle]
        if bund and toc:
            try:
                bekannt = gii_toc()
                for b in bund:
                    if b["slug"] not in bekannt:
                        erg.hinweise.append(f"{b['slug']} nicht mehr in gii-toc.xml; Kürzel geändert?")
            except Exception as e:  # noqa: BLE001
                erg.hinweise.append(f"gii-toc.xml nicht geprüft: {e}")
        for b in bund:
            try:
                texte, meta = lade_bund(b["slug"])
                _schreibe(amtlich, b["ordner"], texte, meta, stand, erg, genutzt)
                speichere_stand(amtlich, stand)
                log(f"  {b['ordner']:<8} {len(texte):>4} Dateien  {meta['quelle']}", flush=True)
            except Exception as e:  # noqa: BLE001
                erg.fehler.append(f"{b['slug']}: {e}")
                log(f"  {b['ordner']:<8} FEHLER {e}")

    if nur in (None, "eu"):
        for e_ in [x for x in cfg.get("eu", []) if not quelle or x["ordner"] == quelle]:
            try:
                texte, meta = lade_eu(e_, _letzte_celex(stand, f"{e_['ordner']}/"))
                _schreibe(amtlich, e_["ordner"], texte, meta, stand, erg, genutzt)
                speichere_stand(amtlich, stand)
                erg.hinweise.extend(f"{e_['ordner']}: {h}" for h in meta.get("hinweise", []))
                log(f"  {e_['ordner']:<8} {len(texte):>4} Dateien  {meta['celex']} via {meta['weg']}", flush=True)
            except Exception as ex:  # noqa: BLE001
                erg.fehler.append(f"{e_['celex']}: {ex}")
                log(f"  {e_['ordner']:<8} FEHLER {ex}")

    if nur in (None, "listen"):
        for l in [x for x in cfg.get("listen", []) if not quelle or x["name"] == quelle]:
            try:
                angaben, meta = lade_liste(l, _letzte_celex(stand, f"listen/{l['name']}"), amtlich / "listen")
                _schreibe_liste(amtlich, l["name"], angaben, meta, stand, erg)
                speichere_stand(amtlich, stand)
                erg.hinweise.extend(f"{l['name']}: {h}" for h in meta.get("hinweise", []))
                log(f"  {l['name']:<14} {len(angaben):>4} Angaben  {meta['celex']} via {meta['weg']}", flush=True)
            except Exception as ex:  # noqa: BLE001
                erg.fehler.append(f"{l['name']}: {ex}")
                log(f"  {l['name']:<14} FEHLER {ex}")

    speichere_stand(amtlich, stand)
    return erg


def bestaetige(basis: Path, refs: list[str]) -> list[str]:
    amtlich = basis / "amtlich"
    stand = lade_stand(amtlich)
    ziel = [r for r in stand if stand[r].get("pruefen")] if refs == ["alle"] else refs
    erledigt = []
    for r in ziel:
        if r in stand and stand[r].get("pruefen"):
            stand[r]["pruefen"] = False
            stand[r]["bestaetigt_am"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            erledigt.append(r)
    speichere_stand(amtlich, stand)
    return erledigt


def betroffene_regeln(katalog, refs: list[str]) -> dict[str, list[str]]:
    """Welche Regeln nutzen die geänderten Normtexte oder Listen? {ref: [regel_ids]}"""
    out: dict[str, list[str]] = {}
    for ref in refs:
        out[ref] = [r.id for r in katalog.regeln
                    if ref in r.normtext_ref or (r.liste and ref == f"listen/{r.liste}")]
    return out
