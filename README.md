# OnClear Partner-Demo

Weboberfläche für den OnClear-Prototyp, zum Deploy auf Vercel. Partner melden sich mit einem Einladungscode an,
prüfen eigene Werbemittel (Text, Bild, PDF) oder einen der 81 Fälle aus Gerichtsentscheidungen und laden Bericht und
Protokoll herunter.

| Teil | Technik | Ort |
| --- | --- | --- |
| Oberfläche | Next.js 16, React 19, ohne weitere Bibliotheken | `app/`, `components/`, `lib/` |
| API | FastAPI als Vercel-Python-Funktion, Region Frankfurt (`fra1`) | `api/index.py` |
| Prüflogik | unveränderte Kopie des Prototyps | `engine/` |

Ohne `ANTHROPIC_API_KEY` läuft die Demo automatisch im Testmodus (Mock, keine Kosten).

## 1. Prüflogik vom Mac übernehmen

Der Ordner `engine/` enthält den Stand vom 07.12.2026 ohne amtliche Normtexte. Für den Live-Betrieb den Prototyp
mit den importierten Gesetzestexten und Basisläufen übernehmen:

```bash
cd ~/onclear_demo
scripts/sync_engine.sh ~/onclear_prototyp
```

Das Skript kopiert Code, Katalog, Prompts, Normtexte und das Urteils-Testset, liest die Kennzahlen aus
`runs/baseline-live.json` und `runs/baseline-urteile.json` und lässt `.env` und Prüfordner weg. Nach jeder
Änderung am Prototyp erneut ausführen und neu deployen.

## 2. Lokal starten

```bash
npm install
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt uvicorn
cp .env.example .env        # Code und ggf. API-Schlüssel eintragen
npm run dev                 # Oberfläche auf http://localhost:3000, API auf Port 8000
```

## 3. Auf Vercel deployen

1. Ordner in ein privates GitHub-Repository legen (`.env` steht in `.gitignore`).
2. Auf vercel.com: *Add New → Project*, Repository wählen. Framework wird als Next.js erkannt, sonst nichts ändern.
3. Unter *Settings → Environment Variables* eintragen:

| Variable | Pflicht | Bedeutung |
| --- | --- | --- |
| `ONCLEAR_ZUGANG` | ja | `name:code:limit` je Partner, getrennt durch `;`, z. B. `kanzlei-mueller:K7Q2-X9:20;agentur-nord:A4M8-P1:10` |
| `ANTHROPIC_API_KEY` | für live | ohne Schlüssel Testmodus |
| `ONCLEAR_MAX_EUR_JE_PRUEFUNG` | nein | Kostengrenze je Prüfung, Standard 0,50 € |
| `ONCLEAR_TAGESBUDGET_EUR` | nein | Kostengrenze je Tag über alle Partner, Standard 10 € |
| `KV_REST_API_URL`, `KV_REST_API_TOKEN` | empfohlen | Upstash Redis aus dem Vercel Marketplace; ohne zählt jede Instanz für sich |
| `PRICE_IN_DEFAULT` usw. | nein | Tokenpreise wie im Prototyp |

4. *Deploy*. Danach `https://<projekt>.vercel.app/api/py/status` aufrufen: `modus` muss `live` zeigen und
   `normtexte_amtlich` größer als 0 sein.

Einladungscodes ändern: Variable anpassen und *Redeploy*. Codes lang und zufällig wählen, z. B. `openssl rand -hex 6`.

## Grenzen

- **Laufzeit:** Eine Prüfung dauert 20 bis 60 Sekunden. `vercel.json` setzt 300 Sekunden. Falls der Tarif kürzere
  Laufzeiten erlaubt, brechen lange Prüfungen mit einer Meldung ab; dann `MAX_CALLS` senken oder Tarif prüfen.
- **Dateigröße:** Vercel nimmt höchstens 4,5 MB je Anfrage an; die Demo begrenzt auf 4 MB.
- **Tageslimit:** Ohne Upstash zählt jede Funktionsinstanz für sich, das Limit ist dann nur ungefähr. Die Grenze
  je Prüfung gilt immer.
- **Speicherung:** Eingabe, Bericht und Protokoll werden nach der Antwort auf dem Server gelöscht. Der Partner
  erhält sie nur als Download.
- **Datenschutz:** Impressum und Datenschutzhinweis sind Entwürfe mit Platzhaltern in eckigen Klammern. Vor dem
  ersten Partnerlink ausfüllen und prüfen lassen (Drittlandübermittlung an den KI-Anbieter, AV-Verträge).
- Die Seite ist mit `noindex` markiert und nicht für die Öffentlichkeit gedacht.

## API

| Route | Methode | Zweck |
| --- | --- | --- |
| `/api/py/status` | GET | Modus, Katalog, Kennzahlen |
| `/api/py/zugang` | POST | Code prüfen (Header `x-onclear-code`), Restkontingent |
| `/api/py/beispiele` | GET | Fälle aus Gerichtsentscheidungen mit letztem Lauf |
| `/api/py/pruefen` | POST | Prüfung; Formularfelder `text`, `datei` (+ `zusatz`) oder `beispiel` |
| `/api/py/docs` | GET | OpenAPI-Oberfläche |
