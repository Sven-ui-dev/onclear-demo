// ENTWURF: Platzhalter in eckigen Klammern vor dem Teilen der Demo ausfüllen und prüfen lassen.
export default function Impressum() {
  return (
    <section className="abschnitt" style={{ maxWidth: 720 }}>
      <h1>Impressum</h1>
      <p>
        Tocay Operations UG (haftungsbeschränkt)
        <br />[Straße und Hausnummer]
        <br />[PLZ] Marbach am Neckar
      </p>
      <p>
        Vertreten durch den Geschäftsführer: [Name]
        <br />Registergericht: [Amtsgericht] · Registernummer: [HRB …]
        <br />Umsatzsteuer-ID: [DE …]
      </p>
      <p>
        Kontakt: [E-Mail-Adresse] · [Telefon]
      </p>
      <p className="klein">
        Diese Seite ist eine nicht öffentliche Demo für eingeladene Partner. Die Ergebnisse sind eine automatisierte
        Vorprüfung und keine Rechtsberatung.
      </p>
    </section>
  );
}
