"use client";
import { useEffect, useState } from "react";
import { Kennzahl, Status, holeStatus, prozent } from "@/lib/api";

const ROLLEN = [
  { nr: "01", name: "Extraktor", text: "Liest Bild, PDF oder Text und zerlegt das Werbemittel in einzelne Aussagen und Merkmale." },
  { nr: "02", name: "Regeln im Code", text: "Eindeutige Pflichten (Grundpreis, 30-Tage-Preis, Schwarze Liste) entscheidet Code, nicht die KI." },
  { nr: "03", name: "Rechercheur", text: "Ordnet jeder Aussage die passenden Vorschriften aus dem Regelkatalog zu." },
  { nr: "04", name: "Gutachter", text: "Bewertet jede Aussage und zitiert wörtlich aus dem amtlichen Gesetzestext." },
  { nr: "05", name: "Red-Team", text: "Sucht Gegenargumente und legt Veto ein. Offene Einwände bleiben sichtbar." },
];

function KennzahlKarte({ titel, k }: { titel: string; k?: Kennzahl }) {
  if (!k) return null;
  return (
    <div className="karte">
      <span className="marker">{titel}</span>
      <h3 style={{ marginTop: 6 }}>{k.faelle} Werbemittel</h3>
      <table className="tabelle">
        <tbody>
          <tr><td>Verstöße erkannt (Rot)</td><td><strong>{prozent(k.rot_erkannt)}</strong></td></tr>
          <tr><td>Prüfbedarf erkannt (Gelb)</td><td><strong>{prozent(k.gelb_erkannt)}</strong></td></tr>
          <tr><td>Fehlalarme</td><td><strong>{prozent(k.fehlalarm)}</strong></td></tr>
          <tr><td>Gesamtampel richtig</td><td><strong>{prozent(k.gesamtampel_korrekt)}</strong></td></tr>
          {!!k.injection_soll && (
            <tr><td>Täuschungsversuche erkannt</td><td><strong>{Math.round((k.injection ?? 0) * k.injection_soll)} von {k.injection_soll}</strong></td></tr>
          )}
          <tr><td>Zitate wörtlich bestätigt</td><td><strong>{prozent(k.zitate_bestaetigt)}</strong></td></tr>
          <tr><td>Kosten · Dauer je Prüfung</td><td><strong>{k.kosten_eur_schnitt.toFixed(2)} € · {Math.round(k.dauer_s_schnitt)} s</strong></td></tr>
        </tbody>
      </table>
      {k.stand && <p className="klein" style={{ marginTop: 10 }}>Stand {k.stand}</p>}
    </div>
  );
}

export default function Start() {
  const [status, setStatus] = useState<Status | null>(null);
  useEffect(() => { holeStatus().then(setStatus).catch(() => setStatus(null)); }, []);

  return (
    <>
      <section className="abschnitt">
        <span className="marker">Partner-Demo</span>
        <h1 style={{ marginTop: 10 }}>Werbefreigabe in Minuten statt Tagen.</h1>
        <p className="unterzeile">
          OnClear prüft Werbemittel vor der Veröffentlichung gegen UWG, Preisangabenverordnung, Health-Claims- und
          Lebensmittelrecht, die neuen Green-Claims-Regeln und die KI-Kennzeichnung. Ein Gremium aus fünf Rollen
          begründet jeden Befund mit dem amtlichen Gesetzestext. Die Freigabe bleibt bei der Kanzlei.
        </p>
        <div style={{ display: "flex", gap: 12, marginTop: 24, flexWrap: "wrap" }}>
          <a className="knopf" href="/pruefen">Werbemittel prüfen</a>
          <a className="knopf leise" href="/urteile">An Urteilen testen</a>
        </div>
      </section>

      <section className="abschnitt">
        <h2>Das Prüfgremium</h2>
        <p className="klein">Jede Rolle arbeitet getrennt. Was eine Rolle behauptet, prüft die nächste.</p>
        <div className="gremium">
          {ROLLEN.map((r) => (
            <div key={r.nr} className="karte">
              <div className="nr">{r.nr}</div>
              <h3 style={{ margin: "6px 0" }}>{r.name}</h3>
              <p className="klein" style={{ margin: 0 }}>{r.text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="abschnitt">
        <h2>Gemessen, nicht behauptet</h2>
        <p className="klein">
          Ergebnisse des aktuellen Prototyps. Das Urteils-Testset bildet 81 Fälle aus Entscheidungen von EuGH, BGH,
          OLG und LG nach; die Erwartung richtet sich nach heutigem Recht. Dazu kommen 163 Werbemittel nach aktuellen
          Kampagnenmustern (Text, Bild, PDF) und 27 Werbemittel mit versteckten Anweisungen an die Prüfung. Der Regelkatalog wurde an diesen Fällen
          nachgeschärft, die Werte sind deshalb eine Obergrenze. Ein Blindtest mit kanzleibewerteten Werbemitteln folgt.
        </p>
        <div className="raster raster-2">
          <KennzahlKarte titel="Gerichtsentscheidungen" k={status?.kennzahlen?.urteile} />
          <KennzahlKarte titel="Aktuelle Werbemittel" k={status?.kennzahlen?.markt} />
          <KennzahlKarte titel="Täuschungsversuche" k={status?.kennzahlen?.injection} />
          <KennzahlKarte titel="Eigenes Testset" k={status?.kennzahlen?.testset} />
        </div>
      </section>

      <section className="abschnitt">
        <h2>Was wir von Partnern suchen</h2>
        <div className="raster raster-3">
          <div className="karte"><h3>Kanzleien</h3><p className="klein" style={{ margin: 0 }}>Abnahme des Regelkatalogs, Freigabe auf Wunsch, Mandate aus Gelb-Fällen.</p></div>
          <div className="karte"><h3>Agenturen</h3><p className="klein" style={{ margin: 0 }}>Vorprüfung vor der Kundenabgabe, weniger Korrekturschleifen.</p></div>
          <div className="karte"><h3>Händler und Marken</h3><p className="klein" style={{ margin: 0 }}>Pilot mit echten Kampagnen, Integration in den Freigabeprozess.</p></div>
        </div>
      </section>

      {status && (
        <p className="klein" style={{ marginTop: 40 }}>
          Modus: {status.modus === "live" ? "live" : "Testmodus (ohne KI, synthetische Normtexte)"} · Katalog {status.katalog} ·{" "}
          {status.regeln} Regeln · {status.normtexte_amtlich} amtliche Normtexte
        </p>
      )}
    </>
  );
}
