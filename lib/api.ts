export type Ampel = "rot" | "gelb" | "gruen";

export type Befund = {
  aussage_id: string;
  regel_id: string;
  quelle: string;
  ampel: Ampel;
  begruendung: string;
  umformulierung?: string | null;
  zitat?: string | null;
  zitat_status?: string;
  offener_einwand?: string | null;
  fundstelle: string;
  fundstelle_geprueft: boolean;
};

export type Ergebnis = {
  pruef_id: string;
  modus: "test" | "live";
  werbemittel: string;
  katalog_version: string;
  aussagen: { id: string; text: string; fundort?: string }[];
  befunde: Befund[];
  status: string;
  status_grund?: string | null;
  ampel_gesamt: Ampel;
  ampel_je_aussage: Record<string, Ampel>;
  kosten_eur: number;
  modellaufrufe: number;
  hinweise: string[];
  auffaelligkeiten: { art: string; beschreibung: string }[];
};

export type Pruefantwort = {
  ergebnis: Ergebnis;
  bericht_html: string;
  protokoll_jsonl: string;
  dauer_s: number;
  rest_heute: number;
};

export type Kennzahl = {
  bezeichnung?: string;
  faelle: number;
  rot_erkannt: number;
  gelb_erkannt: number;
  fehlalarm: number;
  gesamtampel_korrekt: number;
  zitate_bestaetigt: number;
  kosten_eur_schnitt: number;
  dauer_s_schnitt: number;
  stand?: string;
  injection?: number | null;
  injection_soll?: number;
};

export type Status = {
  modus: "test" | "live";
  katalog: string;
  regeln: number;
  normtexte_amtlich: number;
  zugang: string;
  tageszaehler: string;
  kennzahlen: Record<string, Kennzahl>;
};

export type Beispiel = {
  id: string;
  datei: string;
  bereich: string;
  gericht: string;
  datum: string;
  aktenzeichen: string;
  ergebnis_gericht: string;
  erwartung: Ampel;
  erwartete_regeln: string;
  anmerkung: string;
  quelle: string;
  text: string;
  letzter_lauf: { ampel: Ampel; regeln: Record<string, Ampel> } | null;
};

const CODE_KEY = "onclear-code";

export function gespeicherterCode(): string {
  if (typeof window === "undefined") return "";
  try {
    return window.sessionStorage.getItem(CODE_KEY) || "";
  } catch {
    return "";
  }
}

export function speichereCode(code: string) {
  try {
    if (code) window.sessionStorage.setItem(CODE_KEY, code);
    else window.sessionStorage.removeItem(CODE_KEY);
  } catch {
    /* Speicher nicht verfügbar: Code gilt nur für diese Seite */
  }
}

async function fehlertext(r: Response): Promise<string> {
  try {
    const j = await r.json();
    return typeof j.detail === "string" ? j.detail : `Fehler ${r.status}`;
  } catch {
    return r.status === 504
      ? "Die Prüfung hat zu lange gedauert. Bitte erneut versuchen."
      : `Fehler ${r.status}`;
  }
}

export async function holeStatus(): Promise<Status> {
  const r = await fetch("/api/py/status", { cache: "no-store" });
  if (!r.ok) throw new Error(await fehlertext(r));
  return r.json();
}

export async function pruefeZugang(code: string): Promise<{ partner: string; rest_heute: number; limit: number }> {
  const r = await fetch("/api/py/zugang", { method: "POST", headers: { "x-onclear-code": code } });
  if (!r.ok) throw new Error(await fehlertext(r));
  return r.json();
}

export async function holeBeispiele(): Promise<Beispiel[]> {
  const r = await fetch("/api/py/beispiele", { cache: "no-store" });
  if (!r.ok) throw new Error(await fehlertext(r));
  return r.json();
}

export async function pruefe(code: string, daten: FormData): Promise<Pruefantwort> {
  const r = await fetch("/api/py/pruefen", { method: "POST", headers: { "x-onclear-code": code }, body: daten });
  if (!r.ok) throw new Error(await fehlertext(r));
  return r.json();
}

export function prozent(x: number | null | undefined): string {
  return x === null || x === undefined ? "–" : `${Math.round(x * 100)} %`;
}

export const AMPEL_TEXT: Record<Ampel, string> = {
  rot: "Nicht freigabefähig",
  gelb: "Prüfen oder Beleg anfordern",
  gruen: "Keine Beanstandung",
};
