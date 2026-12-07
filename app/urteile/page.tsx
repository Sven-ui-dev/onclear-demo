"use client";
import { useEffect, useMemo, useState } from "react";
import Zugang from "@/components/Zugang";
import Ergebnis, { AmpelMarke } from "@/components/Ergebnis";
import Fortschritt from "@/components/Fortschritt";
import { Beispiel, Pruefantwort, holeBeispiele, pruefe } from "@/lib/api";

const BEREICHE: Record<string, string> = {
  umwelt: "Umwelt",
  testwerbung: "Testwerbung",
  spitzenstellung: "Spitzenstellung",
  preisangaben: "Preisangaben",
  gesundheit: "Gesundheit",
};

function Fall({ b, code, setRest }: { b: Beispiel; code: string; setRest: (n: number) => void }) {
  const [offen, setOffen] = useState(false);
  const [laeuft, setLaeuft] = useState(false);
  const [antwort, setAntwort] = useState<Pruefantwort | null>(null);
  const [fehler, setFehler] = useState("");

  async function live() {
    setFehler("");
    setLaeuft(true);
    const fd = new FormData();
    fd.append("beispiel", b.id);
    try {
      const a = await pruefe(code, fd);
      setAntwort(a);
      setRest(a.rest_heute);
    } catch (e) {
      setFehler((e as Error).message);
    } finally {
      setLaeuft(false);
    }
  }

  const ist = antwort?.ergebnis.ampel_gesamt ?? b.letzter_lauf?.ampel;
  return (
    <tr>
      <td colSpan={4} style={{ padding: 0 }}>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 120px 120px 90px", gap: 8, padding: "12px 8px", cursor: "pointer" }}
          onClick={() => setOffen(!offen)}>
          <div>
            <strong>{b.gericht}</strong> <span className="klein">· {b.datum} · {b.aktenzeichen}</span>
            <div className="klein">{b.ergebnis_gericht}</div>
          </div>
          <div><AmpelMarke a={b.erwartung} /></div>
          <div>{ist ? <AmpelMarke a={ist} /> : <span className="klein">–</span>}</div>
          <div className="klein">{offen ? "schließen" : "ansehen"}</div>
        </div>
        {offen && (
          <div style={{ padding: "0 8px 18px" }}>
            <div className="werbemittel">{b.text}</div>
            {b.anmerkung && <p className="klein">{b.anmerkung}</p>}
            <p className="klein">
              Erwartete Regeln: {b.erwartete_regeln || "keine"} · <a href={b.quelle} target="_blank" rel="noreferrer">Quelle</a>
            </p>
            <button className="knopf kompakt" onClick={live} disabled={laeuft}>{laeuft ? "Gremium prüft …" : "Jetzt live prüfen"}</button>
            {laeuft && <Fortschritt />}
            {fehler && <p className="fehler" style={{ marginTop: 10 }}>{fehler}</p>}
            {antwort && <Ergebnis antwort={antwort} />}
          </div>
        )}
      </td>
    </tr>
  );
}

function Liste({ code, setRest }: { code: string; setRest: (n: number) => void }) {
  const [alle, setAlle] = useState<Beispiel[]>([]);
  const [filter, setFilter] = useState("");
  const [fehler, setFehler] = useState("");
  useEffect(() => { holeBeispiele().then(setAlle).catch((e) => setFehler(e.message)); }, []);
  const sichtbar = useMemo(() => alle.filter((b) => !filter || b.bereich === filter), [alle, filter]);
  const treffer = alle.filter((b) => b.letzter_lauf && b.letzter_lauf.ampel === b.erwartung).length;
  const mitLauf = alle.filter((b) => b.letzter_lauf).length;

  return (
    <>
      {mitLauf > 0 && (
        <p className="klein">Letzter vollständiger Lauf: {treffer} von {mitLauf} Fällen mit der erwarteten Ampel.</p>
      )}
      <div className="filter">
        <button className={!filter ? "aktiv" : ""} onClick={() => setFilter("")}>Alle ({alle.length})</button>
        {Object.entries(BEREICHE).map(([k, v]) => (
          <button key={k} className={filter === k ? "aktiv" : ""} onClick={() => setFilter(k)}>
            {v} ({alle.filter((b) => b.bereich === k).length})
          </button>
        ))}
      </div>
      {fehler && <p className="fehler">{fehler}</p>}
      <div className="karte" style={{ padding: 0 }}>
        <table className="tabelle">
          <thead>
            <tr>
              <th style={{ paddingLeft: 8 }}>Entscheidung</th>
              <th style={{ width: 120 }}>Erwartung</th>
              <th style={{ width: 120 }}>OnClear</th>
              <th style={{ width: 90 }} />
            </tr>
          </thead>
          <tbody>
            {sichtbar.map((b) => <Fall key={b.id} b={b} code={code} setRest={setRest} />)}
          </tbody>
        </table>
      </div>
    </>
  );
}

export default function Urteile() {
  return (
    <section className="abschnitt">
      <h1>An Urteilen testen</h1>
      <p className="unterzeile">
        81 Werbemittel, nachgebildet aus Entscheidungen von EuGH, BGH, OLG und LG. „Erwartung“ ist, was nach heutigem
        Recht allein aus dem Werbemittel zu melden ist; „OnClear“ das Ergebnis des letzten Laufs oder Ihrer Live-Prüfung.
      </p>
      <Zugang>{(code, setRest) => <Liste code={code} setRest={setRest} />}</Zugang>
    </section>
  );
}
