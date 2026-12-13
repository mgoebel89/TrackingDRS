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
| Verwaltung | nur von der öffentlichen IP des vorhandenen VPN-Servers (Freigabe in IONOS-Firewall und Proxy); der Host selbst ist nicht im VPN |
| Backup | nachts auf dem Server selbst, dazu regelmäßig die ZIP-Sicherung von TrackingDRS herunterladen; Backup über WireGuard in die Schule vorerst nicht |
| Bestehende Daten | vom Schul-Container auf den IONOS-Server umgezogen (TrackingDRS und Lehrerkalender MT) |
| Datenschutz | Freigabe für das externe Hosting liegt vor, für TrackingDRS und eigens für Lehrerkalender MT |

## Überblick

```
                      Internet
                         │  nur 80 und 443 offen (IONOS-Firewall)
                ┌────────┴─────────┐
                │  Proxmox-Host    │  öffentliche IP; SSH, Proxmox- und Proxy-Oberfläche nur von der
                │  (IONOS)         │  IP des VPN-Servers (wer mit dem VPN verbunden ist, kommt von dort)
                └────────┬─────────┘
                         │ vmbr1 = internes Netz 10.10.10.0/24 (NAT nach außen)
      ┌──────────────────┼────────────────────┬───────────────────┐
  CT 110 Proxy       CT 121 TrackingDRS    CT 122 Lehrerkal.    CT 123 Lernbüro …
  10.10.10.10        10.10.10.21           10.10.10.22          10.10.10.23
  Nginx Proxy        tracking.             kalender.            lernbuero.
  Manager            deine-domain.de       deine-domain.de      deine-domain.de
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
| Admin: Proxmox-Oberfläche, Proxy-Oberfläche | `https://pve.deine-domain.de`, `https://npm.deine-domain.de` (Teil C) | **ja** |
| Admin: SSH | `ssh root@<öffentliche IP>` | **ja** |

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
| 22 | TCP | während der Einrichtung deine aktuelle IP, danach nur die IP des VPN-Servers (Teil C) | SSH |
| 8006 | TCP | wie 22, nur bis die Subdomain aus Teil C läuft | Proxmox-Oberfläche |

Alles andere bleibt zu, auch 81 (Proxy-Oberfläche).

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
3. Die Oberfläche auf Port 81 ist nur intern erreichbar. Für die Ersteinrichtung per SSH-Tunnel über den Host
   öffnen (später über die Subdomain aus Teil C):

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

## Teil C: Verwaltung nur über das VPN

Der Host ist **nicht** Teilnehmer im VPN. Stattdessen nutzt die Verwaltung, dass der vorhandene WireGuard-Server
den ganzen Verkehr seiner Teilnehmer ins Internet weiterleitet: Wer mit dem VPN verbunden ist, kommt beim
IONOS-Server mit der **öffentlichen IP des VPN-Servers** an. Nur diese IP wird für die Verwaltung freigegeben.

Voraussetzungen:

- Der VPN-Server hat eine **feste** öffentliche IP. Ändert sie sich, sperrst du dich aus; dann hilft nur die
  Remote-Konsole (KVM) im IONOS-Kundenbereich (Freigaben auf die neue IP umstellen).
- Im VPN sind nur Geräte, denen du traust. Sie alle kommen bis zur Anmeldung von SSH, Proxmox und Proxy-Oberfläche
  (Passwort bzw. Schlüssel und 2FA bleiben nötig).
- Der WireGuard-Client leitet **alles** über das VPN (`AllowedIPs = 0.0.0.0/0`), sonst kommst du mit deiner eigenen
  IP an. Prüfen mit VPN an: `curl ifconfig.me` (Windows: `curl.exe ifconfig.me`) zeigt die IP des VPN-Servers.

### C1 SSH

In der IONOS-Firewall (A4) Port 22 nur noch für die IP des VPN-Servers freigeben. Mit VPN: `ssh root@<öffentliche IP>`.

### C2 Zugriffsliste im Proxy

In Nginx Proxy Manager unter *Access Lists → Add Access List*:

- **Details:** Name `Nur VPN`, *Satisfy Any* und *Pass Auth to Host* aus
- **Authorization:** leer
- **Access:** `allow` mit der IP des VPN-Servers, dann `deny` mit `all`

### C3 Proxy- und Proxmox-Oberfläche über Subdomains

Jeweils unter *Hosts → Proxy Hosts → Add Proxy Host*, zuerst mit Access List *Publicly Accessible* und dem
Let's-Encrypt-Zertifikat wie in B3 (die Zugriffsliste kann sonst die Prüfung von Let's Encrypt blockieren), danach
die Access List auf `Nur VPN` umstellen:

