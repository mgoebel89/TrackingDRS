#!/bin/bash
# TrackingDRS im Container installieren oder aktualisieren (Ubuntu 24.04 / Debian 12). Als root aus dem Repo-Ordner:
#
#   git clone https://github.com/mgoebel89/TrackingDRS /opt/trackingdrs && bash /opt/trackingdrs/deploy/install.sh
#
# Legt den Systembenutzer trackingdrs an, Daten in /var/lib/trackingdrs (Datenbank, Zertifikate, spaeter Fotos),
# Dienste: trackingdrs (Webseite 80/443), trackingdrs-tls.timer (Zertifikat), trackingdrs-firewall (nur 22/80/443),
# trackingdrs-update-pruefen.timer/.path und trackingdrs-update-ausfuehren.path (Update aus dem Lehrerbereich),
# trackingdrs-sperrtest.timer (taeglicher Sperrtest, nur mit VPN), trackingdrs-vpn-anfrage.path (VPN aus dem Lehrerbereich),
# trackingdrs-wiederherstellen.path (Sicherung einspielen aus den Einstellungen).
# Befehle danach: trackingdrs (Konsole, z.B. trackingdrs einrichtungscode), trackingdrs-update.
#
# Betriebsart (bleibt bei Updates, die install.sh ohne Angaben aufrufen, wie sie ist):
#   install.sh                                         wie bisher eingestellt; beim ersten Mal: Schule
#   install.sh --schule                                Schulnetz: eigenes Zertifikat (CA), Ports 80/443, VPN moeglich
#   install.sh --internet <domain> <proxy-ip> [port]   im Internet hinter einem Proxy (docs/ionos-server.md), z.B.
#                                                      install.sh --internet tracking.example.de 10.10.10.10 8080
#     Der Proxy macht HTTPS (Let's Encrypt) und leitet an http://<container>:<port> weiter (Vorgabe 8080). Nur er
#     kommt herein, Lehrkraefte brauchen die Zwei-Faktor-Anmeldung, kein eigenes Zertifikat, kein VPN, kein SSH.
#     Einstellungen in /etc/trackingdrs/betrieb.env.
set -euo pipefail
ZIEL=/opt/trackingdrs
DATEN=/var/lib/trackingdrs
BETRIEB=/etc/trackingdrs/betrieb.env

cd "$(dirname "$(readlink -f "$0")")/.."
[ "$(pwd)" = "$ZIEL" ] || { echo "Bitte aus $ZIEL aufrufen (git clone ... $ZIEL)."; exit 1; }
[ "$(id -u)" = 0 ] || { echo "Bitte als root ausfuehren."; exit 1; }

case "${1:-}" in
  --internet)
    domain=$(echo "${2:-}" | tr 'A-Z' 'a-z'); proxy="${3:-}"; port="${4:-8080}"
    [[ $domain =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] \
      || { echo "Bitte die Adresse angeben, z.B. --internet tracking.example.de 10.10.10.10"; exit 1; }
    for a in ${proxy//,/ }; do
      [[ $a =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || { echo "Proxy-Adresse $a ist keine IPv4-Adresse."; exit 1; }
    done
    [ -n "$proxy" ] || { echo "Bitte die Adresse des Proxys angeben, z.B. 10.10.10.10"; exit 1; }
    [[ $port =~ ^[0-9]+$ ]] && [ "$port" -ge 1024 ] && [ "$port" -le 65535 ] || { echo "Port muss zwischen 1024 und 65535 liegen."; exit 1; }
    install -d -o root -g root -m 755 /etc/trackingdrs
    printf 'TRACKINGDRS_PROXY=%s\nTRACKINGDRS_DOMAIN=%s\nTRACKINGDRS_HTTP_PORT=%s\n' "$proxy" "$domain" "$port" > "$BETRIEB"
    chmod 644 "$BETRIEB"
    ;;
  --schule) rm -f "$BETRIEB" ;;
  "") ;;
  *) echo "Unbekannte Angabe: $1 (siehe Kopf von deploy/install.sh)"; exit 1 ;;
esac
INTERNET=""; PROXY=""; DOMAIN=""; PORT=""
if [ -s "$BETRIEB" ]; then
  PROXY=$(sed -n 's/^TRACKINGDRS_PROXY=//p' "$BETRIEB"); DOMAIN=$(sed -n 's/^TRACKINGDRS_DOMAIN=//p' "$BETRIEB")
  PORT=$(sed -n 's/^TRACKINGDRS_HTTP_PORT=//p' "$BETRIEB"); [ -n "$PROXY" ] && INTERNET=1
fi

echo "==> Pakete"
fehlt=""
for befehl in python3 openssl nft git; do command -v "$befehl" >/dev/null || fehlt=1; done
[ -e /usr/share/zoneinfo/Europe/Berlin ] || fehlt=1
python3 -c 'import icalendar, recurring_ical_events' 2>/dev/null || fehlt=1   # Kalender-Abos (ICS)
if [ -n "$fehlt" ]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q >/dev/null
  apt-get install -y -q python3 openssl nftables git ca-certificates tzdata python3-icalendar \
    python3-recurring-ical-events >/dev/null
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "TrackingDRS braucht Python 3.11 oder neuer."; exit 1; }

echo "==> Benutzer und Ordner"
id trackingdrs >/dev/null 2>&1 || useradd --system --home-dir "$DATEN" --shell /usr/sbin/nologin trackingdrs
install -d -o trackingdrs -g trackingdrs -m 750 "$DATEN" "$DATEN/update" "$DATEN/sicherungen" "$DATEN/vpn" "$DATEN/wiederherstellung"
# Ergebnisse von Update, Sperrtest und Einspielen: gehoeren root, fuer den Webdienst nur lesbar
install -d -o root -g root -m 755 /var/lib/trackingdrs-update /var/lib/trackingdrs-vpn /var/lib/trackingdrs-wiederherstellung
find "$DATEN" -maxdepth 1 -name 'trackingdrs.sqlite*' -exec chmod 640 {} +
install -d -o root -g root -m 755 /etc/trackingdrs
# der Code gehoert root: der Webdienst kann ihn nicht veraendern
chown -R root:root "$ZIEL"
chmod -R go-w "$ZIEL"

