# TrackingDRS

Projektarbeit im Blick: ein Container für die Schule, der das Tracking-Sheet, die Besprechungen und die Anfragen eines
Schülerprojekts zusammenführt, von der ersten Idee bis zum Demonstrator. Entwickelt für die Mechatronik an der
David-Roentgen-Schule Neuwied.

Jede Eingabe ist ein Eintrag mit Zeitstempel. Raster, Ampeln, Versionen und die Kurzzusammenfassung für die
Besprechung werden daraus berechnet.

## Stand

| Stufe | Inhalt | Stand |
|---|---|---|
| A | Grundgerüst: Installation, Lehrkraft-Konten, HTTPS, Firewall, Projekte, Teams, Team-Link, Standardvorlage | fertig |
| B | Tracking-Sheet: Raster mit Plan und Ampel, Verantwortliche, Meilensteine, Basisplan, Vergleich, Handyansicht „Diese Woche“, Schul-Logo | fertig (Versionen zum Buchungsschluss kommen mit C) |
| C1 | Projektzeiten als Regeln (Wochentag, jede/gerade/ungerade KW), Ferien, Ausfälle, einzelne Tage anpassen, Termine buchen und umbuchen bis zum Buchungsschluss, Version zum Buchungsschluss, Häkchen „erledigt“, Warnungen, Team-Links über HTTP | fertig |
| C2 | Cockpit (Handlungsbedarf, zwei Wochen, Projektkarten, Ampel-Matrix), Kalender (Monat, Halbjahr), Aktivitäten, Dienstkalender je Lehrkraft und Schulkalender (Ferien) als ICS-Abo | fertig |
| D1 | Besprechung: Vorbereitung des Teams (Stand, Fragen, Themen, Ideen), Kurzzusammenfassung ohne KI, Lehrernotizen, Ergebnis (Absprachen, Aufträge mit Frist, Meilensteine), Abschließen mit Protokoll, Aufträge abhaken, Warnung „Auftrag überfällig“ | fertig |
| D2 | Besprechungstafel (Smartboard): Zonen, Stift mit Druckstufen, Radierer, Post-its ziehen (in Ergebnis-Zonen werden sie zu Absprache, Auftrag, Meilenstein), live von Schülergeräten (Post-its, Fotos), Fenster auf dem zweiten Bildschirm, beim Abschließen eingefroren | fertig |
| E | Anfragen (Rückfrage, auch über die Tafel; Material ausleihen; Abnahme mit Foto) mit Status und Verlauf; Bestellliste: sammeln, im Einreichfenster einreichen (auch Sonderfenster), Prüfung je Position (bestellen, SchulLager, Firma, ersetzen, ablehnen), Status bis ausgegeben, Sammelbestellung je Lieferant als CSV und Druckansicht | fertig |
| E+ | Anfragen als Vorgänge mit Gesprächsverlauf: Nachrichten von Team und Lehrkraft, interne Notizen, Ereignisse; Status offen / in Bearbeitung / erledigt, Übernehmen, Ungelesen-Zähler; Eingang für Lehrkräfte; Bestelllisten als Vorgang | fertig |
| F | Fotos vom Aufbau (Team und Lehrkraft), Mindmap als Bild oder PDF (seit 0.22.0 Lastenheft, Stufe T), private Lehrernotizen, eigene Projektvorlagen, Excel-Export (.xlsx) im Sheet-Layout, Projektbericht als Druckansicht (PDF) mit Tafeln, Archiv nach Schuljahr, endgültig löschen, ZIP-Sicherung | fertig |
| G | WireGuard-Anbindung (Zugriff von zuhause): Einrichtung im Lehrerbereich (Werte oder Client-Datei), Sperre auf dem VPS, täglicher Sperrtest; Probelauf | gebaut, Probelauf offen |
| I | Überarbeitung nach dem ersten Test (Konzept Fassung 13): „Tätigkeit“ statt „Aufgabe“; Lehrerbereich für alle Teilnehmer des VPN (auch Heimnetz mit 192.168er-Adressen); Anfragen mit großen Reitern, Statuskarte zum Einreichfenster, drei Ständen, zuständiger Lehrkraft und Bestellprüfung per Auswahlliste mit Firma-Frage ans Team; Projekttage als Wochenansicht, Termin buchen im Fenster; Tafel mit neuer Werkzeugleiste, Textmarker, haftenden Pfeilen, Stickern, Rahmen (als Ergebnis mit Bild, wandern mit) und Wiederholen; PDF und PNG nach der Besprechung | fertig (0.10.6) |
| J | Zweite Überarbeitung (Konzept Fassung 14): Bestellung als eigener Reiter (Team, Projektseite, Menüpunkt), Einreichen ohne Anfrage; Reiter „Fotos“ entfällt (Foto an die Tafel bleibt); Besprechung beim Team mit vier Kacheln und geführten Fenstern; Hilfe-Knopf je Team mit Hilfe-Reihe im Cockpit; gemeinsame Lehrernotizen als Zeitstrahl (Überschrift, Normal/Dringend, Projekt freiwillig); Oberpunkte des Sheets je Projekt änderbar; Team öffnet erledigte Anfragen mit Grund wieder | fertig (0.12.0) |
| K | Projekttag ohne Besprechung: einzelner Tag (Tag-Dialog in der Wochenansicht) oder Zeitraum je Klasse; das Projekt läuft (Ampeln, Version zum Buchungsschluss), gebuchte Termine werden mit Vorschau abgesagt, das Team sieht „Besprechung entfällt“ und bucht die nächste Woche, Einträge für die Besprechung wandern in die nächste | fertig (0.13.0) |
| L | Team darf die Oberpunkte selbst ändern (je Projekt sperrbar, im Verlauf sichtbar); Team-Ansicht barrierefreier (Tracking-Sheet per Tastatur mit Ansage für Screenreader, Ampel gestreift/kariert statt nur Farbe, beschriftete Knöpfe und Zähler, Sprunglink, Bildansicht mit Esc); Anleitungen für Teams (`/anleitung`) und Lehrkräfte (`/anleitung/lehrkraft`) ohne Anmeldung: Bildschirmfotos mit Punkten, Vorlesen, Schriftgröße, Zeilenabstand, Kontrast, gut lesbare Schrift, QR-Code fürs Handy, „So geht …“ an jedem Team-Reiter | fertig (0.14.0) |
| M | Dokumente für die Teams (Datenblätter, Anleitungen, CAD bis 20 MB; Lehrkraft lädt hoch, ein Dokument für mehrere Projekte, Team lädt im Reiter „Projekt“ herunter); Besprechung je Projektzeit Pflicht, freiwillig oder keine, einzelne Tage umstellbar (freiwillig: buchen ja, Warnung nein); Tracking-Sheet umschaltbar zwischen Kalenderwochen und einer Spalte je Projekttag (Ferien als eigene Spalte dazwischen); Umschalter mit deutlich markierter Wahl | fertig (0.15.1) |
| N | Betrieb im Internet hinter einem Proxy mit eigener Domain (`install.sh --internet`, Proxmox-Skript fragt die Betriebsart): HTTPS über den Proxy (Let's Encrypt), nur der Proxy darf in den Container, Besucheradresse aus `X-Forwarded-For`, Team-Links über dieselbe https-Adresse; Zwei-Faktor-Anmeldung für Lehrkräfte (Authenticator-App, zehn Wiederherstellungscodes, im Internet Pflicht, in der Schule freiwillig, Admin kann zurücksetzen); Anleitung für einen IONOS-Server | fertig (0.16.0) |
| O | Besprechung wieder aufnehmen: die Lehrkraft öffnet die zuletzt abgeschlossene Besprechung noch einmal, ergänzt Ergebnis, Notizen und Tafel und schließt erneut ab (Vermerk „nachträglich ergänzt“, das Team sieht bis dahin das bisherige Protokoll); die Kurzzusammenfassung von damals steht für Lehrkräfte im Protokoll | fertig (0.17.0) |
| P | Sicherung einspielen in den Einstellungen (wie im Lehrerkalender MT): ZIP hochladen (in Stücken, passt durch jeden Proxy), Prüfung mit Übersicht (Konten, Projekte, Teammitglieder, Dateien, letzte Änderung), Bestätigung mit Passwort; der Dienst sichert den jetzigen Stand und tauscht Datenbank, Fotos, Dokumente und Logo aus; dazu `trackingdrs-wiederherstellen <zip>` auf der Konsole | fertig (0.18.0) |
| Q | Hauptbetreuung je Projekt: betreuen mehrere Lehrkräfte ein Projekt (jede mit eigenen Projektzeiten), ist die Pflicht-Besprechung nur bei der Hauptbetreuung; hat sie in einer Woche keine Besprechung (Ausfall, Rhythmus, ohne Besprechung), dürfen die Teams freiwillig bei den anderen buchen. Ohne Hauptbetreuung wie bisher (Migration 21) | fertig (0.19.0) |
| R | Gruppen-Passwort je Projekt (optional, ein Passwort je Team): von der Lehrkraft unter „Projekt & Team“ vergeben, angesehen, geändert oder entfernt; ohne Anmeldung zeigt der Team-Link nur die Passwort-Abfrage; „angemeldet bleiben“ 30 Tage, sonst bis der Browser zu ist (höchstens 12 Stunden); Ändern/Entfernen meldet alle Geräte der Gruppe ab; Sperre nach Fehlversuchen je Rechner und Projekt; betreuende Lehrkraft kommt mit ihrer Anmeldung hinein; kein zweiter Faktor (Migration 22) | fertig (0.20.0) |
| R1 | Tracking-Sheet: Klick auf den Namen einer Tätigkeit zeigt wieder deren Details (sprang zur ersten Tätigkeit zurück, dadurch war „Verwerfen“ nicht zu finden); am Tablet/Handy scrollt der Klick zu den Details; das Team darf jetzt auch Vorgaben der Lehrkraft verwerfen (umbenennen weiterhin nicht) | fertig (0.20.1) |
| R2 | Tracking-Sheet: verworfene Tätigkeiten ein- und ausblenden (Knopf „Verworfene zeigen (n)“ / „Verworfene ausblenden“, je Gerät gemerkt; Team: ausgeblendet, Lehrkraft: sichtbar); eine gerade verworfene bleibt stehen, bis etwas anderes gewählt wird | fertig (0.20.2) |
| R3 | Sperre nach falschen Passwörtern je Adresse **und** Kürzel statt nur je Adresse: aus einer Schule kommen im Internet alle mit derselben Adresse, Tippfehler einer Lehrkraft sperren die anderen nicht mehr aus; wer viele Kürzel durchprobiert, wird nach 25 Fehlern je Adresse gebremst. docs/ionos-server.md: Teil F Lehrerkalender MT (Internetbetrieb, WireGuard je Lehrkraft für Paperless) | fertig (0.20.3) |
| S | Tags je Projekt (frei, Komma-getrennt, höchstens 8; Vorschläge aus vorhandenen Tags) und Hauptbetreuung als ★-Chip auf Projektkarten, Ampel-Matrix und Projektkopf; Filter nach Tag und „★ Meine Hauptbetreuung“ in Cockpit, Kalender, Aktivitäten und Projektübersicht; Testprojekte: funktionieren normal, sind im Cockpit, Kalender und bei den Aktivitäten ausgeblendet (einblendbar), ohne Warnungen und Handlungsbedarf und zählen nicht in der Sammelbestellung. Jede betreuende Lehrkraft setzt beides unter „Bearbeiten“ (Migration 23, nur neue Spalte und Tabelle) | fertig (0.21.0) |
| S1 | Tracking-Sheet: rote Ampel wieder sichtbar (seit 0.14.0 zeigte der Browser bei Rot keine Farbe, weil die Farbe in der falschen Ebene der CSS-Regel stand); neue Tätigkeit nur mit Verantwortlichem, sobald das Team Mitglieder hat (Auswahl im Dialog, Pflicht auch auf dem Server; vorhandene Tätigkeiten bleiben, wie sie sind) | fertig (0.21.1) |
| S2 | Mehrere betreuende Lehrkräfte: Hat die gewählte Hauptbetreuung keine Projektzeit für die Klasse des Projekts, wurde sie bisher still übergangen (die Teams buchten bei allen). Jetzt gibt es dazu eine Warnung im Projekt und im Cockpit (nur Lehrkräfte) und einen Hinweis im Dialog „Bearbeiten“. Bei den Besprechungsterminen sieht eine Lehrkraft den Teamnamen nur bei Projekten, die sie selbst betreut, sonst „belegt“ | fertig (0.21.2) |
| S3 | Hauptbetreuung streng: Die Teams buchen Besprechungen nur noch bei ihrer Hauptbetreuung. Hat sie in einer Woche keinen Termin (Rhythmus, Ausfall, ohne Besprechung), ist die Woche für das Team ohne Besprechung („Besprechung nur bei TS, diese Woche keine“), statt wie bisher freiwillig bei den anderen betreuenden Lehrkräften. Schon gebuchte Ausweich-Termine bleiben bestehen | fertig (0.21.3) |
| T | Lastenheft statt Mindmap (Reiter „Projekt“): die Lehrkraft lädt es als PDF oder Office-Datei (docx, doc, odt, rtf, bis 20 MB) hoch, jedes Hochladen ist eine neue Version (1, 2, 3 …); das Team sieht die neueste mit Nummer und Datum, „neu“ (auch als Hinweis in der Übersicht), bis es sie geöffnet hat, darunter die älteren Versionen zum Herunterladen; jede Version umbenennen (der Name ist der Dateiname beim Herunterladen) und löschen (nur ausgeblendet, Datei bleibt, „Gelöschte Versionen“ › Zurückholen); beim Update wurde die bisherige Mindmap jedes Projekts unter ihrem Namen Version 1 (Bilder bleiben ansehbar, neu nur PDF/Office; Migration 24, rein ergänzend). Vertraute Geräte wie im Lehrerkalender: beim Code „Diesem Gerät 30 Tage vertrauen“, dann reicht dort 30 Tage lang das Passwort (ab der Code-Eingabe, ohne Verlängerung; eigenes Cookie je Konto, in der Datenbank nur die Prüfsumme, Migration 25); erlischt bei Passwortwechsel, Sperre, neuem Handy, Aus- oder Zurücksetzen der Zwei-Faktor-Anmeldung; Liste unter „Mein Konto“ mit „dieses Gerät“, einzeln oder alle vergessen. Als App am PC und Handy: Web-App-Beschreibung (Manifest) für den Lehrerbereich mit Symbol (auch 512 px und maskierbar), eigenes Fenster, Schnellzugriffe Cockpit, Termine, Anfragen, Bestellung, siehe „Als App installieren“ | gebaut (0.22.0) |
| T1 | Besprechung aufgeräumt: In der Zone „Seit letztem Mal“ der Tafel stehen nur noch die vorbereiteten Fragen, Themen und Post-its des Teams, gelbe und rote Tätigkeiten mit Problem und Maßnahme und die offenen Aufträge. Die einzelnen Änderungen am Tracking-Sheet stehen weder an der Tafel noch in der Kurzzusammenfassung oder im PDF; Fragen, die schon zwischen zwei Besprechungen erledigt wurden, kommen nicht mehr an die Tafel (an der Tafel geklärte bleiben durchgestrichen stehen) | fertig (0.22.1) |
| T2 | Formatierter Text: Post-its, Besprechung, Anfragen und Bericht kennen Zeilenumbrüche, **fett**, *kursiv*, ~~durchgestrichen~~, ==Textmarker==, Aufzählung, Nummern und Abhakliste (- [ ] / - [x]); eine kleine Leiste im DRS-Stil über jedem Textfeld setzt die Zeichen, „Vorschau“ zeigt das Ergebnis. Gespeichert wird der Text, wie er eingegeben wurde (alte Einträge bleiben unverändert). Post-its zeigen höchstens sechs Zeilen, danach „… mehr“; Tafelbild und Protokoll-PDF übernehmen die Formatierung, Warnungen und Meilenstein-Titel bekommen Klartext | fertig (0.23.0) |
| T3 | Post-its bearbeiten: Die Lehrkraft ändert jedes Post-it (Tafel: antippen → „✎ Bearbeiten“, Besprechungsseite: Stift), bei Aufträgen auch Frist und Verantwortlich, bei Meilensteinen den Namen auch im Sheet (Migration 26: eintrag.meilenstein_id). Problem-Post-its ändern Problem, Maßnahme und Verantwortlich im Sheet des Teams – einzige Ausnahme vom Nur-Lesen: es kommt eine neue Problemzeile dazu, die alte bleibt unverändert als „frühere Fassung“ und im Verlauf; Platz, Rahmen, Sticker und Pfeile an der Tafel wandern mit. Das Team ändert eigene offene Fragen, Themen und Ideen, bis ihre Besprechung abgeschlossen ist. Kästchen von Abhaklisten lassen sich direkt antippen (Lehrkraft überall, Team in Aufträgen und eigenen offenen Einträgen). Alles mit altem Stand im Verlauf | fertig (0.24.0) |
| T4 | Antwort und Anfrage am Post-it: Die Lehrkraft antwortet kurz direkt am Post-it („GOB: …“; Tafel: antippen → „Antworten“, Besprechungsseite: Sprechblase) – je Lehrkraft eine, änderbar, leer = zurückgenommen, jede Fassung bleibt (Migration 27: Tabelle postit_antwort, nur Anhängen). Geht an allen Post-its, auch an Problemen; dort steht sie zusätzlich im Sheet unter den Problemen. Das Team antwortet dort nicht, sondern startet wie die Lehrkraft eine Anfrage aus dem Post-it (Umschlag-Knopf): eine Rückfrage mit Herkunft (anfrage.herkunft, anfrage.angelegt_von), bei der Lehrkraft gleich in Bearbeitung und für das Team ungelesen. Das Post-it zeigt eine Plakette mit dem Stand (neu / läuft / erledigt), die in den Vorgang führt; ist der Vorgang erledigt, gilt eine Frage, ein Thema oder eine Idee als geklärt (Aufträge bleiben offen, Zurückziehen klärt nichts). Post-its, die nur vorläufig platziert sind, weichen aus, wenn ein Post-it darüber durch eine Antwort wächst | fertig (0.25.0) |
| T5 | Nachricht der Lehrkraft an Teams: Im Eingang „Nachricht an Teams“ mit Art Hinweis (blau), Frage an euch (violett) oder Wichtig (rot), Empfänger per Haken oder „ganze Klasse“ (nur betreute, nicht archivierte Projekte). Jedes Team bekommt einen eigenen Vorgang (Rückfrage mit anfrage.mitteilung, gemeinsame anfrage.gruppe; Migration 28, nur neue Spalten), die Lehrkraft ist zuständig. Beim Team steht die Nachricht als farbiger Balken ganz oben auf der Startseite (über den Warnungen, live über den Zähler), bis es bestätigt: Hinweis „Gelesen“, Wichtig „Verstanden“ (anfrage.bestaetigt, Vorgang erledigt, meldet der Lehrkraft nichts), eine Frage nur mit Antwort (bleibt in Bearbeitung, die Antwort ist für die Lehrkraft neu). Erledigt die Lehrkraft den Vorgang, verschwindet der Balken auch. Im Vorgang zeigt „Gesendet an …“ je Team offen / geöffnet / gelesen bzw. verstanden / beantwortet. Verlauf: Beginn durch die Lehrkraft statt „Team hat die Anfrage gestellt“ (auch für Anfragen aus einem Post-it) | fertig (0.26.0) |
| T6 | Zusatzbesprechung (anfangs „Online-Besprechung“, ab 0.27.2 umbenannt): Jede betreuende Lehrkraft legt für ein Team jederzeit einen zusätzlichen Besprechungstermin an, auch außerhalb der Projekttage (Projekt › Übersicht › „+ Zusatzbesprechung“), wahlweise mit Link (nur https, z. B. Teams). Sie ist eine eigene Besprechung mit eigener Tafel, Kurzzusammenfassung und eigenem Protokoll; die Wochenbesprechung bleibt, das Team bucht weiter nur zu den Projektzeiten. Das Team sieht Termin und Knopf „Zur Online-Besprechung“ in Übersicht und Reiter „Besprechung“, die Tafel zeigt den Link ebenfalls. Aktuell ist der früheste offene Termin, gebucht oder online; Protokolle und „seit letztem Mal“ richten sich nach dem tatsächlichen Zeitpunkt. Verschieben (was an der Besprechung hängt, zieht mit) und Absagen (nur ohne Ergebnis) bis zum Abschluss; im Kalender und auf der Projektkarte als Zusatzbesprechung (Migration 29; intern weiter sondertermin/online) | fertig (0.27.0) |
| T7 | Menü im Lehrerbereich mit eigenem Abschnitt „Admin“ (Lehrkräfte, Einstellungen) wie im Lehrerkalender; Lehrkräfte ohne Admin-Rechte sehen ihn nicht, am Handy trennt ihn ein Strich | fertig (0.28.0) |
| T8 | Anhänge an Anfragen: „📎 Anhang“ im Antwortfeld (Lehrkraft und Team), bei „Nachricht an Teams“ und bei neuen Anfragen des Teams. Fotos werden verkleinert und erscheinen im Verlauf (Spalte bild), andere Dateien (Typen wie bei den Dokumenten, bis 20 MB) liegen einmal in bilder/<name>.dok und sind im Verlauf und im Balken der Startseite zum Herunterladen verlinkt; eine Nachricht an mehrere Teams teilt sich eine Datei. Anhänge interner Notizen bekommt das Team nicht. Dazu blendet die Lehrkraft die Wochen-Warnungen „Kein Besprechungstermin gebucht“ und „ohne Ampel zum Buchungsschluss“ mit „✓ Erledigt“ für alle aus (Ereignis im Verlauf). Migration 30: Tabellen anhang und warnung_erledigt, Spalten anhang_id an nachricht und anfrage, nur ergänzend | fertig (0.29.0) |
| T9 | Verlauf je Woche zusammengefasst: im Reiter „Projekt & Team“ ganz unten (nach Lastenheft, Dokumente, Lehrernotizen), neueste Woche aufgeklappt, je Bereich eine Zeile mit Zahlen (Ampeln nach Farbe, Post-its nach Art, Anfragen, Bestellentscheidungen …), Einzelereignisse aufklappbar, stille Wochen mit „keine Einträge“ oder dem Ferien-Namen. „Verlauf (PDF)“ (A4 quer, ohne Zusatzpakete wie das Besprechungsprotokoll) mit Haken „mit allen Einzelereignissen“; der Projektbericht zeigt den Verlauf ebenfalls zusammengefasst. Texte in app/verlauf.py (gleiche Arten wie T.verlaufText, per Test abgeglichen); keine Migration | fertig (0.30.0) |
| T10 | Installierte Web-App: PDFs (Verlauf, Besprechungsprotokoll) öffnen in einem eigenen Fenster statt im App-Fenster (dort schließen, `?ansehen=1` = inline, Fallback Download); Projektbericht mit Knopf „Schließen“; Knopf ⟳ „Seite neu laden“ neben „Abmelden“, nur in der installierten App sichtbar (wie im Lehrerkalender). 0.30.2: Fenster geht direkt beim Tippen auf (Safari/iPhone/iPad sperrt es sonst), Rückfall ist ein Knopf „PDF öffnen“ (echter Link) statt eines Downloads | fertig (0.30.2) |
| T11 | PDF als Ebene in der App statt im neuen Fenster (ein Fenster der installierten App hat auf keinem Gerät Zurück/Schließen): „✕ Schließen“ oben, am PC der PDF-Betrachter im Rahmen (nur `?ansehen=1` darf mit `X-Frame-Options: SAMEORIGIN`/`frame-ancestors 'self'` eingebettet werden, alles andere bleibt DENY), am Handy/Tablet „Teilen / Sichern“ (Web Share mit Datei) bzw. „Herunterladen“ (nicht iOS) | fertig (0.30.3) |
| T12 | Lehrkraft bereitet die Besprechung vor: Im Reiter „Besprechung“ unter „Fragen, Themen und Ideen“ die Knöpfe „+ Frage“, „+ Thema“, „+ Idee“. Fragen und Themen stehen an der Tafel links („Seit letztem Mal“), Ideen in der Mitte. Überall erkennbar als von der Lehrkraft: an der Tafel blauer Streifen links, Kürzel neben der Art und „Lehrkraft GOB“ unten (auch im Tafelbild/PDF), beim Team und in der Lehreransicht die Marke „von GOB“. Das Team kann sie nicht ändern oder zurückziehen, aber per Anfrage darauf antworten; die Lehrkraft zieht eigene mit ✕ zurück. Keine Migration | fertig (0.31.0) |
| H | optional: Anbindung an SchulLager | geplant |

## Installation (Proxmox VE)

Auf dem Proxmox-Host in der Shell des Knotens:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/mgoebel89/TrackingDRS/main/proxmox/trackingdrs.sh)"
```

Das Skript legt einen unprivilegierten Ubuntu-24.04-Container an und installiert TrackingDRS. Am Ende zeigt es die
Adresse und den Einrichtungscode. Im Browser `https://<container>/einrichtung` öffnen und das erste Admin-Konto anlegen.

