# DRS-Programme auf einem IONOS-Server (Proxmox, eigene Domain)

Diese Anleitung beschreibt, wie TrackingDRS und später weitere DRS-Programme auf einem gemieteten Server bei IONOS
laufen: mit Proxmox wie in der Schule, einer eigenen Domain und einer Subdomain je Programm.

> **Stand:** Ab Version 0.16.0 kann TrackingDRS im Internet hinter einem Proxy laufen (Betriebsart *Internet*) und
> verlangt dort von allen Lehrkräften die **Zwei-Faktor-Anmeldung**. Alle Teile dieser Anleitung lassen sich umsetzen.

Getroffene Entscheidungen:

| Frage | Entscheidung |
|---|---|
| Lehrerbereich | aus dem Internet erreichbar, Anmeldung mit Passwort **und** zweitem Faktor (App-Code) |
| Server | IONOS-Produkt noch offen; die Anleitung passt für Dedicated Server und VPS/Cloud Server |
| Adressen | eine Subdomain je Programm, z. B. `tracking.deine-domain.de` |
| Domain | neu bei IONOS |
| Proxy | Nginx Proxy Manager (mit Weboberfläche) |
| Verwaltung | nur über das vorhandene WireGuard-VPN |
| Backup | nachts über WireGuard in die Schule (Proxmox Backup Server) |
| Bestehende Daten | ziehen vom Schul-Container auf den IONOS-Server um |
| Datenschutz | Freigabe für das externe Hosting liegt vor |

## Überblick

```
                      Internet
                         │  nur 80 und 443 offen (IONOS-Firewall)
                ┌────────┴─────────┐
                │  Proxmox-Host    │  öffentliche IP, Proxmox-Oberfläche und SSH nur über WireGuard
                │  (IONOS)         │──── wg0 ──── vorhandener WireGuard-Server ──── Schule / zuhause
                └────────┬─────────┘
                         │ vmbr1 = internes Netz 10.10.10.0/24 (NAT nach außen)
      ┌──────────────────┼────────────────────┬───────────────────┐
  CT 110 Proxy       CT 121 TrackingDRS    CT 122 Programm 2    CT 123 …
  10.10.10.10        10.10.10.21           10.10.10.22
  Nginx Proxy        tracking.             lager.
  Manager            deine-domain.de       deine-domain.de
```

- Aus dem Internet ist nur der Proxy-Container erreichbar (Port 80 und 443). Er holt die Zertifikate von Let's Encrypt
  und leitet jede Subdomain an ihren Container weiter.
- Jedes Programm läuft in einem eigenen LXC-Container im internen Netz. Ein neues Programm heißt: Container anlegen,
  im Proxy eine Subdomain eintragen. Am Host und an den anderen Programmen ändert sich nichts.
- Die Nummern (CT-ID) und Adressen oben sind Vorschläge: 1xx = IONOS, Endung der Adresse = Endung der CT-ID.

### Wer kommt wie hinein?

| Wer | Adresse | VPN nötig? |
|---|---|---|
| Schülerteams | Team-Link `https://tracking.deine-domain.de/t/…` (bzw. QR-Code) | nein |
| Lehrkräfte | `https://tracking.deine-domain.de` mit Kürzel, Passwort und App-Code | nein |
| Admin: Proxmox-Oberfläche, SSH, Proxy-Oberfläche | über die VPN-Adresse des Hosts | **ja** |
| Backup in die Schule | über das VPN | (automatisch) |

Schüler und Lehrkräfte brauchen also kein VPN, egal ob in der Schule, zuhause oder am Handy. Ein Stammzertifikat
(`ca.crt`) muss auch niemand mehr installieren, weil die Zertifikate von Let's Encrypt überall gültig sind.

---

## Teil A: Server und Domain bei IONOS

### A1 Server bestellen

- **Dedicated Server** (empfohlen, wenn später mehrere Programme oder auch VMs dazukommen sollen) oder
  **VPS / Cloud Server** (günstiger; Container gehen, VMs in Proxmox meist nicht).
- Größe: siehe *Wie klein darf der Server sein?* unten. Kurz: 2 vCPU, **4 GB RAM**, 80–120 GB reichen für Proxmox,
  Proxy, TrackingDRS und ein bis zwei weitere kleine Programme. 2 GB RAM sind mit Proxmox zu wenig.
