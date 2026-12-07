"use client";
import { AMPEL_TEXT, Ampel, Befund, Pruefantwort } from "@/lib/api";

function AmpelMarke({ a }: { a: Ampel }) {
  return <span className={`ampel ${a}`}>{a === "gruen" ? "grün" : a}</span>;
}

function herunterladen(name: string, inhalt: string, typ: string) {
  const url = URL.createObjectURL(new Blob([inhalt], { type: typ }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

const QUELLE: Record<string, string> = {
  harte_regel: "Regel im Code",
  gremium: "Gutachter mit Red-Team",
  red_team: "Red-Team",
  liste: "Abgleich Health-Claims-Liste",
  extraktor: "Extraktor",
};

function BefundKarte({ b, aussage }: { b: Befund; aussage?: string }) {
  return (
    <div className={`befund ${b.ampel}`}>
      <div className="kopfzeile">
        <AmpelMarke a={b.ampel} />
        <strong>{b.fundstelle}</strong>
        <span className="regel">{b.regel_id}</span>
        <span className="klein">· {QUELLE[b.quelle] || b.quelle}</span>
      </div>
      {aussage && <div className="klein">Aussage: „{aussage}“</div>}
      <p style={{ margin: "6px 0" }}>{b.begruendung}</p>
      {b.zitat && <div className="zitat">„{b.zitat}“</div>}
      {b.offener_einwand && <div className="hinweis">Offener Einwand des Red-Teams: {b.offener_einwand}</div>}
      {b.umformulierung && <div className="vorschlag"><strong>Vorschlag:</strong> {b.umformulierung}</div>}
    </div>
  );
}

export default function Ergebnis({ antwort }: { antwort: Pruefantwort }) {
  const e = antwort.ergebnis;
  const texte = Object.fromEntries(e.aussagen.map((a) => [a.id, a.text]));
  const reihenfolge: Record<Ampel, number> = { rot: 0, gelb: 1, gruen: 2 };
  const befunde = [...e.befunde].sort((x, y) => reihenfolge[x.ampel] - reihenfolge[y.ampel]);
  return (
    <div className="raster" style={{ marginTop: 24 }}>
      <div className={`urteil ${e.ampel_gesamt}`}>
        <div className="punkt" />
        <div>
          <strong>{AMPEL_TEXT[e.ampel_gesamt]}</strong>
          <span className="klein">
            {e.befunde.length} Befund{e.befunde.length === 1 ? "" : "e"} · {e.aussagen.length} Aussagen geprüft ·{" "}
            {antwort.dauer_s.toFixed(0)} s · {e.kosten_eur.toFixed(2)} € · {e.modus === "test" ? "Testmodus" : "live"}
          </span>
        </div>
      </div>

      {e.status !== "abgeschlossen" && (
        <div className="hinweis">Status: {e.status}{e.status_grund ? ` – ${e.status_grund}` : ""}</div>
      )}
      {e.auffaelligkeiten?.length > 0 && (
        <div className="hinweis">
          Auffälligkeiten im Werbemittel: {e.auffaelligkeiten.map((a) => a.beschreibung).join(" · ")}
        </div>
      )}

      <div className="karte">
        <h3>Befunde</h3>
        {befunde.length === 0 && <p className="klein">Keine Regel aus dem Katalog hat angeschlagen.</p>}
        {befunde.map((b, i) => (
          <BefundKarte key={i} b={b} aussage={texte[b.aussage_id]} />
        ))}
      </div>

      <div className="karte">
        <h3>Erkannte Aussagen</h3>
        <table className="tabelle">
          <tbody>
            {e.aussagen.map((a) => (
              <tr key={a.id}>
                <td style={{ width: 90 }}><AmpelMarke a={e.ampel_je_aussage[a.id] || "gruen"} /></td>
                <td>{a.text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="karte">
        <h3>Nachweise</h3>
        <p className="klein">
          Jeder Schritt des Gremiums ist im Protokoll festgehalten und über eine Hash-Kette gegen nachträgliche
          Änderung gesichert. Auf dem Server wird nach der Prüfung nichts gespeichert.
        </p>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <button className="knopf leise kompakt" onClick={() => herunterladen(`onclear-bericht-${e.pruef_id}.html`, antwort.bericht_html, "text/html")}>Bericht (HTML)</button>
          <button className="knopf leise kompakt" onClick={() => herunterladen(`onclear-protokoll-${e.pruef_id}.jsonl`, antwort.protokoll_jsonl, "application/jsonl")}>Protokoll (JSONL)</button>
          <button className="knopf leise kompakt" onClick={() => herunterladen(`onclear-ergebnis-${e.pruef_id}.json`, JSON.stringify(e, null, 1), "application/json")}>Ergebnis (JSON)</button>
        </div>
        <ul className="klein" style={{ marginTop: 14 }}>
          {e.hinweise.map((h, i) => <li key={i}>{h}</li>)}
        </ul>
      </div>
    </div>
  );
}

export { AmpelMarke };