Ohne Proxmox, in einem vorhandenen Ubuntu-24.04- oder Debian-12-System als root:

```bash
git clone https://github.com/mgoebel89/TrackingDRS /opt/trackingdrs && bash /opt/trackingdrs/deploy/install.sh
```

**HTTPS:** Der Container stellt sich sein Zertifikat mit einer eigenen kleinen Zertifizierungsstelle aus. Damit der
Browser nicht warnt, das Stammzertifikat von `http://<container>/ca.crt` auf den Lehrer-Geräten installieren. Die
Zertifizierungsstelle darf nur für das Netz des Containers ausstellen.

**Team-Links über HTTP:** Die Schülergeräte haben das Stammzertifikat nicht. Deshalb bedient Port 80 die Team-Seiten
(`/t/<link>`) und ihre Schnittstelle direkt; alles andere (Anmeldung, Lehrerbereich) leitet nach HTTPS um bzw. wird
abgelehnt. Der Lehrerbereich zeigt den Team-Link schon mit `http://` an.

**Auf einem gemieteten Server (IONOS) mit eigener Domain:** siehe [docs/ionos-server.md](docs/ionos-server.md)
(Proxmox, eine Subdomain je DRS-Programm, Proxy, Backup in die Schule, Umzug der Daten). Das Proxmox-Skript fragt
dafür die Betriebsart *Internet* ab; ohne Proxmox: `bash /opt/trackingdrs/deploy/install.sh --internet
tracking.example.de 10.10.10.10 8080` (Domain, Adresse des Proxys, Port). Lehrkräfte brauchen dann die
Zwei-Faktor-Anmeldung.

