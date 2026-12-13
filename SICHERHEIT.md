# Sicherheit – Härtungspunkte

Ergebnis eines White-Hat-Sicherheitstests von `mechatronik-drs.de` (Apps `tracking` und `kalender`) am **2026-12-13**.

## Gesamtbild

Die Anwendungen sind **sehr gut abgesichert**. Im Test ließ sich kein geschützter Datenzugriff erzwingen:

- Gültige Let's-Encrypt-Zertifikate, strenge Security-Header inkl. CSP (`script-src 'self'`), HSTS
- 2-Faktor-Authentifizierung, Registrierung nur per Einladungscode
- Brute-Force-Schutz (HTTP 429 nach 5 Fehlversuchen), keine User-Enumeration, SQL-Injection-fest
- Alle Daten-/Admin-Endpunkte ohne Anmeldung → 401, Backup-Download gesperrt
- Admin-Panel (`niginx.*`) von außen komplett gesperrt (403)
- **Kein IDOR**: Lese- und Schreibzugriff strikt an das Team des Zugangstokens gebunden (fremde Ressourcen-IDs → 400, Existenzprüfung vor jeder Änderung)
- Keine Rechteeskalation (Team-Token erreicht keine Lehrer-Routen); XSS unterbunden (CSP + kein `innerHTML`)

## Offene Härtungspunkte (keine akuten Lücken)

### 1. Team-Tokens stehen in der URL — wichtigster Punkt
Team-Zugänge laufen über `/t/<token>` bzw. `/api/t/<token>/…` ohne Session-Cookie; der Token in der URL ist das alleinige Geheimnis.

- **Risiko:** Token landet in Browser-Verlauf/Lesezeichen und potenziell in nginx/openresty-Access-Logs; auf geteilten Schul-PCs bleibt der Zugang bestehen.
- **Empfehlung:** Token im Access-Log maskieren (`log_format` für `/t/` und `/api/t/`); Ablauf/Rotation einführen; Lehrkräften „Link neu erzeugen / widerrufen" ermöglichen.

### 2. Doppelter HSTS-Header bei `tracking`
Antwort enthält zwei `Strict-Transport-Security`-Header (`max-age=31536000` **und** `max-age=63072000; preload`).

- **Wirkung:** Browser nehmen den ersten → das `preload` greift aktuell nicht.
- **Empfehlung:** HSTS nur an einer Stelle setzen (Reverse-Proxy **oder** App).

### 3. Hauptdomain `mechatronik-drs.de` (geteilte Infrastruktur)
Über HTTP erscheint die Nginx-Proxy-Manager-Default-Seite; HTTPS hat kein Zertifikat für die Apex (`unrecognized_name`), kein HTTP→HTTPS-Redirect.

- **Empfehlung:** Apex konfigurieren/weiterleiten, NPM-Default-Seite durch neutrale Antwort ersetzen.

---

*Hinweis: `kalender` (Lehrerkalender) hatte keine app-spezifischen offenen Punkte; relevant dort nur Punkt 3 (geteilte Infrastruktur).*