- Standort: **Rechenzentrum in Deutschland** wählen.
- Betriebssystem: **Debian**, in der Version, die Proxmox als Unterbau nennt (Proxmox VE 9 = Debian 13). Bietet IONOS
  beim Server direkt ein Proxmox-Image an, kannst du das nehmen und A3 überspringen.
- Den Vertrag zur Auftragsverarbeitung (AVV) im IONOS-Kundenbereich abschließen bzw. herunterladen und ablegen.

### Geht das auch auf einem VPS?

Ja. Alles in dieser Anleitung läuft auch auf einem IONOS-VPS bzw. Cloud Server, mit diesen Unterschieden:

| | Dedicated Server | VPS / Cloud Server |
|---|---|---|
| Proxmox | normal | läuft (Proxmox auf Debian im VPS), wird von Proxmox aber nicht offiziell für diesen Fall unterstützt |
| LXC-Container (alle DRS-Programme, Proxy) | ja | ja |
| VMs in Proxmox (z. B. Windows) | ja | meist nein, weil der VPS selbst schon virtuell ist und IONOS keine verschachtelte Virtualisierung anbietet |
| Backup im Modus *Snapshot* | ja (mit ZFS oder LVM-thin) | nein, der Speicher ist ein einfaches Verzeichnis; Proxmox nimmt dann den Modus *Suspend* (Container steht nachts wenige Sekunden still) |
| Leistung | eigene Hardware | geteilt, für mehrere kleine Programme ausreichend |

Ein Dedicated Server lohnt sich erst, wenn VMs gebraucht werden oder viele Programme dazukommen. Umziehen lässt sich
später über das Backup (Teil D): Container auf dem neuen Server aus dem Backup wiederherstellen. Auch ein Wechsel auf
einen größeren VPS-Tarif ist bei IONOS ohne Neuinstallation möglich, falls der Speicher knapp wird (vor der Bestellung
im Tarif nachlesen).

### Wie klein darf der Server sein?

Gemessen im Testbetrieb (Dezember 2026, Version 0.15.1): TrackingDRS braucht im Betrieb rund **25 MB RAM**, unter Last
(400 gleichzeitige Anfragen) höchstens **40 MB**; ein Upload von 28 MB kurzzeitig etwa 100 MB mehr.

Lasttest für den erwarteten Betrieb, **35 Schüler und 5 Lehrkräfte gleichzeitig**, im ungünstigsten Fall alle auf der
Besprechungstafel (sie fragt alle 1,5 s nach), dazu Hilfe und Sheet, 90 Sekunden auf einem einzigen CPU-Kern:
rund 34 Anfragen pro Sekunde, keine Fehler, Antwortzeit im Median 2,4 ms (95 % unter 4 ms), **6,5 % eines Kerns**,
**27 MB RAM**. Echte Projekte mit vollen Tafeln liefern größere Antworten; selbst das Mehrfache davon ist für einen
VPS-Kern wenig. Engpass ist also nicht TrackingDRS, sondern der Unterbau:

| Teil | RAM (Richtwert) | Platte |
|---|---|---|
| Proxmox-Host (Debian + Proxmox-Dienste) | 1,5–2 GB (Proxmox nennt 2 GB als Minimum für sich selbst) | 10 GB |
| Proxy-Container (Nginx Proxy Manager mit Docker) | 512 MB | 6 GB |
| TrackingDRS-Container | 512 MB (Grenze im Container) | 10 GB (Fotos, Dokumente bis 20 MB) |
| je weiteres kleines DRS-Programm | 256–512 MB | 5–10 GB |
| Reserve, Swap | 0,5–1 GB | 4 GB |

| VPS-Größe | reicht? |
|---|---|
| 1 vCPU, 1–2 GB RAM | **nein**, Proxmox allein braucht fast alles |
| **2 vCPU, 4 GB RAM, 80–120 GB** | **ja**: Proxmox, Proxy, TrackingDRS und ein bis zwei weitere kleine Programme |
| 4 vCPU, 8 GB RAM, 160–240 GB | ja, mit Luft für viele Programme |

Sparen, damit 4 GB gut reichen:

- Auf einem einzelnen Server unnötige Proxmox-Dienste abschalten:
  `systemctl disable --now pve-ha-lrm pve-ha-crm` (Hochverfügbarkeit gibt es nur im Cluster).