## Betrieb

| Befehl (im Container) | Wirkung |
|---|---|
| `trackingdrs-update` | neuesten Stand holen und neu installieren, Daten bleiben |
| `trackingdrs sicherung` | Sicherung (ZIP) nach `/var/lib/trackingdrs/sicherungen` |
| `trackingdrs-wiederherstellen <zip>` | Sicherung prüfen und einspielen (ersetzt alle Daten, sichert vorher den jetzigen Stand) |
| `trackingdrs vpn einrichten` | WireGuard zum VPN-Server einrichten (fragt Server, Schlüssel, Adresse; zeigt den Block für die Server-Config) |
| `trackingdrs vpn status` | Verbindung, letzten Handshake und Sperrtest zeigen |
| `trackingdrs vpn sperrtest` | versuchen, über das VPN Server und Heimnetz zu erreichen (alles muss „gesperrt“ sein) |
| `trackingdrs einrichtungscode` | Code für die erste Einrichtung zeigen |
| `trackingdrs konten` | Lehrkraft-Konten auflisten |
| `trackingdrs passwort <kürzel>` | vorläufiges Passwort setzen und Konto entsperren |
| `trackingdrs zwei-faktor <kürzel>` | Zwei-Faktor-Anmeldung zurücksetzen (Handy und Codes weg) |
| `journalctl -u trackingdrs -f` | Protokoll der Webseite |

