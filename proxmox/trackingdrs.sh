#!/usr/bin/env bash
# TrackingDRS fuer Proxmox VE: Container anlegen und installieren, oder vorhandenen aktualisieren.
# Auf dem Proxmox-Host (Shell des Knotens) als root ausfuehren:
#
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/mgoebel89/TrackingDRS/main/proxmox/trackingdrs.sh)"
#
# Legt einen unprivilegierten LXC mit Ubuntu 24.04 an (Start beim Booten), klont das Repo nach /opt/trackingdrs und
# ruft deploy/install.sh auf. Danach geht es im Browser weiter (https://<container>/einrichtung mit dem
# Einrichtungscode vom Ende dieses Skripts). Richtwerte: 1 Kern, 1 GB RAM, 8 GB Platte.
# Betriebsart "Internet": Container im internen Netz hinter einem Proxy (docs/ionos-server.md), z.B. vmbr1,
# 10.10.10.21/24, Gateway 10.10.10.1, Proxy 10.10.10.10; Richtwerte dann 1 Kern, 512 MB RAM, 10 GB.
# Voraussetzung: das Repo ist oeffentlich (sonst laesst sich das Skript nicht so laden).
set -euo pipefail

ZWEIG="${ZWEIG:-main}"
REPO="https://github.com/mgoebel89/TrackingDRS.git"
TITEL="TrackingDRS"

command -v pct >/dev/null || { echo "Dieses Skript laeuft nur auf einem Proxmox-VE-Host."; exit 1; }
[ "$(id -u)" = 0 ] || { echo "Bitte als root ausfuehren."; exit 1; }

frage() {   # frage <Text> <Vorgabe> -> Eingabe (Abbruch beendet das Skript)
  whiptail --title "$TITEL" --inputbox "$1" 10 72 "$2" 3>&1 1>&2 2>&3 || exit 0
}

aktion=$(whiptail --title "$TITEL" --menu "Was soll passieren?" 13 72 2 \
  neu "Neuen Container anlegen und installieren" \
  update "Vorhandenen Container aktualisieren" 3>&1 1>&2 2>&3) || exit 0

if [ "$aktion" = update ]; then
  ctid=$(frage "Nummer (CT-ID) des Containers mit TrackingDRS:" "")
  pct status "$ctid" >/dev/null 2>&1 || { echo "Container $ctid gibt es nicht."; exit 1; }
  pct exec "$ctid" -- trackingdrs-update
  exit 0
fi

# --- neuer Container ---
ctid=$(frage "Nummer (CT-ID) des neuen Containers:" "$(pvesh get /cluster/nextid)")
name=$(frage "Hostname:" "trackingdrs")
betrieb=$(whiptail --title "$TITEL" --menu "Wo laeuft TrackingDRS?" 14 76 2 \
  schule "Im Schulnetz (eigenes Zertifikat, Zugriff von zuhause ueber VPN)" \
  internet "Im Internet hinter einem Proxy mit eigener Domain (z.B. IONOS)" 3>&1 1>&2 2>&3) || exit 0
installation=""
if [ "$betrieb" = internet ]; then
  domain=$(frage "Adresse (Domain) von TrackingDRS, ohne https://:" "tracking.")
  proxy=$(frage "IP-Adresse des Proxy-Containers (Nginx Proxy Manager):" "10.10.10.10")
  port=$(frage "Port, an den der Proxy weiterleitet:" "8080")
  installation="--internet $domain $proxy $port"
fi
kerne=$(frage "CPU-Kerne:" "1")
ram=$(frage "Arbeitsspeicher in MB:" "$([ "$betrieb" = internet ] && echo 512 || echo 1024)")
platte=$(frage "Festplatte in GB (Fotos und Dokumente brauchen Platz):" "$([ "$betrieb" = internet ] && echo 10 || echo 8)")

speicher=$(pvesm status -content rootdir | awk 'NR>1 {print $1}' | head -1)
speicher=$(frage "Speicher fuer die Container-Festplatte (vorhanden: $(pvesm status -content rootdir | awk 'NR>1 {print $1}' | xargs)):" "$speicher")
vorlagen=$(pvesm status -content vztmpl | awk 'NR>1 {print $1}' | head -1)
vorlagen=$(frage "Speicher fuer die Ubuntu-Vorlage (vorhanden: $(pvesm status -content vztmpl | awk 'NR>1 {print $1}' | xargs)):" "$vorlagen")
if [ "$betrieb" = internet ]; then
  bruecke=$(frage "Netzwerk-Bruecke (internes Netz):" "vmbr1")
  ip=$(frage "IP-Adresse mit Netzmaske im internen Netz:" "10.10.10.21/24")
  gw_vorgabe="10.10.10.1"