- Jedem Container eine feste RAM-Grenze geben (z. B. TrackingDRS 512 MB, Swap 256 MB) und auf dem Host eine
  Swap-Datei von 2 GB anlegen, damit kurze Spitzen nicht zum Absturz führen.
- Den Proxy ohne Docker betreiben (Nginx Proxy Manager aus den Proxmox-Community-Skripten oder Caddy statt Nginx
  Proxy Manager). Das spart etwa 200 MB.
- Unter *Übersicht* des Hosts im Blick behalten: Liegt die RAM-Belegung dauerhaft über 85 %, den nächstgrößeren
  Tarif nehmen.

### A2 Domain und DNS

1. Domain bei IONOS bestellen (z. B. `deine-domain.de`).
2. Im Kundenbereich unter *Domains & SSL* bei der Domain die DNS-Einstellungen öffnen und einen **A-Eintrag**
   anlegen: Host `*` (alle Subdomains) → öffentliche IPv4 des Servers. Hat der Server IPv6, zusätzlich einen
   AAAA-Eintrag `*` → IPv6.
3. Optional einen A-Eintrag für `@` (die Domain selbst), falls dort später eine Startseite liegen soll.
4. Kontrolle (dauert manchmal bis zu einer Stunde):

   ```bash
   dig +short tracking.deine-domain.de
   ```

   Es muss die IP des Servers erscheinen.

### A3 Proxmox installieren

Maßgeblich ist die Proxmox-Wiki-Seite *Install Proxmox VE on Debian* für die passende Debian-Version. Kurz:

1. Per SSH als root auf den frischen Debian-Server.
2. `/etc/hosts`: Der Hostname muss auf die öffentliche IP zeigen, nicht auf `127.0.1.1`
   (`hostname --ip-address` muss die öffentliche IP liefern).
3. Proxmox-Paketquelle (*no-subscription*) und Schlüssel eintragen, `apt update && apt full-upgrade`.
4. Proxmox-Kernel installieren, neu starten, dann `proxmox-ve postfix open-iscsi chrony` installieren
   (bei Postfix: *Local only*).
5. Den Debian-Kernel und `os-prober` entfernen, neu starten.
6. Danach ist die Oberfläche unter `https://<öffentliche-IP>:8006` erreichbar. **Die IONOS-Firewall muss diesen Port
   sperren** (siehe A4). Für die ersten Schritte daher die Oberfläche per SSH-Tunnel öffnen:

   ```bash
   ssh -L 8006:127.0.0.1:8006 root@<öffentliche-IP>
   ```

   und im Browser `https://localhost:8006` aufrufen.

Wichtig: Für Notfälle die **Remote-Konsole (KVM)** im IONOS-Kundenbereich kennen. Wer sich beim Netz oder bei der
Firewall aussperrt, kommt nur darüber wieder hinein.

### A4 IONOS-Firewall

Im IONOS-Kundenbereich beim Server die Firewall-Richtlinie so setzen:

| Port | Protokoll | Quelle | Zweck |
|---|---|---|---|
| 80 | TCP | alle | Let's Encrypt und Weiterleitung auf HTTPS |
| 443 | TCP | alle | alle Programme |
| 22 | TCP | nur deine aktuelle IP | **nur während der Einrichtung**, danach entfernen (Teil C) |

Alles andere bleibt zu, auch 8006 (Proxmox) und 81 (Proxy-Oberfläche).

---

## Teil B: Internes Netz und Proxy

### B1 Internes Netz vmbr1 mit NAT

Die Container bekommen keine eigenen öffentlichen Adressen, sondern hängen im internen Netz `10.10.10.0/24`. Der Host
leitet nach außen weiter (NAT) und schickt 80/443 an den Proxy-Container.

1. Name der öffentlichen Netzwerkschnittstelle herausfinden (z. B. `ens6`, `eno1` oder `vmbr0`):

   ```bash
   ip -br address
   ```

2. In `/etc/network/interfaces` anhängen (`ens6` durch deinen Namen ersetzen):

   ```
   auto vmbr1
   iface vmbr1 inet static
           address 10.10.10.1/24
           bridge-ports none
           bridge-stp off
           bridge-fd 0
           post-up   echo 1 > /proc/sys/net/ipv4/ip_forward
           post-up   iptables -t nat -A POSTROUTING -s 10.10.10.0/24 -o ens6 -j MASQUERADE
           post-down iptables -t nat -D POSTROUTING -s 10.10.10.0/24 -o ens6 -j MASQUERADE
           post-up   iptables -t nat -A PREROUTING -i ens6 -p tcp -m multiport --dports 80,443 -j DNAT --to-destination 10.10.10.10
           post-down iptables -t nat -D PREROUTING -i ens6 -p tcp -m multiport --dports 80,443 -j DNAT --to-destination 10.10.10.10
   ```

   Die öffentliche Schnittstelle selbst bleibt, wie IONOS sie eingerichtet hat. So kann man sich dabei nicht
   aussperren.