Daten: `/var/lib/trackingdrs` (SQLite-Datenbank, Zertifikate). Programm: `/opt/trackingdrs` (gehört root).

**VPN (von zuhause):** `trackingdrs vpn einrichten` macht den Container zum Teilnehmer im vorhandenen WireGuard-VPN.
Gebraucht werden die Adresse und der `ListenPort` des Servers, sein öffentlicher Schlüssel (auf dem Server
`wg show wg0 public-key`, nicht der `PrivateKey` aus der Config) und eine freie VPN-Adresse für den Container. Der
Schlüssel des Containers entsteht im Container und verlässt ihn nicht; am Ende steht der `[Peer]`-Block zum Einfügen
auf dem Server. Über das VPN ist nur HTTPS erreichbar.

Seit 0.12.1 wie im Lehrerkalender MT: Von zuhause öffnest du den Lehrerbereich unter seiner **Zugriffsadresse**
(vorbelegt mit der Schuladresse, änderbar mit `--zugriff`, muss im /16-Netz der Schuladresse liegen). Sie steht als
zweite `Address` auf wg0 und bleibt, auch wenn sich die Schuladresse ändert; der VPS bekommt beim Container
`AllowedIPs = <VPN-Adresse>/32, <Zugriffsadresse>/32` plus eine Route, WireGuard-App bzw. Fritzbox leiten die Adresse
ins VPN (`trackingdrs vpn server` zeigt alles). Das Stammzertifikat bleibt dabei unverändert. Die VPN-Adresse kommt
nur mit `--zertifikat` (im Formular: *VPN-Adresse ins Zertifikat*) ins Zertifikat; liegt sie außerhalb des
Schulnetzes, entsteht dann eine neue Zertifizierungsstelle (Stammzertifikat auf allen Geräten neu installieren).

