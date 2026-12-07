"use client";
import { useRef, useState } from "react";
import Zugang from "@/components/Zugang";
import Ergebnis from "@/components/Ergebnis";
import { Pruefantwort, pruefe } from "@/lib/api";
import Fortschritt from "@/components/Fortschritt";

const BEISPIEL = `Bio-Müsli Knusper Beere 500 g
Jetzt nur 3,99 € statt 5,49 € (−27 %)
Klimaneutral hergestellt
Stärkt Ihr Immunsystem
Testsieger!`;

const MAX = 4 * 1024 * 1024;

function Formular({ code, setRest }: { code: string; setRest: (n: number) => void }) {
  const [art, setArt] = useState<"text" | "datei">("text");
  const [text, setText] = useState("");
  const [datei, setDatei] = useState<File | null>(null);
  const [zusatz, setZusatz] = useState("");
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState("");
  const [antwort, setAntwort] = useState<Pruefantwort | null>(null);
  const ergebnisRef = useRef<HTMLDivElement>(null);

  async function los() {
    setFehler("");
    setAntwort(null);
    const fd = new FormData();
    if (art === "text") {
      if (!text.trim()) return setFehler("Bitte Text eingeben.");
      fd.append("text", text);
    } else {
      if (!datei) return setFehler("Bitte eine Datei wählen.");
      if (datei.size > MAX) return setFehler("Die Datei ist größer als 4 MB.");
      fd.append("datei", datei);
      if (zusatz.trim()) fd.append("zusatz", zusatz);
    }
    setLaeuft(true);
    try {
      const a = await pruefe(code, fd);
      setAntwort(a);
      setRest(a.rest_heute);
      setTimeout(() => ergebnisRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
    } catch (e) {
      setFehler((e as Error).message);
    } finally {
      setLaeuft(false);
    }
  }

  return (
    <>
      <div className="karte">
        <div className="reiter">
          <button className={art === "text" ? "aktiv" : ""} onClick={() => setArt("text")}>Text</button>
          <button className={art === "datei" ? "aktiv" : ""} onClick={() => setArt("datei")}>Bild oder PDF</button>
        </div>
        {art === "text" ? (
          <>
            <label htmlFor="text">Werbetext, Produktseite oder Anzeige</label>
            <textarea id="text" value={text} onChange={(e) => setText(e.target.value)} placeholder="Text einfügen …" />
            <button className="knopf leise kompakt" style={{ marginTop: 8 }} onClick={() => setText(BEISPIEL)}>Beispiel einsetzen</button>
          </>
        ) : (
          <>
            <label htmlFor="datei">PNG, JPG, WEBP, GIF oder PDF, höchstens 4 MB</label>
            <input id="datei" type="file" accept=".png,.jpg,.jpeg,.webp,.gif,.pdf,.html,.htm,.txt"
              onChange={(e) => setDatei(e.target.files?.[0] || null)} />
            <label htmlFor="zusatz" style={{ marginTop: 14 }}>Zusatzinformation (optional), z. B. Kleingedrucktes oder Kanal</label>
            <input id="zusatz" type="text" value={zusatz} onChange={(e) => setZusatz(e.target.value)} />
          </>
        )}
        <p className="klein" style={{ marginTop: 14 }}>
          Bitte nur eigene oder bereits veröffentlichte Werbemittel hochladen. Inhalte werden zur Prüfung an den
          KI-Anbieter übermittelt und danach nicht gespeichert.
        </p>
        <button className="knopf" onClick={los} disabled={laeuft}>{laeuft ? "Gremium prüft …" : "Prüfen"}</button>
        {laeuft && <Fortschritt />}
        {fehler && <p className="fehler" style={{ marginTop: 14 }}>{fehler}</p>}
      </div>
      <div ref={ergebnisRef}>{antwort && <Ergebnis antwort={antwort} />}</div>
    </>
  );
}

export default function Pruefen() {
  return (
    <section className="abschnitt">
      <h1>Werbemittel prüfen</h1>
      <p className="unterzeile">Text, Screenshot oder PDF. Die Prüfung dauert meist 20 bis 40 Sekunden.</p>
      <Zugang>{(code, setRest) => <Formular code={code} setRest={setRest} />}</Zugang>
    </section>
  );
}
