# Testset aus Gerichtsentscheidungen

81 Werbemittel, nachgebildet aus veröffentlichten Entscheidungen von EuGH, BGH, OLG und LG
(Umwelt 17, Testwerbung 17, Spitzenstellung 19, Preisangaben 11, Gesundheit 17).

Einzelheiten je Fall (Gericht, Datum, Aktenzeichen, Ergebnis, Quelle): `urteile.csv`.

## Wie die Erwartung festgelegt ist

Maßstab ist, was OnClear **heute** (Rechtsstand 12/2026, Werbung an Verbraucher) **allein aus dem Werbemittel** melden soll:

| Ampel | Bedeutung |
| --- | --- |
| rot | Verstoß ist im Werbemittel selbst erkennbar |
| gelb | Zulässigkeit hängt von Tatsachen außerhalb des Werbemittels ab, etwa ob ein Test wirklich gewonnen wurde |
| gruen | auf den ersten Blick zulässig |

Deshalb weicht die Erwartung in drei Fallgruppen bewusst vom damaligen Urteil ab:
- **Gericht damals zulässig, heute rot:** „klimaneutral“ mit QR-Code (OLG Schleswig 2022) ist durch BGH I ZR 98/23
  und die Schwarze Liste seit 27.09.2026 überholt.
- **Gericht unzulässig, Erwartung gelb:** Der Verstoß lag in Tatsachen (Platz 1 geteilt, Marktanteil, neuerer Test),
  die im Werbemittel nicht stehen. Ein Prüfwerkzeug kann hier nur einen Beleg anfordern.
- **Gericht zulässig, Erwartung gelb:** Das Gericht hatte die Belege, das Werbemittel zeigt sie nicht.

9 Fälle sind zulässige Werbung und dienen als Fehlalarm-Test.

## Grenzen

- Die Werbemittel sind **nachgebildet**, keine Originalanzeigen. Die Kernaussage steht wörtlich, wo die Quelle sie
  zitiert; Produktname, Menge und Preis sind teils ergänzt (Spalte „Anmerkung“).
- Quellen sind überwiegend Fachartikel und Kanzlei-Übersichten, nicht immer der Volltext des Urteils.
- Darstellungsfragen (Schriftgröße der Fundstelle, Platzierung) lassen sich als Text nicht abbilden und fehlen.
- Zur KI-Kennzeichnung (Art. 50 KI-VO, seit 02.08.2026) wurde keine veröffentlichte Entscheidung gefunden.
- Die Erwartungen sind eine Einschätzung, keine Rechtsberatung. Vor einer Verwendung gegenüber Kunden sollte die
  Partnerkanzlei sie abnehmen.

## Lauf

```bash
python -m onclear eval testset_urteile
```

Neu erzeugen nach Änderungen an `tools/urteile_daten.py`: `python tools/urteile_testset.py`
