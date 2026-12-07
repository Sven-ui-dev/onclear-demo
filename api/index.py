"""OnClear Partner-Demo: API als Vercel-Python-Funktion.

Alle Routen liegen unter /api/py/ (Next.js leitet sie in der Entwicklung an uvicorn weiter, auf Vercel an diese
Funktion). Die Prüflogik kommt unverändert aus dem Prototyp im Ordner engine/ (scripts/sync_engine.sh).
"""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import date
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse

BASIS = Path(__file__).resolve().parent.parent
ENGINE = BASIS / "engine"
sys.path.insert(0, str(ENGINE))
os.environ.setdefault("ONCLEAR_RUNS_DIR", str(Path(tempfile.gettempdir()) / "onclear-runs"))

from onclear import eingabe, katalog as katalog_mod  # noqa: E402
from onclear.config import Settings, load_dotenv  # noqa: E402

load_dotenv(BASIS / ".env")          # nur lokal; auf Vercel kommen die Werte aus den Projekteinstellungen
from onclear.gremium import fuehre_pruefung  # noqa: E402

app = FastAPI(docs_url="/api/py/docs", openapi_url="/api/py/openapi.json")

MAX_BYTES = 4 * 1024 * 1024          # Vercel nimmt höchstens 4,5 MB je Anfrage an
ENDUNGEN = {".txt", ".md", ".html", ".htm", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf"}


# ---------------------------------------------------------------- Zugang und Limits

def _zugaenge() -> dict[str, dict]:
    """ONCLEAR_ZUGANG="kanzlei-mueller:CODE1:20;agentur-x:CODE2:10" (Name:Code:Prüfungen pro Tag)."""
    out = {}
    for teil in os.environ.get("ONCLEAR_ZUGANG", "").replace("\n", ";").split(";"):
        felder = [f.strip() for f in teil.split(":")]
        if len(felder) >= 2 and felder[1]:
            limit = int(felder[2]) if len(felder) > 2 and felder[2].isdigit() else 20
            out[felder[1]] = {"partner": felder[0], "limit": limit}
    return out


def _kv_url_token() -> tuple[str, str]:
    url = os.environ.get("KV_REST_API_URL") or os.environ.get("UPSTASH_REDIS_REST_URL") or ""
    tok = os.environ.get("KV_REST_API_TOKEN") or os.environ.get("UPSTASH_REDIS_REST_TOKEN") or ""
    return url.rstrip("/"), tok


def _kv(*befehl: str):
    """Ein Befehl an Upstash Redis (REST). Ohne Konfiguration None."""
    url, tok = _kv_url_token()
    if not url:
        return None
    req = urllib.request.Request(url, data=json.dumps(list(befehl)).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())["result"]


_lokal: dict[str, float] = {}         # Rückfall ohne Redis: zählt nur je laufender Instanz
_lokal_lock = threading.Lock()


def _zaehler(schluessel: str, delta: float = 0.0) -> float:
    tag = date.today().isoformat()
    k = f"onclear:{tag}:{schluessel}"
    if _kv_url_token()[0]:
        if delta:
            wert = _kv("INCRBYFLOAT", k, str(delta))
            _kv("EXPIRE", k, "172800")
            return float(wert)
        return float(_kv("GET", k) or 0)
    with _lokal_lock:
        _lokal[k] = _lokal.get(k, 0.0) + delta
        return _lokal[k]


def _pruefe_zugang(code: str | None) -> dict:
    zug = _zugaenge()
    if not zug:
        if os.environ.get("ONCLEAR_OFFEN", "") in ("1", "true", "ja"):
            return {"partner": "offen", "limit": int(os.environ.get("ONCLEAR_OFFEN_LIMIT", "50")), "code": "offen"}
        raise HTTPException(503, "Kein Zugang eingerichtet (ONCLEAR_ZUGANG fehlt).")
    if not code or code not in zug:
        raise HTTPException(401, "Einladungscode ungültig.")
    return {**zug[code], "code": code}


def _rest(z: dict) -> int:
    return max(0, z["limit"] - int(_zaehler(f"anzahl:{z['code']}")))


def _settings() -> Settings:
    s = Settings.from_env()
    if not s.test_mode and s.check_live():
        s.test_mode = True            # ohne API-Schlüssel läuft die Demo automatisch im Testmodus
    s.max_cost_eur = min(s.max_cost_eur, float(os.environ.get("ONCLEAR_MAX_EUR_JE_PRUEFUNG", "0.50")))
    return s


_katalog = None


def _k():
    global _katalog
    if _katalog is None:
        _katalog = katalog_mod.lade(_settings().katalog_dir)
    return _katalog


# ---------------------------------------------------------------- Daten für die Oberfläche

def _kennzahlen() -> dict:
    p = ENGINE / "kennzahlen" / "kennzahlen.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _beispiele() -> list[dict]:
    ordner = ENGINE / "testset_urteile"
    if not (ordner / "urteile.csv").exists():
        return []
    texte_json = ordner / "texte.json"
    texte = json.loads(texte_json.read_text(encoding="utf-8")) if texte_json.exists() else {}
    letzter = {}
    lauf = ENGINE / "kennzahlen" / "urteile_lauf.json"
    if lauf.exists():
        for f in json.loads(lauf.read_text(encoding="utf-8")).get("faelle", []):
            letzter[f["datei"]] = {"ampel": f.get("ist_gesamt"), "regeln": f.get("ist_regeln") or {}}
    out = []
    with (ordner / "urteile.csv").open(encoding="utf-8-sig") as fh:
        for z in csv.DictReader(fh, delimiter=";"):
            datei = z["Datei"]
            out.append({
                "id": Path(datei).stem, "datei": datei, "bereich": z["Bereich"], "gericht": z["Gericht"],
                "datum": z["Datum"], "aktenzeichen": z["Aktenzeichen"], "ergebnis_gericht": z["Ergebnis Gericht"],
                "erwartung": z["Erwartung OnClear"], "erwartete_regeln": z["Erwartete Regeln"],
                "anmerkung": z["Anmerkung"], "quelle": z["Quelle"],
                "text": texte.get(datei) or (ordner / datei).read_text(encoding="utf-8").strip(),
                "letzter_lauf": letzter.get(datei),
            })
    return out


# ---------------------------------------------------------------- Routen

@app.get("/api/py/status")
def status():
    s = _settings()
    k = _k()
    amtlich = ENGINE / "normtexte" / "amtlich" / "stand.json"
    stand = json.loads(amtlich.read_text(encoding="utf-8")) if amtlich.exists() else {}
    return {
        "modus": "test" if s.test_mode else "live",
        "katalog": k.version,
        "regeln": len(k.regeln),
        "normtexte_amtlich": len(stand),
        "zugang": "codes" if _zugaenge() else ("offen" if os.environ.get("ONCLEAR_OFFEN") else "fehlt"),
        "tageszaehler": "redis" if _kv_url_token()[0] else "je Instanz (nicht verlässlich)",
        "kennzahlen": _kennzahlen(),
    }


@app.post("/api/py/zugang")
def zugang(x_onclear_code: str | None = Header(default=None)):
    z = _pruefe_zugang(x_onclear_code)
    return {"partner": z["partner"], "rest_heute": _rest(z), "limit": z["limit"]}


@app.get("/api/py/beispiele")
def beispiele():
    return _beispiele()


@app.post("/api/py/pruefen")
async def pruefen(
    x_onclear_code: str | None = Header(default=None),
    text: str | None = Form(default=None),
    beispiel: str | None = Form(default=None),
    zusatz: str | None = Form(default=None),
    datei: UploadFile | None = File(default=None),
):
    z = _pruefe_zugang(x_onclear_code)
    if _rest(z) <= 0:
        raise HTTPException(429, f"Tageslimit von {z['limit']} Prüfungen erreicht.")
    budget = float(os.environ.get("ONCLEAR_TAGESBUDGET_EUR", "10"))
    if _zaehler("kosten") >= budget:
        raise HTTPException(429, "Das Tagesbudget der Demo ist aufgebraucht. Bitte morgen erneut versuchen.")

    s = _settings()
    tmp = Path(tempfile.mkdtemp(prefix="onclear-in-"))
    try:
        if beispiel:
            b = next((x for x in _beispiele() if x["id"] == beispiel), None)
            if not b:
                raise HTTPException(404, "Beispiel nicht gefunden.")
            wm = eingabe.von_text(b["text"], name=Path(b["datei"]).name)
        elif datei is not None and datei.filename:
            endung = Path(datei.filename).suffix.lower()
            if endung not in ENDUNGEN:
                raise HTTPException(415, "Erlaubt sind Text, HTML, PNG, JPG, WEBP, GIF und PDF.")
            roh = await datei.read()
            if len(roh) > MAX_BYTES:
                raise HTTPException(413, "Datei größer als 4 MB.")
            ziel = tmp / f"werbemittel{endung}"
            ziel.write_bytes(roh)
            if zusatz and zusatz.strip():
                (tmp / f"werbemittel{endung}.txt").write_text(zusatz.strip(), encoding="utf-8")
            wm = eingabe.lade(str(ziel), test_mode=s.test_mode)
            wm.name = datei.filename
        elif text and text.strip():
            if len(text) > 20000:
                raise HTTPException(413, "Text länger als 20.000 Zeichen.")
            wm = eingabe.von_text(text.strip(), name="eingabe.txt")
        else:
            raise HTTPException(400, "Bitte Text eingeben, eine Datei hochladen oder ein Beispiel wählen.")

        _zaehler(f"anzahl:{z['code']}", 1)
        t0 = time.time()
        erg, ordner = fuehre_pruefung(wm, s, _k())
        ergebnis = json.loads((ordner / "ergebnis.json").read_text(encoding="utf-8"))
        _zaehler("kosten", float(ergebnis.get("kosten_eur") or 0))
        antwort = {
            "ergebnis": ergebnis,
            "bericht_html": (ordner / "bericht.html").read_text(encoding="utf-8"),
            "protokoll_jsonl": (ordner / "protokoll.jsonl").read_text(encoding="utf-8"),
            "dauer_s": round(time.time() - t0, 1),
            "rest_heute": _rest(z),
        }
        return JSONResponse(antwort)
    except eingabe.EingabeFehler as ex:
        raise HTTPException(400, str(ex))
    finally:
        # Nichts bleibt liegen: Eingabe und Prüfordner werden nach der Antwort gelöscht.
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        if "ordner" in locals():
            shutil.rmtree(ordner, ignore_errors=True)