| Subdomain | Scheme | Forward Hostname/IP | Port | Besonderheit |
|---|---|---|---|---|
| `npm.deine-domain.de` | `http` | `127.0.0.1` | 81 | *Block Common Exploits* an |
| `pve.deine-domain.de` | `https` | `10.10.10.1` | 8006 | *Websockets Support* an (für die Konsole) |

DNS muss nicht angefasst werden, der `*`-Eintrag gilt schon. Danach Port 8006 aus der IONOS-Firewall entfernen.

### C4 Testen

- **VPN an:** beide Subdomains zeigen die Anmeldung, `ssh` klappt.
- **VPN aus** (z. B. Handy über Mobilfunk): die Subdomains zeigen **403 Forbidden**, SSH antwortet nicht.

Zusätzlich empfohlen: SSH nur mit Schlüssel (`PasswordAuthentication no`) und für die Proxmox-Oberfläche
Zwei-Faktor (TOTP) unter *Datacenter → Permissions → Two Factor* einschalten.

### Möglichkeit für später: Host als Teilnehmer im VPN

Nur nötig, wenn das Backup in die Schule (siehe Teil D) kommen soll. Der Host bekommt dann eine eigene VPN-Adresse
(`/etc/wireguard/wg0.conf`, `AllowedIPs` nur das VPN-Netz, `PersistentKeepalive = 25`), der VPN-Server einen
`[Peer]` mit dieser Adresse als `/32`, und eine Sperre nach dem Muster von `vps/sperre.sh`: Der IONOS-Host darf über
das VPN keine neuen Verbindungen ins Schul- oder Heimnetz aufbauen, mit genau einer Ausnahme, dem Proxmox Backup
Server in der Schule (TCP 8007). So bliebe die Schule geschützt, auch wenn der Server im Internet einmal übernommen
würde.

---

## Teil D: Backup

Zwei Stufen: ein nächtliches Backup der Container auf dem Server selbst (hilft bei kaputtem Update oder
Fehlbedienung) und eine Kopie außerhalb des Servers (hilft, wenn der ganze Server ausfällt oder gekündigt wird).

### D1 Nächtliches Backup auf dem Server

1. Unter *Datacenter → Storage → local → Edit* prüfen, dass bei *Content* auch **Backup** (VZDump backup file)
   ausgewählt ist.
2. *Datacenter → Backup → Add:*
   - Storage `local`, Selection mode *All* (so ist jeder neue Container automatisch dabei)
   - Schedule täglich nachts, z. B. `02:30`
   - Mode *Snapshot* (auf einem VPS *Suspend*, siehe Teil A), Compression `ZSTD`
   - Retention z. B. *Keep Daily* 7, *Keep Weekly* 4
3. Mit *Run now* einmal sofort starten und unter *local → Backups* nachsehen. Den Platz im Auge behalten
   (*Datacenter → Summary*): jede Sicherung braucht ungefähr so viel wie die belegten Daten der Container.

Wiederherstellen: *local → Backups*, Sicherung wählen, *Restore*. Den Container vorher stoppen, oder eine neue
CT-ID wählen und *Start after restore* aus lassen, damit nicht zwei Container mit derselben IP laufen.

### D2 Kopie außerhalb des Servers

- **TrackingDRS:** regelmäßig (z. B. jeden Freitag) unter *Einstellungen → Sicherung* die ZIP herunterladen und in
  der Schule ablegen. Sie enthält alle Daten (Datenbank, Fotos, Dokumente, Logo) und lässt sich auf jedem
  TrackingDRS mit *Sicherung einspielen* wiederherstellen (wie in E3).
- **Optional ganze Container:** mit VPN aus PowerShell eine Sicherung aus D1 holen, z. B.
  `scp root@<öffentliche IP>:/var/lib/vz/dump/vzdump-lxc-121-*.tar.zst .` Sie lässt sich auf jedem Proxmox
  (auch dem in der Schule) zurückspielen.

Einmal im Halbjahr eine ZIP in einen Test-Container einspielen und nachsehen, ob alles da ist.

### Möglichkeit für später: Backup in die Schule

Mit dem Host im VPN (siehe Ende von Teil C) kann der IONOS-Proxmox nachts verschlüsselt auf einen **Proxmox Backup
Server** in der Schule sichern: PBS mit eigenem Datastore und API-Token nur für den IONOS-Host, auf dem
IONOS-Proxmox unter *Datacenter → Storage → Add → Proxmox Backup Server* über seine VPN-Adresse eintragen
(Fingerprint übernehmen, **Verschlüsselung** an, Schlüssel sicher ablegen), Backup-Job wie in D1 auf diesen
Speicher, Aufbewahrung z. B. 7 täglich, 4 wöchentlich, 6 monatlich.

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

