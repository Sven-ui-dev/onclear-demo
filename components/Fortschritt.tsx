"use client";
import { useEffect, useState } from "react";

const SCHRITTE = [
  "Extraktor liest das Werbemittel …",
  "Regeln im Code prüfen Pflichtangaben …",
  "Rechercheur ordnet Vorschriften zu …",
  "Gutachter bewerten die Aussagen …",
  "Red-Team sucht Gegenargumente …",
  "Zitate werden mit dem Gesetzestext abgeglichen …",
];

/** Zeigt die Rollen nacheinander an. Rein zur Orientierung, nicht der echte Fortschritt. */
export default function Fortschritt() {
  const [i, setI] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setI((x) => Math.min(x + 1, SCHRITTE.length - 1)), 5000);
    return () => clearInterval(t);
  }, []);
  return <p className="lade" style={{ marginTop: 14 }}>{SCHRITTE[i]}</p>;
}