**VPN ohne Konsole:** Dasselbe geht unter *Einstellungen → VPN* (nur Admins, mit dem eigenen Passwort bestätigt):
Adresse und Port des VPS, sein öffentlicher Schlüssel, die VPN-Adresse und die Zugriffsadresse eingeben. Danach zeigt
die Seite die Kopiervorlagen (VPS eintragen samt Route, Sperre, WireGuard-App, Heimnetz, Kontrolle) und die
Config des Containers; *Verbindung prüfen* testet sofort. Wie beim Update legt der Webdienst nur einen Auftrag in
`/var/lib/trackingdrs/vpn` ab, `trackingdrs-vpn-anfrage.path` startet `trackingdrs-vpn anfrage` als root, das die
Angaben noch einmal prüft. Hast du schon eine WireGuard-Datei für den Container (mit dessen PrivateKey, Address und
dem Server als `[Peer]`, gern mit PresharedKey), wählst du im Formular *Config-Datei* und lädst sie hoch; an der
Konsole geht dasselbe mit `trackingdrs vpn einrichten --conf datei.conf`. „Alles über den Tunnel“ (`0.0.0.0/0`) wird
dabei auf das VPN-Netz beschränkt, DNS nicht übernommen. Der private Schlüssel landet nur in `/etc/wireguard`, die Seite
zeigt ihn nie wieder an. Den privaten Schlüssel des Servers fragt die Seite nie ab.