3. Übernehmen:

   ```bash
   ifreload -a
   ```

### B2 Proxy-Container mit Nginx Proxy Manager

1. In Proxmox einen Container anlegen: CT-ID 110, Debian, unprivilegiert, 1 Kern, 512 MB–1 GB RAM, 8 GB,
   Netz `vmbr1`, IP `10.10.10.10/24`, Gateway `10.10.10.1`. Unter *Optionen → Features* **nesting** und **keyctl**
   einschalten (für Docker im Container). *Beim Booten starten* einschalten.
2. Im Container Docker installieren (offizielle Docker-Anleitung für Debian) und die Datei `/opt/npm/compose.yaml`
   anlegen:

   ```yaml
   services:
     npm:
       image: jc21/nginx-proxy-manager:latest
       restart: unless-stopped
       ports:
         - "80:80"
         - "443:443"
         - "81:81"
       volumes:
         - ./data:/data
         - ./letsencrypt:/etc/letsencrypt
   ```

   ```bash
   cd /opt/npm && docker compose up -d
   ```

   Alternative ohne Docker: das Nginx-Proxy-Manager-Skript der Proxmox-Community-Skripte.
3. Die Oberfläche auf Port 81 ist nur intern erreichbar. Öffnen per SSH-Tunnel über den Host (nach Teil C über die
   VPN-Adresse des Hosts):

   ```bash
   ssh -L 8181:10.10.10.10:81 root@<Host>
   ```

   Dann `http://localhost:8181` öffnen, beim ersten Aufruf ein eigenes Admin-Konto mit starkem Passwort festlegen
   bzw. den Standardzugang sofort ändern.

### B3 Ein Programm im Proxy eintragen (Muster)

In Nginx Proxy Manager unter *Hosts → Proxy Hosts → Add Proxy Host*:

- **Details:** Domain `tracking.deine-domain.de`, Scheme `http`, Forward Hostname `10.10.10.21`, Port des
  Programms (bei TrackingDRS im Betrieb *Internet* `8080`), *Block Common Exploits* an.
