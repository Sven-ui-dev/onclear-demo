"use client";
import { useEffect, useState } from "react";
import { gespeicherterCode, pruefeZugang, speichereCode } from "@/lib/api";

type Info = { partner: string; rest_heute: number; limit: number };

/** Einladungscode abfragen; Kinder werden erst nach gültigem Code gezeigt. */
export default function Zugang({ children }: { children: (code: string, setRest: (n: number) => void) => React.ReactNode }) {
  const [code, setCode] = useState("");
  const [eingabe, setEingabe] = useState("");
  const [info, setInfo] = useState<Info | null>(null);
  const [fehler, setFehler] = useState("");
  const [laedt, setLaedt] = useState(true);

  async function anmelden(c: string) {
    setFehler("");
    setLaedt(true);
    try {
      const i = await pruefeZugang(c);
      setInfo(i);
      setCode(c);
      speichereCode(c);
    } catch (e) {
      setFehler((e as Error).message);
      speichereCode("");
    } finally {
      setLaedt(false);
    }
  }

  useEffect(() => {
    const c = gespeicherterCode();
    if (c) anmelden(c);
    else setLaedt(false);
  }, []);

  if (code && info) {
    return (
      <>
        <p className="klein">
          Angemeldet als <strong>{info.partner}</strong> · heute noch {info.rest_heute} von {info.limit} Prüfungen ·{" "}
          <a href="#" onClick={(e) => { e.preventDefault(); speichereCode(""); setCode(""); setInfo(null); }}>
            abmelden
          </a>
        </p>
        {children(code, (n) => setInfo({ ...info, rest_heute: n }))}
      </>
    );
  }

  return (
    <div className="karte" style={{ maxWidth: 460 }}>
      <h3>Einladungscode</h3>
      <p className="klein">Die Demo ist für eingeladene Partner. Den Code haben Sie per E-Mail erhalten.</p>
      <form onSubmit={(e) => { e.preventDefault(); anmelden(eingabe.trim()); }}>
        <input type="password" value={eingabe} onChange={(e) => setEingabe(e.target.value)} placeholder="Code" autoComplete="off" />
        <div style={{ marginTop: 12 }}>
          <button className="knopf" disabled={laedt || !eingabe.trim()}>{laedt ? "Prüfe …" : "Weiter"}</button>
        </div>
      </form>
      {fehler && <p className="fehler" style={{ marginTop: 12 }}>{fehler}</p>}
    </div>
  );
}
