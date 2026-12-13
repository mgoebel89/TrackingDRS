# Härtung: Infrastruktur-Schritte (Nginx Proxy Manager / DNS)

Ergänzung zu [`../SICHERHEIT.md`](../SICHERHEIT.md). Die **App-seitige** Härtung ist im Code bereits umgesetzt
(keine Zugriffslogs, Token-Maskierung in Fehlerlogs, `Referrer-Policy: no-referrer`, Link-Erneuern/Widerruf,
einzelner HSTS-Header mit 2 Jahren). Die folgenden drei Punkte liegen in der **Infrastruktur** (Nginx Proxy
Manager, kurz NPM, und DNS) und müssen im NPM-Admin bzw. beim DNS vorgenommen werden — sie sind **nicht** Teil
dieses Repos.

Alle NPM-Schritte: im jeweiligen *Proxy Host* → Reiter **Advanced** → *Custom Nginx Configuration*.

---

## 1. Team-Token nicht im NPM-Zugriffslog speichern

Die Team-Links haben die Form `/t/<token>` bzw. `/api/t/<token>/…`. Die App protokolliert sie nicht,
openresty/NPM aber schon (Standard-`access_log`). Ziel: Diese Pfade nicht oder nur maskiert loggen.

**Proxy Host `tracking.mechatronik-drs.de` → Advanced:**

```nginx
# Team-Link-Pfade nicht ins Zugriffslog schreiben (Token steht in der URL)
location ~ ^/(t|api/t)/ {
    access_log off;
    proxy_pass $forward_scheme://$server$request_uri;
}
```

Alternative, wenn weiterhin geloggt werden soll (dann Token maskiert): eine eigene `log_format`-Variable
mit `$uri` statt `$request` verwenden — `$uri` enthält den Pfad ohne Query-String; da der Token hier im Pfad
steht, hilft nur `access_log off` oder eine map-basierte Maskierung. Im Zweifel `access_log off` für diese
Pfade (siehe oben).

> Hinweis: Prüfe zusätzlich, dass kein zentrales `access_log` auf `http`-Ebene die Maskierung aushebelt.

---

## 2. Doppelten HSTS-Header entfernen

Die App sendet seit dieser Änderung genau **einen** Header:
`Strict-Transport-Security: max-age=63072000`. NPM fügt aktuell einen **zweiten** hinzu
(`max-age=63072000; preload`) → Duplikat. Lösung: NPM soll **keinen** HSTS-Header setzen, die App ist die
alleinige Quelle.

**Im Proxy Host → Details/SSL:** Schalter **„HSTS Enabled" ausschalten** (und „HSTS Subdomains", falls aktiv).
Falls HSTS stattdessen per Custom-Config gesetzt wird, die entsprechende `add_header Strict-Transport-Security …`-
Zeile entfernen.

Kontrolle danach:

```bash
curl -sSI https://tracking.mechatronik-drs.de/ | grep -i strict-transport
# erwartet: genau EINE Zeile, max-age=63072000
```

> `preload` wurde bewusst nicht in die App aufgenommen: Es ist eine schwer umkehrbare Selbstverpflichtung
> (erfordert HTTPS auf allen Subdomains + Eintrag in die Preload-Liste). Erst einrichten, wenn das gewünscht ist.

Gleiches Vorgehen für `kalender.mechatronik-drs.de`, falls dort ebenfalls doppelt.

---

## 3. Hauptdomain `mechatronik-drs.de` konfigurieren

Aktuell zeigt die Apex über HTTP die NPM-Default-Seite („Congratulations…"), HTTPS hat kein Zertifikat
(`unrecognized_name`), es gibt keine HTTP→HTTPS-Weiterleitung. Das verrät die Infrastruktur und wirkt unfertig.

**Empfehlung – Redirect Host in NPM anlegen:**

- NPM → **Hosts → Redirection Hosts → Add Redirection Host**
  - Domain Names: `mechatronik-drs.de` (und optional `www.mechatronik-drs.de`)
  - Scheme: `https`, Forward Domain: z. B. `tracking.mechatronik-drs.de` **oder** eine echte Landingpage
  - HTTP Code: `301`, „Preserve Path" nach Bedarf
  - Reiter **SSL**: Let's-Encrypt-Zertifikat für die Apex anfordern, **Force SSL** + **HTTP/2** aktiv
- Dadurch verschwindet die Default-Seite (die Apex hat jetzt einen eigenen Host), HTTPS funktioniert,
  und HTTP wird auf HTTPS gezwungen.

**DNS:** sicherstellen, dass `mechatronik-drs.de` (A/AAAA) auf dieselbe Proxy-IP zeigt wie die Subdomains,
damit das Let's-Encrypt-HTTP-01-Challenge durchläuft.

Kontrolle danach:

```bash
curl -sSI http://mechatronik-drs.de/   | grep -iE "location|http/"   # -> 301 nach https
curl -sSI https://mechatronik-drs.de/  | grep -iE "location|http/"   # -> gültiges TLS, Redirect/echte Seite
```

---

## Reihenfolge / Rollback

1. App-Deploy mit dem einzelnen 2-Jahres-HSTS (dieser Commit).
2. NPM: HSTS-Duplikat aus (Punkt 2) → sofort per `curl` prüfen.
3. NPM: Log-Maskierung (Punkt 1).
4. NPM/DNS: Apex (Punkt 3).

Alle NPM-Schritte sind reversibel (Schalter zurück / Redirect Host löschen). Die App-Änderung betrifft nur den
HSTS-Wert und berührt keine Daten oder Migrationen.
