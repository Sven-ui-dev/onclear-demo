#!/usr/bin/env bash
# Übernimmt den aktuellen Prototyp in engine/. Aufruf aus dem Demo-Ordner:
#   scripts/sync_engine.sh ~/onclear_prototyp
set -euo pipefail
QUELLE="${1:-$HOME/onclear_prototyp}"
ZIEL="$(cd "$(dirname "$0")/.." && pwd)/engine"
[ -d "$QUELLE/onclear" ] || { echo "Kein Prototyp unter $QUELLE"; exit 1; }

rm -rf "$ZIEL/onclear" "$ZIEL/katalog" "$ZIEL/prompts" "$ZIEL/normtexte" "$ZIEL/testset_urteile"
mkdir -p "$ZIEL/kennzahlen"
cp -R "$QUELLE/onclear" "$QUELLE/katalog" "$QUELLE/prompts" "$ZIEL/"
mkdir -p "$ZIEL/normtexte"
cp -R "$QUELLE/normtexte/test" "$ZIEL/normtexte/"
if [ -d "$QUELLE/normtexte/amtlich" ]; then
  cp -R "$QUELLE/normtexte/amtlich" "$ZIEL/normtexte/"
  # Rohdaten und Zwischenstände der Importe werden nicht gebraucht
  rm -rf "$ZIEL/normtexte/amtlich/_cache" "$ZIEL/normtexte/amtlich/aenderungen.jsonl" 2>/dev/null || true
fi
[ -d "$QUELLE/testset_urteile" ] && cp -R "$QUELLE/testset_urteile" "$ZIEL/"
find "$ZIEL" -name "__pycache__" -prune -exec rm -rf {} +
find "$ZIEL" -name ".env*" -delete

# Kennzahlen aus den gespeicherten Basisläufen
python3 - "$QUELLE" "$ZIEL/kennzahlen" <<'PY'
import json, sys
from pathlib import Path
quelle, ziel = Path(sys.argv[1]), Path(sys.argv[2])
k = json.loads((ziel / "kennzahlen.json").read_text()) if (ziel / "kennzahlen.json").exists() else {}
for name, datei in [("testset", "baseline-live.json"), ("urteile", "baseline-urteile.json")]:
    p = quelle / "runs" / datei
    if p.exists():
        d = json.loads(p.read_text())
        k[name] = {**k.get(name, {}), **d["kennzahlen"]}
        if name == "urteile":
            (ziel / "urteile_lauf.json").write_text(json.dumps({"faelle": [
                {"datei": f["datei"], "ist_gesamt": f.get("ist_gesamt"), "ist_regeln": f.get("ist_regeln")}
                for f in d["faelle"]]}, ensure_ascii=False))
(ziel / "kennzahlen.json").write_text(json.dumps(k, ensure_ascii=False, indent=1))
# Texte der Urteilsfälle in einer Datei, damit das Deployment klein bleibt
import csv
tu = ziel.parent / "testset_urteile"
if (tu / "urteile.csv").exists():
    with (tu / "urteile.csv").open(encoding="utf-8-sig") as fh:
        texte = {z["Datei"]: (tu / z["Datei"]).read_text(encoding="utf-8").strip() for z in csv.DictReader(fh, delimiter=";")}
    (tu / "texte.json").write_text(json.dumps(texte, ensure_ascii=False), encoding="utf-8")
print("Kennzahlen:", ", ".join(k))
PY
echo "engine/ aktualisiert aus $QUELLE"
ls "$ZIEL/normtexte/amtlich" >/dev/null 2>&1 && echo "Amtliche Normtexte: $(find "$ZIEL/normtexte/amtlich" -name '*.txt' | wc -l | tr -d ' ') Dateien" || echo "Hinweis: keine amtlichen Normtexte, Live-Prüfung zitiert dann nicht."
