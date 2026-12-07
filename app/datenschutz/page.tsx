// ENTWURF: vor dem Teilen der Demo prüfen lassen (insbesondere Drittlandübermittlung und Auftragsverarbeitung).
export default function Datenschutz() {
  return (
    <section className="abschnitt" style={{ maxWidth: 720 }}>
      <h1>Datenschutz</h1>
      <h3>Verantwortlich</h3>
      <p>Tocay Operations UG (haftungsbeschränkt), Anschrift siehe Impressum, [E-Mail-Adresse].</p>

      <h3>Was verarbeitet wird</h3>
      <p>
        Für eine Prüfung verarbeiten wir das von Ihnen eingegebene oder hochgeladene Werbemittel. Es wird zur Analyse
        an den KI-Anbieter Anthropic PBC (USA) übermittelt [Rechtsgrundlage der Drittlandübermittlung ergänzen].
        Nach Abschluss der Prüfung löschen wir Eingabe, Bericht und Protokoll auf dem Server; Bericht und Protokoll
        erhalten nur Sie als Download.
      </p>
      <p>
        Bitte laden Sie keine Unterlagen mit personenbezogenen Daten Dritter und keine unveröffentlichten Kampagnen
        Dritter ohne deren Zustimmung hoch.
      </p>

      <h3>Zugang und Zähler</h3>
      <p>
        Ihr Einladungscode wird nur im Sitzungsspeicher Ihres Browsers abgelegt und beim Schließen des Tabs gelöscht.
        Für das Tageslimit zählen wir die Anzahl der Prüfungen je Code [ggf. bei Upstash, Region ergänzen]. Wir setzen
        keine Cookies und keine Analysewerkzeuge ein.
      </p>

      <h3>Hosting</h3>
      <p>
        Die Seite wird bei Vercel Inc. betrieben; die Prüffunktion läuft in der Region Frankfurt (fra1)
        [Auftragsverarbeitungsvertrag und Drittlandbezug ergänzen]. Beim Aufruf fallen technisch notwendige
        Verbindungsdaten (IP-Adresse, Zeitpunkt) an.
      </p>

      <h3>Ihre Rechte</h3>
      <p>
        Sie haben das Recht auf Auskunft, Berichtigung, Löschung, Einschränkung der Verarbeitung, Widerspruch und
        Datenübertragbarkeit sowie auf Beschwerde bei einer Aufsichtsbehörde.
      </p>
    </section>
  );
}