- **SSL:** *Request a new SSL Certificate* (Let's Encrypt), *Force SSL*, *HTTP/2*, *HSTS* an.
- **Advanced** (für Uploads bis 28 MB, z. B. Dokumente):

  ```
  client_max_body_size 30m;
  ```

Für jedes weitere Programm genauso, nur mit anderer Subdomain und Adresse.

---

## Teil C: Verwaltung nur über WireGuard

Der Proxmox-Host wird Teilnehmer im vorhandenen WireGuard-VPN (wie heute der TrackingDRS-Container). Er baut die
Verbindung selbst auf, deshalb braucht die IONOS-Firewall keinen zusätzlichen Port.

1. Auf dem Host: `apt install wireguard`, Schlüssel erzeugen, `/etc/wireguard/wg0.conf` mit einer freien
   VPN-Adresse (z. B. `10.8.0.30/32`), dem VPN-Server als `[Peer]`, `AllowedIPs` = nur das VPN-Netz (nicht
   `0.0.0.0/0`) und `PersistentKeepalive = 25`. Dann `systemctl enable --now wg-quick@wg0`.
2. Auf dem VPN-Server den Host als Peer eintragen (`AllowedIPs = 10.8.0.30/32`).
3. Testen: von zuhause über das VPN `ssh root@10.8.0.30` und `https://10.8.0.30:8006`.
4. **Erst wenn das klappt:** Port 22 aus der IONOS-Firewall entfernen. Ab dann gibt es Proxmox-Oberfläche, SSH und
   die Proxy-Oberfläche (Tunnel aus B2 über `10.8.0.30`) nur noch über das VPN.
5. Sperre auf dem VPN-Server, nach dem Muster von `vps/sperre.sh`: Der IONOS-Host darf über das VPN **keine** neuen
   Verbindungen ins Schul- oder Heimnetz aufbauen, mit genau einer Ausnahme: zum Proxmox Backup Server in der Schule
   (TCP 8007, Teil D). So bleibt die Schule geschützt, auch wenn der Server im Internet einmal übernommen würde.

Zusätzlich empfohlen: SSH nur mit Schlüssel (`PasswordAuthentication no`) und für die Proxmox-Oberfläche
Zwei-Faktor (TOTP) unter *Datacenter → Permissions → Two Factor* einschalten.

---

## Teil D: Backup in die Schule

1. In der Schule einen **Proxmox Backup Server** (PBS) betreiben (eigene Maschine oder VM auf dem Schul-Proxmox) mit
   einem Datastore und einem eigenen Benutzer bzw. API-Token nur für den IONOS-Host.
2. Auf dem IONOS-Proxmox unter *Datacenter → Storage → Add → Proxmox Backup Server* den PBS über seine Adresse im VPN
   eintragen (Fingerprint vom PBS übernehmen). **Verschlüsselung** einschalten und den Schlüssel sicher ablegen
   (ohne ihn ist das Backup nicht lesbar, auch nicht für dich).
3. *Datacenter → Backup → Add:* alle Container, täglich nachts (z. B. 02:30), Modus *Snapshot* (auf einem VPS
   *Suspend*, siehe Teil A), Aufbewahrung z. B.
   7 täglich, 4 wöchentlich, 6 monatlich.
4. Einmal im Halbjahr eine Wiederherstellung auf dem Schul-Proxmox ausprobieren.

Unabhängig davon bleibt in TrackingDRS die ZIP-Sicherung im Lehrerbereich und mit `trackingdrs sicherung`.

---

## Teil E: TrackingDRS auf dem IONOS-Server

Voraussetzung: TrackingDRS ab Version 0.16.0.

### E1 Container anlegen

Auf dem IONOS-Proxmox in der Shell des Knotens den Einzeiler aus der README starten:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/mgoebel89/TrackingDRS/main/proxmox/trackingdrs.sh)"
```

- *Neuen Container anlegen*, CT-ID z. B. 121
- Betriebsart **Internet** wählen, Domain `tracking.deine-domain.de`, Proxy `10.10.10.10`, Port `8080`
- Netz: Brücke `vmbr1`, IP `10.10.10.21/24`, Gateway `10.10.10.1` (das Skript schlägt das vor)
- Richtwerte: 1 Kern, 512 MB RAM, 10 GB

Am Ende zeigt das Skript den Einrichtungscode. Dann in Nginx Proxy Manager den Proxy Host nach B3 eintragen
(`tracking.deine-domain.de` → `http://10.10.10.21:8080`) und `https://tracking.deine-domain.de/einrichtung` öffnen.
Das erste Admin-Konto richtet direkt danach seine Authenticator-App ein.

Einen vorhandenen Container stellst du in der Konsole des Containers um (`pct enter 121`):

```bash
bash /opt/trackingdrs/deploy/install.sh --internet tracking.deine-domain.de 10.10.10.10 8080
```

Zurück ins Schulnetz geht es mit `--schule`. Spätere Updates behalten die Betriebsart.

### E2 Zwei-Faktor-Anmeldung für die Lehrkräfte

- Bei der ersten Anmeldung im Internet richtet jede Lehrkraft ihre Authenticator-App ein (Microsoft
  Authenticator, Google Authenticator, FreeOTP, Aegis …): QR-Code scannen, Code eingeben, zehn
  **Wiederherstellungscodes** notieren. Ohne diesen Schritt geht im Lehrerbereich nichts.
- Danach fragt jede Anmeldung nach Kürzel, Passwort und dem 6-stelligen Code aus der App.
- Handy weg: mit einem Wiederherstellungscode anmelden (jeder gilt einmal) und unter *Mein Konto → Neues Handy
  einrichten*. Ohne Codes: Ein Admin setzt die Zwei-Faktor-Anmeldung unter *Lehrkräfte → Bearbeiten* zurück.
- Notfall, wenn kein Admin mehr hineinkommt: auf dem Proxmox-Host `pct enter 121`, dann
  `trackingdrs zwei-faktor <kürzel>` (und ggf. `trackingdrs passwort <kürzel>`).

### E3 Daten aus der Schule umziehen

Kein Schülereintrag darf verloren gehen. Deshalb in dieser Reihenfolge:

1. **Zeitpunkt:** außerhalb der Projektzeit (z. B. Wochenende), Teams vorher informieren.
2. **Neuen Server fertig testen:** mit einem Testprojekt, Anmeldung mit App-Code, Team-Link vom Handy über
   Mobilfunk. Danach den Container neu aufsetzen oder die Testdaten löschen.
3. **Versionen:** Der neue Server darf nicht älter sein als der Schul-Container (eine Sicherung aus einer neueren
   Version wird abgelehnt, eine ältere wird beim Einspielen angehoben). Am einfachsten beide unter *Einstellungen →
   Version und Update* auf den neuesten Stand bringen.
4. **Sicherung im Schul-Container herunterladen** (*Einstellungen → Sicherung → Sicherung herunterladen*) und den
   Schul-Container **direkt danach anhalten** (im Schul-Proxmox *Herunterfahren*), damit nichts mehr dazukommt.
   Zusätzlich ein Proxmox-Backup des Schul-Containers machen.
5. **Auf dem neuen Server einspielen:** *Einstellungen → Sicherung → Sicherung einspielen …*, die ZIP wählen. Die Seite
   lädt sie in Stücken hoch (so lässt sie auch der Proxy mit seiner 30-MB-Grenze durch), prüft sie und zeigt, was
   darin steht: Konten, Projekte, Teammitglieder, Fotos und Dokumente, **letzte Änderung**. Die letzte Änderung mit
   dem letzten Eintrag im Schul-Container vergleichen (*Aktivitäten*). Ist dort etwas Neueres, die Sicherung noch
   einmal herunterladen. Dann mit Haken und eigenem Passwort bestätigen. Der Dienst stoppt kurz, sichert den
   bisherigen Stand (`vor-wiederherstellung-….zip`, unter *Version und Update* herunterladbar), tauscht Datenbank,
   Fotos, Dokumente und Logo aus und startet wieder. Danach sind alle abgemeldet. Die Konten und Passwörter kommen
   aus der Sicherung; die Zwei-Faktor-Anmeldung richtet jede Lehrkraft danach einmal ein (Schritt 8).

   Ohne Oberfläche geht es auch auf der Konsole: ZIP in den Container kopieren (`pct push 121 umzug.zip
   /root/umzug.zip`), dann im Container `trackingdrs-wiederherstellen /root/umzug.zip`. Der Befehl zeigt dieselbe
   Übersicht und fragt vor dem Einspielen nach.

6. **Prüfen:** Anzahl Projekte und Teams, je ein Tracking-Sheet mit Einträgen, Fotos, Dokumente, Mindmaps und
   Tafeln stichprobenartig mit dem Schul-Container vergleichen (der läuft dafür kurz wieder, aber nur für dich).
7. **Neue Team-Links verteilen:** Die alten Links zeigen auf die Schuladresse. Der geheime Teil bleibt gleich, nur die
   Adresse ändert sich. Am einfachsten die QR-Codes neu ausdrucken bzw. im Lehrerbereich neu anzeigen.
8. **Zwei-Faktor einrichten:** Jede Lehrkraft meldet sich einmal an und verbindet ihre Authenticator-App.
9. **Schul-Container abschalten**, aber das Proxmox-Backup und die ZIP mindestens bis zum Schuljahresende aufheben.
   Kalender-Abos (Dienstkalender, Ferien) laufen weiter, weil der Container sie selbst abholt.

### Unterschiede der beiden Betriebsarten