echo "==> Befehle, Dienste, Firewall"
install -o root -g root -m 755 deploy/tls.sh /usr/local/sbin/trackingdrs-tls
install -o root -g root -m 755 deploy/update.sh /usr/local/sbin/trackingdrs-update
install -o root -g root -m 755 deploy/selbstupdate.sh /usr/local/sbin/trackingdrs-selbstupdate
install -o root -g root -m 755 deploy/vpn.sh /usr/local/sbin/trackingdrs-vpn
install -o root -g root -m 755 deploy/wiederherstellen.sh /usr/local/sbin/trackingdrs-wiederherstellen
install -o root -g root -m 755 deploy/trackingdrs-cli.sh /usr/local/bin/trackingdrs
if [ -n "$INTERNET" ]; then
  sed -e "s/@PROXY@/${PROXY//,/, }/" -e "s/@PORT@/$PORT/" deploy/firewall-internet.nft > /etc/trackingdrs/firewall.nft
  chmod 644 /etc/trackingdrs/firewall.nft
  UPDATE_EINHEITEN="trackingdrs-update-pruefen.path trackingdrs-update-pruefen.timer trackingdrs-update-ausfuehren.path trackingdrs-wiederherstellen.path"
  NUR_SCHULE="trackingdrs-tls.timer trackingdrs-sperrtest.timer trackingdrs-vpn-anfrage.path"
else
  install -o root -g root -m 644 deploy/firewall.nft /etc/trackingdrs/firewall.nft
  UPDATE_EINHEITEN="trackingdrs-update-pruefen.path trackingdrs-update-pruefen.timer trackingdrs-update-ausfuehren.path trackingdrs-sperrtest.timer trackingdrs-vpn-anfrage.path trackingdrs-tls.timer trackingdrs-wiederherstellen.path"
  NUR_SCHULE=""
fi
for einheit in trackingdrs.service trackingdrs-tls.service trackingdrs-tls.timer trackingdrs-firewall.service \
    trackingdrs-update-pruefen.service trackingdrs-update-ausfuehren.service trackingdrs-sperrtest.service trackingdrs-vpn-anfrage.service \
    trackingdrs-update-pruefen.path trackingdrs-update-pruefen.timer trackingdrs-update-ausfuehren.path trackingdrs-sperrtest.timer \
    trackingdrs-vpn-anfrage.path trackingdrs-wiederherstellen.service trackingdrs-wiederherstellen.path; do
  install -o root -g root -m 644 "deploy/$einheit" "/etc/systemd/system/$einheit"
done
systemctl daemon-reload
[ -n "$INTERNET" ] || /usr/local/sbin/trackingdrs-tls
# was es nur in der Schule gibt (eigenes Zertifikat, VPN), im Internet ausschalten
[ -z "$NUR_SCHULE" ] || systemctl disable -q --now $NUR_SCHULE 2>/dev/null || true
systemctl enable -q trackingdrs-firewall.service trackingdrs.service $UPDATE_EINHEITEN
systemctl restart trackingdrs-firewall.service   # Regeln neu laden (auch nach einem Update)
systemctl start $UPDATE_EINHEITEN
systemctl restart trackingdrs.service

for _ in $(seq 1 20); do
  systemctl is-active --quiet trackingdrs.service && PORT="$PORT" python3 - 2>/dev/null <<'PRUEFEN' && break
import os, ssl, urllib.request
if os.environ.get("PORT"):   # im Internet: HTTP hinter dem Proxy
    urllib.request.urlopen("http://127.0.0.1:%s/api/status" % os.environ["PORT"], timeout=3).read()
else:
    kontext = ssl.create_default_context(cafile="/var/lib/trackingdrs/tls/ca.crt")
    kontext.check_hostname = False
    urllib.request.urlopen("https://127.0.0.1/api/status", context=kontext, timeout=3).read()
PRUEFEN
  sleep 1
done
if ! systemctl is-active --quiet trackingdrs.service; then
  journalctl -u trackingdrs.service -n 30 --no-pager
  echo "Der Dienst trackingdrs laeuft nicht (siehe oben)."
  exit 1
fi

# einmal nach einer neueren Version suchen (im Hintergrund, damit die Einstellungen gleich den Stand zeigen)
systemctl start --no-block trackingdrs-update-pruefen.service

ip=$(hostname -I | awk '{print $1}')
code=$(/usr/local/bin/trackingdrs einrichtungscode 2>/dev/null || true)
echo
if [ -n "$INTERNET" ]; then
  echo "TrackingDRS laeuft hinter dem Proxy: https://$DOMAIN"
  echo "  Im Proxy (Nginx Proxy Manager) eintragen: $DOMAIN -> http://$ip:$PORT (mit Let's-Encrypt-Zertifikat, Force SSL)"
  echo "  Herein darf nur: $PROXY"
  basis="https://$DOMAIN"
else
  echo "TrackingDRS laeuft: https://$ip"
  echo "  Stammzertifikat fuer die Geraete: http://$ip/ca.crt"
  basis="https://$ip"
fi
if [ -n "$code" ] && [ "${code#Die Einrichtung}" = "$code" ]; then
  echo "  Erstes Admin-Konto anlegen: $basis/einrichtung   Einrichtungscode: $code"
fi