**Sperre auf dem VPN-Server:** Damit der Container über das VPN nichts erreicht (auch nicht, wenn ihn jemand als root
übernimmt), kommt auf den Server einmalig `vps/sperre.sh`:

```bash
curl -fsSLO https://raw.githubusercontent.com/mgoebel89/TrackingDRS/main/vps/sperre.sh
sudo bash sperre.sh einrichten 10.8.0.20 192.168.7.2   # VPN-Adresse und Zugriffsadresse des Containers
```

Es legt eine eigene nft-Tabelle an (andere Regeln, auch ufw, bleiben unberührt) und lädt sie bei jedem Start vor dem
Netz: Vom Container kommen nur Antworten durch, jede neue Verbindung von ihm wird verworfen (Server, Heimnetz, andere
Teilnehmer). Zum Container sind neue Verbindungen nur auf HTTPS erlaubt. `bash sperre.sh status` zeigt die Regeln mit
Zählern, `bash sperre.sh aus` entfernt sie. Der Container prüft das täglich selbst (`trackingdrs-sperrtest.timer`:
Ping und TCP 22/53/80/443/8080 an Server, Fritzbox und Nachbaradressen); kommt etwas durch, zeigt der Lehrerbereich
im Cockpit eine rote Warnung, den Stand unter *Einstellungen → VPN*.