| Bereich | Schule | Internet (hinter dem Proxy) |
|---|---|---|
| HTTPS | eigene Zertifizierungsstelle, `ca.crt` auf Lehrergeräten | macht der Proxy (Let's Encrypt); TrackingDRS spricht intern nur HTTP |
| Team-Links | über HTTP, Port 80 | über `https://tracking.deine-domain.de` |
| Adresse der Besucher | direkt | aus `X-Forwarded-For`, aber nur vom Proxy (10.10.10.10) geglaubt; sonst würde die Login-Sperre alle aussperren |
| Cookies | `Secure` nur bei eigener TLS | immer `Secure` |
| Lehrer-Anmeldung | Kürzel + Passwort | zusätzlich App-Code (TOTP), Wiederherstellungscodes, Admin kann 2FA zurücksetzen |
| Firewall im Container | 22, 80, 443 offen; VPN-Regeln | nur der Proxy darf auf den Programm-Port; kein VPN, keine eigene CA |
| Installation | `install.sh` bzw. `--schule` | `install.sh --internet <domain> <proxy> [port]`, Einstellungen in `/etc/trackingdrs/betrieb.env` |
| SSH in den Container | Port 22 | keins; `pct enter <CT-ID>` auf dem Proxmox-Host |

## Weitere DRS-Programme

Für jedes neue Programm:

1. Container im internen Netz anlegen (nächste freie CT-ID und Adresse, z. B. 122 / `10.10.10.22`).
2. Programm installieren; es muss hinter einem Proxy laufen können (HTTP intern, echte Besucheradresse aus
   `X-Forwarded-For`, keine eigene TLS).
3. In Nginx Proxy Manager eine neue Subdomain nach B3 eintragen. DNS muss nicht angefasst werden (der `*`-Eintrag
   gilt schon).
4. Der Container ist automatisch im nächtlichen Backup, wenn der Backup-Job auf *alle* steht.

### Möglichkeit: Lehrerkalender MT (nicht umgesetzt)

> **Stand 12/2026:** Der Lehrerkalender MT bleibt vorerst im Schulnetz. Dieser Abschnitt hält fest, was für einen
> späteren Umzug nötig wäre.

Technisch geht es, der Lehrerkalender (Stand 0.37.1) kann aber bisher nur im Schulnetz laufen. Vorher bräuchte er
eine Betriebsart *Internet* wie TrackingDRS ab 0.16.0:

| Was fehlt | Warum |
|---|---|
| Betrieb hinter dem Proxy: intern nur HTTP, Besucheradresse aus `X-Forwarded-For`, nur vom Proxy geglaubt | Heute macht er eigenes HTTPS und sieht jede Anfrage als vom Proxy kommend. Die Sperre nach 5 Fehlversuchen gilt je Rechner, hinter dem Proxy würde ein einzelner Angreifer **alle** Lehrkräfte aussperren. |
| Zwei-Faktor-Anmeldung als Pflicht, Einrichtung direkt nach der ersten Anmeldung | Heute ist der zweite Faktor freiwillig. |
| `install.sh --internet`, Firewall nur Proxy → Programm-Port, keine eigene CA, kein VPN | Installation und Firewall kennen nur den Schulbetrieb. |
| Auswahl Schule/Internet im Proxmox-Skript | wie `proxmox/trackingdrs.sh` |

Die Lösung aus TrackingDRS lässt sich übernehmen, beide Programme sind gleich aufgebaut. Danach wie oben: Container
z. B. CT 122 / `10.10.10.22`, Subdomain z. B. `kalender.deine-domain.de` in Nginx Proxy Manager, Daten mit
*Sicherung einspielen* (Admin → System) aus der Schule übernehmen.

Vorher zu klären:

- **Datenschutz:** Im Lehrerkalender stehen deutlich heiklere Daten als in TrackingDRS (Noten, Beobachtungen zum
  Verhalten, Schülerfotos, Abwesenheiten, Protokolle von Unterrichtsbesuchen). Die Freigabe für TrackingDRS gilt
  dafür nicht; Schulleitung und Datenschutzbeauftragte müssen das externe Hosting eigens freigeben. Bauen und mit
  Testdaten ausprobieren geht schon vorher.
- **Paperless:** Vom IONOS-Server aus geht die Anbindung nur an ein Paperless, das aus dem Internet erreichbar ist.
  Ein Paperless im Heimnetz, das heute über das VPN angebunden ist, erreicht der Server nicht (kein VPN, siehe
  Teil C).

## Checkliste

- [ ] Server bestellt (Standort Deutschland), AVV abgelegt
- [ ] Domain bestellt, `*`-Eintrag zeigt auf den Server
- [ ] Proxmox läuft, Remote-Konsole (KVM) getestet
- [ ] IONOS-Firewall: nur 80/443 offen
- [ ] vmbr1 mit NAT, Proxy-Container erreichbar
- [ ] WireGuard: Host im VPN, Sperre auf dem VPN-Server, Port 22 außen zu
- [ ] 2FA für die Proxmox-Oberfläche, SSH nur mit Schlüssel
- [ ] Backup in die Schule läuft, Wiederherstellung einmal getestet
- [ ] TrackingDRS im Betrieb *Internet* (E1), Zwei-Faktor für alle Lehrkräfte (E2), Umzug nach E3