else
  bruecke=$(frage "Netzwerk-Bruecke:" "vmbr0")
  ip=$(frage "IP-Adresse mit Netzmaske (z.B. 192.168.7.2/16) oder dhcp:" "dhcp")
  gw_vorgabe=""
fi
netz="name=eth0,bridge=$bruecke,ip=$ip"
dns=""
if [ "$ip" != dhcp ]; then
  gw=$(frage "Gateway:" "$gw_vorgabe")
  [ -n "$gw" ] && netz="$netz,gw=$gw"
  # im internen Netz (Internet-Betrieb) laeuft auf dem Gateway kein DNS-Server: dann einen oeffentlichen vorschlagen
  dns=$(frage "DNS-Server (leer = wie der Proxmox-Host):" "$([ "$betrieb" = internet ] && echo 9.9.9.9 || echo "$gw")")
fi
pw=$(whiptail --title "$TITEL" --passwordbox "Root-Passwort fuer den Container (Konsole):" 10 72 3>&1 1>&2 2>&3) || exit 0
[ -n "$pw" ] || { echo "Ohne Passwort geht es nicht."; exit 1; }

whiptail --title "$TITEL" --yesno "Container $ctid '$name' anlegen?\n\n$kerne Kern(e), $ram MB RAM, $platte GB auf $speicher\nNetz: $netz\nBetrieb: $betrieb ${domain:+(https://$domain, Proxy $proxy:$port)}\n\nDanach wird TrackingDRS installiert (dauert einige Minuten)." 15 76 || exit 0

echo "==> Ubuntu-24.04-Vorlage"
pveam update >/dev/null
# nur die Vorlage fuer den Prozessor des Hosts (die Liste enthaelt auch arm64; die falsche startet mit "Exec format error")
arch=$(dpkg --print-architecture)
vorlage=$(pveam available --section system | awk -v a="_${arch}." '/ubuntu-24\.04-standard/ && index($2, a) {print $2}' | sort -V | tail -1)
[ -n "$vorlage" ] || { echo "Keine Ubuntu-24.04-Vorlage gefunden."; exit 1; }
pveam list "$vorlagen" | grep -q "$vorlage" || pveam download "$vorlagen" "$vorlage"

echo "==> Container $ctid anlegen"
pct create "$ctid" "$vorlagen:vztmpl/$vorlage" --hostname "$name" --cores "$kerne" --memory "$ram" --swap 512 \
  --rootfs "$speicher:$platte" --net0 "$netz" ${dns:+--nameserver "$dns"} --unprivileged 1 --features nesting=1 \
  --onboot 1 --ostype ubuntu --password "$pw" --description "TrackingDRS, https://github.com/mgoebel89/TrackingDRS"
pct start "$ctid"

echo "==> Warte auf Netzwerk"
for _ in $(seq 1 60); do
  pct exec "$ctid" -- getent hosts github.com >/dev/null 2>&1 && break
  sleep 2
done
pct exec "$ctid" -- getent hosts github.com >/dev/null || { echo "Container hat kein Internet (DNS/Gateway pruefen)."; exit 1; }

echo "==> Installation im Container"
pct exec "$ctid" -- bash -c "export DEBIAN_FRONTEND=noninteractive; apt-get update -q >/dev/null &&
  apt-get install -y -q git ca-certificates >/dev/null &&
  git clone -q --branch '$ZWEIG' '$REPO' /opt/trackingdrs && bash /opt/trackingdrs/deploy/install.sh $installation"

cat <<TEXT

Fertig. Container $ctid ($name). Die Adresse und den Einrichtungscode zeigt die Ausgabe oben.
  Einrichtungscode vergessen: in der Konsole des Containers  trackingdrs einrichtungscode
  Update spaeter: dieses Skript erneut starten und "aktualisieren" waehlen, oder im Container: trackingdrs-update
TEXT
if [ "$betrieb" = internet ]; then
  cat <<TEXT
  Jetzt im Nginx Proxy Manager einen Proxy Host anlegen: $domain -> http://${ip%/*}:$port
  (SSL: Let's Encrypt, Force SSL, HTTP/2, HSTS; unter Advanced: client_max_body_size 30m;)
  Danach https://$domain/einrichtung oeffnen. Auf den Container kommst du mit: pct enter $ctid
TEXT
fi
