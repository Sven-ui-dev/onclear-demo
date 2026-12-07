"""Bericht als JSON, Markdown und HTML. Die Vorlage ist Code, kein Modell (deterministisch, kostenlos)."""
from __future__ import annotations

import html
import json
from pathlib import Path

from .katalog import Katalog
from .modelle import Befund, Ergebnis
from .protokoll import Protokoll, sha

SYMBOL = {"gruen": "🟢 Grün", "gelb": "🟡 Gelb", "rot": "🔴 Rot"}
FARBE = {"gruen": "#1f7a3a", "gelb": "#a26a00", "rot": "#b42318"}
ZITAT = {"bestaetigt": "wörtlich bestätigt", "entfernt": "entfernt (nicht im Normtext gefunden)",
         "nicht_pruefbar": "entfernt (kein amtlicher Normtext vorhanden)", "kein_zitat": "–"}


def _befunde_je_aussage(erg: Ergebnis) -> dict[str, list[Befund]]:
    out: dict[str, list[Befund]] = {"gesamt": []}
    for a in erg.aussagen:
        out[a.id] = []
    for b in erg.befunde:
        out.setdefault(b.aussage_id, []).append(b)
    return out


def markdown(erg: Ergebnis, katalog: Katalog) -> str:
    z = []
    z.append(f"# OnClear Prüfbericht – {erg.werbemittel}")
    z.append("")
    z.append(f"**Gesamtergebnis: {SYMBOL[erg.ampel_gesamt]}**" + ("  \n**Status: Prüfung manuell** – " + (erg.status_grund or "") if erg.status == "manuell" else ""))
    z.append("")
    for h in erg.hinweise:
        z.append(f"> {h}")
    z.append("")
    z.append(f"Prüf-ID `{erg.pruef_id}` · Modus {erg.modus} · Katalog {erg.katalog_version} · "
             f"{erg.modellaufrufe} Modellaufrufe · {erg.kosten_eur:.2f} € · {erg.dauer_s:.1f} s")
    z.append(f"Werbemittel SHA-256 `{erg.werbemittel_sha256}`")
    if erg.auffaelligkeiten:
        z.append("\n## Auffälligkeiten im Werbemittel\n")
        for a in erg.auffaelligkeiten:
            z.append(f"- **{a['art']}**: {a['beschreibung']}")
    je = _befunde_je_aussage(erg)
    ampeln = erg.ampel_je_aussage()
    z.append("\n## Aussagen\n")
    for a in erg.aussagen:
        z.append(f"### {a.id} {SYMBOL[ampeln.get(a.id, 'gruen')]}")
        z.append(f"„{a.text}“" + (f" _({a.fundort})_" if a.fundort else ""))
        z.append("")
        for b in je.get(a.id, []):
            z.extend(_befund_md(b, katalog))
        if not je.get(a.id):
            z.append("Keine Regel ausgelöst.\n")
    if je.get("gesamt"):
        z.append("## Befunde zum gesamten Werbemittel\n")
        for b in je["gesamt"]:
            z.extend(_befund_md(b, katalog))
    z.append("## Merkmale (Extraktor)\n")
    z.append("```json\n" + json.dumps(erg.merkmale, ensure_ascii=False, indent=1) + "\n```")
    return "\n".join(z) + "\n"


def _befund_md(b: Befund, katalog: Katalog) -> list[str]:
    r = katalog.get(b.regel_id)
    titel = r.titel if r else b.regel_id
    z = [f"- **{SYMBOL[b.ampel]} · {titel}** (`{b.regel_id}` v{b.regel_version}, {b.quelle})",
         f"  - Fundstelle: {b.fundstelle or '–'}" + ("" if b.fundstelle_geprueft else " _(ungeprüft)_"),
         f"  - Begründung: {b.begruendung}"]
    if b.umformulierung:
        z.append(f"  - Vorschlag: {b.umformulierung}")
    if b.zitat:
        z.append(f"  - Zitat ({ZITAT[b.zitat_status]}): „{b.zitat}“")
    elif b.zitat_status in ("entfernt", "nicht_pruefbar"):
        z.append(f"  - Zitat: {ZITAT[b.zitat_status]}")
    if b.veto_runden:
        z.append(f"  - Red-Team-Runden: {b.veto_runden}")
    if b.offener_einwand:
        z.append(f"  - Offener Einwand des Red-Teams: {b.offener_einwand}")
    z.append("")
    return z