**Update ohne Konsole:** Unter *Einstellungen → Version und Update* sehen Admins die installierte Version und ob es auf
GitHub eine neuere gibt (geprüft wird täglich und auf Knopfdruck). *Jetzt aktualisieren* legt erst eine Sicherung an
(die letzten fünf bleiben, herunterladbar auf derselben Seite) und führt dann `trackingdrs-update` aus. Der Webdienst
selbst darf nichts installieren: Er legt nur eine Anfrage-Datei in `/var/lib/trackingdrs/update` ab, systemd startet
daraufhin `trackingdrs-selbstupdate` als root (`trackingdrs-update-*.path`, `-pruefen.timer`). Ergebnisse und
Protokoll stehen in `/var/lib/trackingdrs-update`.

**Sicherung einspielen ohne Konsole:** Unter *Einstellungen → Sicherung* nimmt *Sicherung einspielen …* eine ZIP aus
*Sicherung herunterladen* an, z. B. beim Umzug aus der Schule auf einen Server im Internet. Die Seite lädt sie in
Stücken zu 16 MB hoch, der Webdienst prüft sie (nur erlaubte Dateien, Datenbank unversehrt, nicht aus einer neueren
Version, mindestens ein Admin, genug Platz) und zeigt eine Übersicht. Nach Bestätigung mit dem eigenen Passwort legt
er nur einen Auftrag ab; `trackingdrs-wiederherstellen.path` startet als root `trackingdrs-wiederherstellen anfrage`.
Das stoppt den Dienst, lässt den Dienstbenutzer den jetzigen Stand sichern (`vor-wiederherstellung-*.zip`) und die
Daten austauschen und startet den Dienst wieder. Alle Anmeldungen enden. Protokoll in
`/var/lib/trackingdrs-wiederherstellung`.