6. **Prüfen:** Anzahl Projekte und Teams, je ein Tracking-Sheet mit Einträgen, Fotos, Dokumente, Lastenhefte und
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
| Adresse der Besucher | direkt | aus `X-Forwarded-For`, aber nur vom Proxy (10.10.10.10) geglaubt; sonst würde die Login-Sperre alle aussperren. Die Sperre gilt je Adresse **und** Kürzel (ab 0.20.3), weil aus der Schule alle mit derselben Adresse kommen |
| Cookies | `Secure` nur bei eigener TLS | immer `Secure` |
| Lehrer-Anmeldung | Kürzel + Passwort | zusätzlich App-Code (TOTP), Wiederherstellungscodes, Admin kann 2FA zurücksetzen |
| Firewall im Container | 22, 80, 443 offen; VPN-Regeln | nur der Proxy darf auf den Programm-Port; kein VPN, keine eigene CA |
| Installation | `install.sh` bzw. `--schule` | `install.sh --internet <domain> <proxy> [port]`, Einstellungen in `/etc/trackingdrs/betrieb.env` |
| SSH in den Container | Port 22 | keins; `pct enter <CT-ID>` auf dem Proxmox-Host |

## Teil F: Lehrerkalender MT auf dem IONOS-Server

Ab Lehrerkalender MT **0.38.0** gibt es dieselbe Betriebsart *Internet* wie in TrackingDRS. Im Internetbetrieb ist
der zweite Faktor Pflicht, und die Sperre nach Fehlversuchen gilt je Adresse und Konto. Dazu kommt **WireGuard je
Lehrkraft**, damit jede Lehrkraft ihr eigenes Paperless zuhause erreicht. Die Subdomain unten (`kalender.…`) ist ein
Beispiel, den Namen legst du selbst fest.

> **Eigene Freigabe:** Im Lehrerkalender stehen deutlich heiklere Daten als in TrackingDRS: Noten, Beobachtungen
> zum Verhalten, Schülerfotos, Abwesenheiten und Protokolle von Unterrichtsbesuchen. Die Freigabe für TrackingDRS
> galt dafür nicht. Schulleitung und Datenschutzbeauftragte haben das Hosting bei IONOS für den Lehrerkalender eigens
> freigegeben, der Umzug ist erfolgt.

### F1 Container anlegen

Auf dem Proxmox-Host:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/mgoebel89/LehrerkalenderMT/main/proxmox/lehrerkalender.sh)"
```

| Frage | Eingabe |
|---|---|
| Betriebsart | **Internet** |
| Domain | z. B. `kalender.deine-domain.de` |
| Proxy | `10.10.10.10`, Port `8080` |
| CT-ID / Adresse | `122` / `10.10.10.22/24`, Gateway `10.10.10.1`, DNS `9.9.9.9` |
| Größe | 1 Kern, **1024 MB RAM**, 10 GB Platte |

Mit 4 GB RAM reicht das für Proxmox, Proxy, TrackingDRS, den Lehrerkalender und später das Lernbüro (ohne
Diktat). Die RAM-Belegung unter *Übersicht* des Hosts im Blick behalten.

### F2 Im Proxy eintragen

In Nginx Proxy Manager einen *Proxy Host* wie in B3 anlegen:

- Domain `kalender.deine-domain.de` → `http://10.10.10.22:8080`
- *Block Common Exploits* an, **keine** Zugriffsliste (die Lehrkräfte kommen von überall)
- SSL: Let's Encrypt, *Force SSL*, *HTTP/2*, *HSTS*
- *Advanced*: `client_max_body_size 520m; proxy_read_timeout 300s;` (Sicherungen und Paperless-Uploads sind
  größer als bei TrackingDRS)

Danach `https://kalender.deine-domain.de/einrichtung` öffnen. Den Einrichtungscode zeigt das Skript am Ende, oder
`pct exec 122 -- lehrerkalender einrichtungscode`.

### F3 Daten aus der Schule umziehen

1. Im neuen Container ein vorläufiges Admin-Konto anlegen und den zweiten Faktor einrichten (die Seite verlangt ihn
   gleich nach der Anmeldung).
2. **Im Schul-Lehrerkalender:** *Admin › System › Sicherung herunterladen*, danach den Schul-Container anhalten.
   Vorher ein Proxmox-Backup machen.
3. **Im neuen Container:** *Admin › System › Sicherung einspielen …* mit der ZIP. Danach gelten die Konten und
   Passwörter aus der Schule, und alle sind abgemeldet. Das vorläufige Admin-Konto ist damit weg.