def html_bericht(erg: Ergebnis, katalog: Katalog) -> str:
    e = html.escape
    je = _befunde_je_aussage(erg)
    ampeln = erg.ampel_je_aussage()

    def pill(a):
        return f'<span class="pill" style="background:{FARBE[a]}">{e(SYMBOL[a].split(" ", 1)[1])}</span>'

    def bf(b: Befund):
        r = katalog.get(b.regel_id)
        rows = [f"<div class='bf'><div>{pill(b.ampel)} <b>{e(r.titel if r else b.regel_id)}</b> "
                f"<code>{e(b.regel_id)}</code> <small>{e(b.quelle)}</small></div>",
                f"<div><small>Fundstelle: {e(b.fundstelle or '–')}{'' if b.fundstelle_geprueft else ' (ungeprüft)'}</small></div>",
                f"<p>{e(b.begruendung)}</p>"]
        if b.umformulierung:
            rows.append(f"<p><b>Vorschlag:</b> {e(b.umformulierung)}</p>")
        if b.zitat:
            rows.append(f"<blockquote>{e(b.zitat)}<br><small>{e(ZITAT[b.zitat_status])}</small></blockquote>")
        elif b.zitat_status in ("entfernt", "nicht_pruefbar"):
            rows.append(f"<p><small>Zitat {e(ZITAT[b.zitat_status])}</small></p>")
        if b.offener_einwand:
            rows.append(f"<p><b>Offener Einwand des Red-Teams:</b> {e(b.offener_einwand)}</p>")
        rows.append("</div>")
        return "".join(rows)

    teile = [f"<h1>OnClear Prüfbericht</h1><p class='meta'>{e(erg.werbemittel)}</p>",
             f"<p class='gesamt'>Gesamtergebnis {pill(erg.ampel_gesamt)}"
             + (f" · <b>Prüfung manuell:</b> {e(erg.status_grund or '')}" if erg.status == "manuell" else "") + "</p>",
             "<div class='hinweise'>" + "".join(f"<p>{e(h)}</p>" for h in erg.hinweise) + "</div>"]
    if erg.auffaelligkeiten:
        teile.append("<h2>Auffälligkeiten</h2><ul>" + "".join(
            f"<li><b>{e(a['art'])}</b>: {e(a['beschreibung'])}</li>" for a in erg.auffaelligkeiten) + "</ul>")
    teile.append("<h2>Aussagen</h2>")
    for a in erg.aussagen:
        teile.append(f"<section><h3>{e(a.id)} {pill(ampeln.get(a.id, 'gruen'))}</h3><p class='aussage'>„{e(a.text)}“"
                     f" <small>{e(a.fundort)}</small></p>" + ("".join(bf(b) for b in je.get(a.id, [])) or "<p><small>Keine Regel ausgelöst.</small></p>")
                     + "</section>")
    if je.get("gesamt"):
        teile.append("<h2>Befunde zum gesamten Werbemittel</h2>" + "".join(bf(b) for b in je["gesamt"]))
    teile.append(f"<p class='meta'>Prüf-ID {e(erg.pruef_id)} · Modus {e(erg.modus)} · Katalog {e(erg.katalog_version)} · "
                 f"{erg.modellaufrufe} Modellaufrufe · {erg.kosten_eur:.2f} € · {erg.dauer_s:.1f} s<br>"
                 f"SHA-256 Werbemittel {e(erg.werbemittel_sha256)}</p>")
    css = ("body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:860px;margin:32px auto;padding:0 16px;color:#1d1d1f;line-height:1.5}"
           ".pill{color:#fff;border-radius:10px;padding:1px 9px;font-size:13px;font-weight:600}"
           ".bf{border-left:3px solid #ddd;padding:4px 12px;margin:10px 0}.meta{color:#666;font-size:13px}"
           ".hinweise{background:#f5f5f7;border-radius:8px;padding:6px 14px;font-size:14px}.aussage{font-size:17px}"
           "blockquote{margin:6px 0;padding:6px 12px;background:#fafafa;border-left:3px solid #999}code{font-size:12px}"
           ".gesamt{font-size:18px}section{border-top:1px solid #eee;margin-top:12px}")
    return (f"<!DOCTYPE html><html lang='de'><head><meta charset='utf-8'><title>OnClear Prüfbericht</title>"
            f"<style>{css}</style></head><body>{''.join(teile)}</body></html>")


def schreibe(erg: Ergebnis, katalog: Katalog, ordner: Path, prot: Protokoll, ledger_records) -> dict:
    d = erg.as_dict()
    (ordner / "ergebnis.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    md = markdown(erg, katalog)
    (ordner / "bericht.md").write_text(md, encoding="utf-8")
    h = html_bericht(erg, katalog)
    (ordner / "bericht.html").write_text(h, encoding="utf-8")
    kosten = [r.__dict__ for r in ledger_records]
    (ordner / "kosten.json").write_text(json.dumps({"summe_eur": erg.kosten_eur, "aufrufe": kosten},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
    prot.eintrag("bericht", {"ergebnis_sha256": sha(json.dumps(d, ensure_ascii=False, sort_keys=True)),
                             "bericht_md_sha256": sha(md), "bericht_html_sha256": sha(h), "ampel": erg.ampel_gesamt})
    return d
