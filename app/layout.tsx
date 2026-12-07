import type { Metadata } from "next";
import "./globals.css";
import Navigation from "@/components/Navigation";

export const metadata: Metadata = {
  title: "OnClear – Werbefreigabe in Minuten",
  description: "KI-Prüfgremium für Werbemittel: UWG, PAngV, Health Claims, Green Claims und KI-Kennzeichnung.",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="de">
      <body>
        <header className="kopf">
          <div className="rahmen">
            <a href="/" className="marke">
              On<span>Clear</span>
            </a>
            <Navigation />
          </div>
        </header>
        <main className="rahmen">{children}</main>
        <footer className="fuss">
          <div className="rahmen">
            <span>OnClear Partner-Demo · Vorprüfung, keine Rechtsberatung</span>
            <nav>
              <a href="/impressum">Impressum</a>
              <a href="/datenschutz">Datenschutz</a>
            </nav>
          </div>
        </footer>
      </body>
    </html>
  );
}