4. Jede Lehrkraft meldet sich einmal an und richtet den zweiten Faktor ein.
5. **Paperless neu verbinden:** Der Schlüssel für die gespeicherten Paperless-Zugänge bleibt im alten Container. Jede
   Lehrkraft trägt Adresse und Token unter *Einstellungen › Konto › Dokumente* neu ein, bei Paperless zuhause mit
   WireGuard (F4).
6. Das VPN des Schul-Containers gibt es im Internetbetrieb nicht, die Karte unter *Admin › System* fehlt dort.

### F4 WireGuard je Lehrkraft für Paperless zuhause

Der Host ist nicht im VPN (siehe Teil C). Deshalb baut im Internetbetrieb jede Lehrkraft ihre eigene Verbindung zu
ihrem Heimnetz:

1. **Admin:** *Admin › System › WireGuard für Paperless › Erlauben*. Die Vorgabe ist aus. Ausschalten beendet alle
   Verbindungen sofort.
2. **Lehrkraft, im eigenen Router:** eine WireGuard-Verbindung für ein einzelnes Gerät anlegen. Bei der Fritzbox
   (ab FRITZ!OS 7.50): *Internet › Freigaben › VPN (WireGuard) › Verbindung hinzufügen › Einzelnes Gerät*, Name
   z. B. „Lehrerkalender“. Die angebotene Datei herunterladen.
3. **Lehrkraft, im Lehrerkalender:** *Einstellungen › Konto › Dokumente* öffnen. Bei *Weg zu Paperless* „über
   WireGuard“ wählen, die Datei auswählen und dazu Adresse und Token von Paperless im Heimnetz eintragen, z. B.
   `http://192.168.178.20:8000`. Dann *Verbinden*. Die Karte zeigt danach, wann der letzte Handshake mit dem Router war.

Wie es funktioniert:

- Je Lehrkraft läuft im Container ein eigener kleiner Tunnel (`wireproxy`). Er braucht keine Root-Rechte und keine
  Routen.
- Er gilt nur für die Paperless-Aufrufe dieser Lehrkraft und geht nur nach außen. Aus dem Heimnetz kommt niemand in
  den Container.
- Zwei Lehrkräfte dürfen dasselbe Heimnetz haben, z. B. beide `192.168.178.x`.
- Der Schlüssel liegt verschlüsselt beim Konto. Der Tunnel endet nach 15 Minuten ohne Aufruf.
- Am IONOS-Server ist nichts einzustellen: Die Verbindung geht vom Container nach außen (UDP, über das NAT von vmbr1).

Grenze: Der Router der Lehrkraft muss aus dem Internet erreichbar sein, also eine eigene öffentliche IPv4-Adresse
haben (MyFRITZ-Adresse oder DynDNS). Anschlüsse mit **DS-Lite** (oft Kabel und Glasfaser) haben nur IPv6. Dann meldet
die Karte „keine Antwort vom Router“. Das ließe sich nachrüsten, wenn das interne Netz IPv6 bekommt.

## Weitere DRS-Programme

Für jedes neue Programm:

1. Container im internen Netz anlegen (nächste freie CT-ID und Adresse, z. B. 124 / `10.10.10.24`).
2. Programm installieren; es muss hinter einem Proxy laufen können (HTTP intern, echte Besucheradresse aus
   `X-Forwarded-For`, keine eigene TLS).
3. In Nginx Proxy Manager eine neue Subdomain nach B3 eintragen. DNS muss nicht angefasst werden (der `*`-Eintrag
   gilt schon).
4. Der Container ist automatisch im nächtlichen Backup, wenn der Backup-Job auf *alle* steht.

## Checkliste

- [x] Server bestellt (Standort Deutschland), AVV abgelegt
- [x] Domain bestellt, `*`-Eintrag zeigt auf den Server
- [x] Proxmox läuft, Remote-Konsole (KVM) getestet
- [x] IONOS-Firewall: 80/443 offen, 22 nur von der IP des VPN-Servers
- [x] vmbr1 mit NAT, Proxy-Container erreichbar
- [x] Zugriffsliste `Nur VPN`, Proxy- und Proxmox-Oberfläche über Subdomains, 8006 außen zu, Test mit VPN an/aus
- [x] 2FA für die Proxmox-Oberfläche, SSH nur mit Schlüssel
- [x] Nächtliches Backup auf dem Server läuft, ZIP-Sicherung wird regelmäßig heruntergeladen, Einspielen einmal getestet
- [x] TrackingDRS im Betrieb *Internet* (E1), Zwei-Faktor für alle Lehrkräfte (E2), Umzug nach E3
- [x] Lehrerkalender: Freigabe durch Schulleitung und Datenschutz, Container (F1), Proxy (F2), Umzug (F3)
- [ ] Lehrerkalender: WireGuard für Paperless erlaubt (F4), nur falls Lehrkräfte Paperless zuhause anbinden