### Als App installieren (PC und Handy)

TrackingDRS lässt sich wie der Lehrerkalender als App installieren: eigenes Fenster ohne Adressleiste, Symbol im
Startmenü bzw. Mint-Menü, in der Taskleiste oder auf dem Startbildschirm; Updates kommen wie immer über den Server.

1. Nur im Schulbetrieb mit eigenem Zertifikat (nicht im Internet, dort gilt das Zertifikat des Proxys): einmal das
   Stammzertifikat einrichten (`http://<container>/ca.crt`), sonst bietet der Browser keine Installation an.
   Chrome/Chromium unter Linux nutzen eine eigene Liste: Einstellungen › Datenschutz und Sicherheit › Sicherheit ›
   Zertifikate verwalten › Eigene Zertifikate › Importieren (als vertrauenswürdige Zertifizierungsstelle für Websites).
   Unter Windows: Doppelklick auf `ca.crt` › Zertifikat installieren › Aktueller Benutzer › „Vertrauenswürdige
   Stammzertifizierungsstellen“.
2. Am PC (Chrome, Chromium, Edge): TrackingDRS öffnen und anmelden, dann das Installieren-Symbol rechts in der
   Adressleiste (Chrome: Menü › Streamen, speichern und teilen › Seite als App installieren; Edge: Menü › Apps › Diese
   Website als App installieren). Rechtsklick auf das Symbol in der Taskleiste zeigt die Schnellzugriffe Cockpit,
   Termine, Anfragen und Bestellung.
3. Am Handy: Android (Chrome) Menü ⋮ › „App installieren“ bzw. „Zum Startbildschirm hinzufügen“; iPhone/iPad
   (Safari) Teilen › „Zum Home-Bildschirm“.
4. Teams legen ihren Team-Link genauso auf den Startbildschirm (Android: ⋮ › „Zum Startbildschirm hinzufügen“,
   iPhone: Teilen › „Zum Home-Bildschirm“); die Verknüpfung öffnet direkt ihr Projekt.

Mit „Diesem Gerät 30 Tage vertrauen“ beim Code fragt die App dann 30 Tage lang nur nach dem Passwort.

## Entwicklung

Python 3.11 oder neuer. Für die Kalender-Abos zusätzlich `icalendar` und `recurring-ical-events` (im Container `python3-icalendar`, `python3-recurring-ical-events`; ohne sie läuft alles andere weiter). Im Repo-Ordner:

```bash
python3 -m unittest discover -s tests
```

**Schülerdaten bleiben stehen.** Kein Update darf eingetragene Ergebnisse löschen oder verändern. `tests/test_schuelerdaten.py` legt eine eingefrorene Datenbank mit Beispieleinträgen an (`tests/daten/schuelerdaten_v14.sql`, Stand 0.12.1), spielt alle neueren Migrationen und den Dienststart darüber und prüft, dass jede Zeile und jede Datei unverändert erhalten ist. Neue Migrationen dürfen nur ergänzen (neue Tabellen, neue Spalten), jede neue Tabelle muss im Test als Schüler- oder Lehrkraftdaten eingeordnet werden. Die eingefrorene Datei wird nie angepasst; für ein neueres Schema kommt eine weitere dazu.

```bash
python3 tests/dev_server.py 8461
```

Die Bildschirmfotos der Anleitungen (`web/anl-*.png`) und die Lage ihrer roten Punkte erzeugt `tests/anleitung_fotos.py` gegen einen laufenden Testserver mit Beispieldaten neu (Aufruf und Umgebungsvariablen stehen im Skript).

Der Testserver läuft ohne HTTPS auf `http://127.0.0.1:8461` und legt seine Daten in `.dev-daten/` ab.
Den Einrichtungscode zeigt `TRACKINGDRS_DATEN=.dev-daten python3 -m app.cli einrichtungscode`.

| Ordner | Inhalt |
|---|---|
| `app/` | Server (`server.py`), Datenbank (`db.py`), Konten, Projekte, Tracking-Sheet (`sheet.py`), Termine (`termine.py`), Konsolenbefehle, Vorlagen |
| `web/` | Seiten, Stil und Skripte der Oberfläche (ohne Build-Schritt) |
| `deploy/` | Installation, Update, Dienste, Zertifikat, Firewall |
| `proxmox/` | Einzeiler für den Proxmox-Host |
| `tests/` | automatische Tests und lokaler Testserver |
