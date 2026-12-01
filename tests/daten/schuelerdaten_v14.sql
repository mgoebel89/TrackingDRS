-- Eingefrorener Datenstand fuer tests/test_schuelerdaten.py: Schema-Version 14 (TrackingDRS 0.12.1).
-- NIE an ein neueres Schema anpassen: Der Test spielt alle spaeteren Migrationen darueber und prueft, dass jede Zeile
-- unveraendert erhalten bleibt. Fuer ein neueres Schema eine weitere Datei schuelerdaten_v<N>.sql anlegen, diese bleibt.
-- Alle Namen und Inhalte sind erfunden. Das Passwort-Feld ist kein echter Hash.
-- Absichtlich dabei: Umlaute, Zeilenumbrueche, Anfuehrungszeichen, Emoji, JSON, NULL, Kommazahlen.

INSERT INTO lehrkraft (id, kuerzel, name, rolle, pw, pw_vorlaeufig, gesperrt, stand, erstellt) VALUES
 (1, 'tst', 'Test Lehrkraft', 'admin', 'kein-echter-hash', 0, 0, 3, '2026-09-01T07:30:00'),
 (2, 'abc', 'Anna Beispiel', 'lehrkraft', 'kein-echter-hash', 1, 0, 1, '2026-09-02T08:00:00');

INSERT INTO projekt (id, titel, klasse, schuljahr, beschreibung, start, ende, link_token, archiviert, erstellt) VALUES
 (1, 'Klimaanlage für den Serverraum', 'BSMT 22b', '2026/27', 'Kühlung mit Peltier-Elementen
zweite Zeile mit "Anführungszeichen"', '2026-10-26', '2027-01-04', 'tokEins0000000000000000', 0, '2026-10-20T10:00:00'),
 (2, 'Sortieranlage', 'BSMT 22b', '2026/27', '', '2026-10-26', '2027-01-04', 'tokZwei0000000000000000', 0, '2026-10-20T10:05:00'),
 (3, 'Altes Projekt', 'BSMT 21a', '2025/26', 'archiviert', '2025-10-27', '2026-01-05', 'tokDrei0000000000000000', 1, '2025-10-20T09:00:00');

INSERT INTO projekt_lehrkraft (projekt_id, lehrkraft_id) VALUES (1, 1), (1, 2), (2, 1), (3, 1);

INSERT INTO phase (id, projekt_id, pos, name) VALUES
 (1, 1, 0, 'Informieren'), (2, 1, 1, 'Planen'), (3, 1, 2, 'Realisieren'), (4, 1, 3, 'Kontrollieren'),
 (5, 2, 0, 'Informieren'), (6, 2, 1, 'Planen'), (7, 2, 2, 'Realisieren'), (8, 2, 3, 'Kontrollieren'), (9, 2, 4, 'Präsentieren'),
 (10, 3, 0, 'Informieren');

INSERT INTO mitglied (id, projekt_id, vorname, nachname, kuerzel, aktiv) VALUES
 (1, 1, 'Lena', 'Schmitt', 'LS', 1), (2, 1, 'Ben', 'Weber', 'BW', 1), (3, 1, 'Jörg', 'Müßig', 'JM', 0),
 (4, 2, 'Aylin', 'Öztürk', 'AÖ', 1), (5, 3, 'Tim', 'Alt', 'TA', 1);

INSERT INTO aufgabe (id, projekt_id, phase_id, pos, titel, aus_vorlage, verantwortlich_id, verworfen, erstellt, ende, ende_ursprung, erledigt) VALUES
 (1, 1, 1, 0, 'Datenblätter Peltier sichten', 1, 1, 0, '2026-10-26T08:10:00', '2026-11-02', NULL, '2026-11-03T09:00:00'),
 (2, 1, 2, 0, 'Lüfter auslegen (Volumenstrom ≥ 40 m³/h)', 0, 2, 0, '2026-10-27T08:15:00', '2026-11-23', '2026-11-09', NULL),
 (3, 1, 3, 0, 'Gehäuse fräsen 🛠️', 0, NULL, 0, '2026-10-27T08:20:00', NULL, NULL, NULL),
 (4, 1, 3, 1, 'Verworfene Idee', 0, 3, 1, '2026-10-28T08:00:00', NULL, NULL, NULL),
 (5, 2, 7, 0, 'Förderband aufbauen', 0, 4, 0, '2026-10-26T09:00:00', '2026-12-07', NULL, NULL),
 (6, 3, 10, 0, 'Recherche', 0, 5, 0, '2025-10-27T08:00:00', '2025-11-03', NULL, '2025-11-03T10:00:00');

INSERT INTO zelle (aufgabe_id, woche, plan, ampel) VALUES
 (1, '2026-10-26', 1, 'g'), (1, '2026-11-02', 1, NULL), (2, '2026-11-02', 1, 'y'), (2, '2026-11-09', 1, 'r'),
 (2, '2026-11-16', 0, 'g'), (3, '2026-11-16', 1, NULL), (5, '2026-11-02', 1, 'g'), (6, '2025-10-27', 1, 'g');

INSERT INTO problem (id, aufgabe_id, woche, ampel, problem, massnahme, verantwortlich_id, zeit, wer_art, wer) VALUES
 (1, 2, '2026-11-02', 'y', 'Lüfter zu laut', 'Größeren Lüfter mit weniger Drehzahl suchen', 2, '2026-11-04T09:12:00', 'team', 'Team'),
 (2, 2, '2026-11-09', 'r', 'Lieferant hat nicht geliefert;
Ersatz nötig', 'Bei Firma nachfragen', NULL, '2026-11-11T10:00:00', 'team', 'Team');

INSERT INTO meilenstein (id, projekt_id, woche, titel, verworfen, erstellt) VALUES
 (1, 1, '2026-11-23', 'Pflichtenheft abgegeben', 0, '2026-10-27T09:00:00'),
 (2, 1, '2026-12-14', 'Demonstrator läuft', 1, '2026-10-27T09:01:00');

INSERT INTO version (id, projekt_id, art, name, zeit, aktiv, daten, woche) VALUES
 (1, 1, 'basisplan', 'Basisplan', '2026-11-02T08:00:00', 1, '{"aufgaben": [{"id": 2, "plan": ["2026-11-02", "2026-11-09"]}], "notiz": "Ä \"x\""}', NULL),
 (2, 1, 'buchungsschluss', 'Buchungsschluss KW 46', '2026-11-10T18:00:00', 1, '{"aufgaben": []}', '2026-11-09');

INSERT INTO besprechung (id, projekt_id, woche, vorbereitung, vorbereitet, notizen, abgeschlossen, abgeschlossen_von, protokoll) VALUES
 (1, 1, '2026-11-02', 'Geschafft:
Datenblätter gelesen

Hakt:
Lüfter', '2026-11-04T08:00:00', 'Lena erklärt das Prinzip', '2026-11-04T10:30:00', 'tst', '{"punkte": ["Lüfter tauschen"]}'),
 (2, 1, '2026-11-09', '', NULL, '', NULL, NULL, NULL);

INSERT INTO tafel (besprechung_id, striche, positionen, stand, aktualisiert, objekte) VALUES
 (1, '[{"farbe": "#1d4ed8", "breite": 3, "punkte": [[10, 10], [40.5, 52.25]]}]', '{"1": {"x": 0.25, "y": 0.5}}', 7,
  '2026-11-04T10:29:00', '{"pfeile": [{"von": "e1", "nach": "e2"}], "sticker": [{"art": "stern", "x": 0.1, "y": 0.9}], "rahmen": []}');

INSERT INTO bestellfenster (id, lehrkraft_id, klasse, projekt_id, von, bis, aktiv, erstellt) VALUES
 (1, 1, 'BSMT 22b', NULL, '2026-11-01', '2026-11-30', 1, '2026-10-30T12:00:00');

INSERT INTO bestellliste (id, projekt_id, fenster_id, eingereicht, geprueft, geprueft_von, lk_geaendert, team_gesehen) VALUES
 (1, 1, 1, '2026-11-05T09:00:00', '2026-11-06T14:00:00', 'tst', '2026-11-06T14:00:00', '2026-11-07T08:00:00'),
 (2, 2, 1, NULL, NULL, NULL, NULL, NULL);

INSERT INTO position (id, liste_id, artikel, bestellnr, menge, preis, lieferant, aufgabe_id, begruendung, gestrichen, entscheidung,
 menge_genehmigt, kommentar, ersatz_artikel, ersatz_bestellnr, ersatz_lieferant, ersatz_weg, status, aus_position, erstellt,
 firma_stand, firma_mitglied_id, firma_zeit) VALUES
 (1, 1, 'Peltier-Element TEC1-12706', '123-456', 2, '4,99', 'Reichelt', 2, 'für die Kühlung', 0, 'bestellen', 2, '', NULL, NULL, NULL, NULL,
  'bestellt', NULL, '2026-11-05T08:50:00', NULL, NULL, NULL),
 (2, 1, 'Lüfter 120 mm', '', 1, '12,50', 'Conrad', 2, '', 0, 'ersetzen', NULL, 'leiserer Typ', 'Lüfter 140 mm', '987', 'Conrad', 'lager',
  NULL, NULL, '2026-11-05T08:51:00', NULL, NULL, NULL),
 (3, 1, 'Aluprofil 40×40', '', 3, '', '', NULL, '', 0, 'firma', NULL, '', NULL, NULL, NULL, NULL, NULL, NULL, '2026-11-05T08:52:00',
  'besorgt', 1, '2026-11-09T07:45:00'),
 (4, 1, 'Gestrichen', '', 1, '', '', NULL, '', 1, NULL, NULL, '', NULL, NULL, NULL, NULL, NULL, NULL, '2026-11-05T08:53:00', NULL, NULL, NULL),
 (5, 1, 'Lüfter 140 mm', '987', 1, '', 'Conrad', 2, '', 0, NULL, NULL, '', NULL, NULL, NULL, NULL, 'ausgegeben', 2, '2026-11-06T14:00:00',
  NULL, NULL, NULL),
 (6, 2, 'Lichtschranke', '', 2, '19,90', '', 5, 'Noch nicht eingereicht', 0, NULL, NULL, '', NULL, NULL, NULL, NULL, NULL, NULL,
  '2026-11-12T09:00:00', NULL, NULL, NULL);

INSERT INTO anfrage (id, projekt_id, art, titel, text, aufgabe_id, menge, von, bis, bild, in_besprechung, status, antwort, erstellt,
 geaendert, geaendert_von, stand, zustaendig_id, bestellliste_id) VALUES
 (1, 1, 'rueckfrage', 'Dürfen wir den 3D-Drucker nutzen?', 'Für das Gehäuse.
Ca. 4 h Druckzeit', 3, '', NULL, NULL, NULL, 1, 'beantwortet', 'Ja, Mittwoch', '2026-11-03T09:00:00', '2026-11-03T11:00:00', 'tst',
  'erledigt', 1, NULL),
 (2, 1, 'ausleihe', 'Multimeter', '', NULL, '2', '2026-11-10', '2026-11-12', 'b1b2b3b4b5b6b7b8b9b0b1b2', 0, 'neu', '', '2026-11-09T08:00:00',
  '2026-11-09T08:00:00', NULL, 'offen', NULL, NULL),
 (3, 2, 'abnahme', 'Abnahme Förderband', '', 5, '', NULL, NULL, NULL, 0, 'in_bearbeitung', '', '2026-11-16T09:00:00', '2026-11-16T10:00:00',
  'abc', 'bearbeitung', 2, NULL),
 (4, 1, 'bestellung', 'Bestellliste vom 05.11.', '', NULL, '', NULL, NULL, NULL, 0, 'neu', '', '2026-11-05T09:00:00', '2026-11-05T09:00:00',
  NULL, 'bearbeitung', NULL, 1);

INSERT INTO nachricht (id, anfrage_id, art, text, bild, daten, zeit, wer_art, wer) VALUES
 (1, 1, 'nachricht', 'Ja, Mittwoch', NULL, '{}', '2026-11-03T11:00:00', 'lehrkraft', 'tst'),
 (2, 1, 'nachricht', 'Danke! 👍', NULL, '{}', '2026-11-03T11:05:00', 'team', 'Lena'),
 (3, 1, 'intern', 'Drucker vorher prüfen', NULL, '{}', '2026-11-03T11:06:00', 'lehrkraft', 'tst'),
 (4, 1, 'ereignis', '', NULL, '{"aktion": "wieder_oeffnen", "grund": "Drucker war belegt"}', '2026-11-04T08:00:00', 'team', 'Team'),
 (5, 2, 'nachricht', 'Foto vom Messplatz', 'c1c2c3c4c5c6c7c8c9c0c1c2', '{}', '2026-11-09T08:01:00', 'team', 'Ben');

INSERT INTO gelesen (anfrage_id, leser, bis) VALUES (1, 'l1', 3), (1, 'team', 4), (2, 'team', 5);

INSERT INTO eintrag (id, projekt_id, besprechung_id, art, text, frist, verantwortlich_id, erledigt, verworfen, zone, x, y, erstellt, wer_art,
 wer, bild, anfrage_id) VALUES
 (1, 1, 1, 'frage', 'Welcher Lüfter ist leise genug?', NULL, NULL, NULL, 0, 'offen', 0.125, 0.75, '2026-11-03T08:00:00', 'team', 'Team', NULL, NULL),
 (2, 1, 1, 'auftrag', 'Lüfter 140 mm bestellen', '2026-11-09', 2, '2026-11-08T12:00:00', 0, 'ergebnis', NULL, NULL, '2026-11-04T10:20:00',
  'lehrkraft', 'tst', 'a1a2a3a4a5a6a7a8a9a0a1a2', NULL),
 (3, 1, 1, 'absprache', 'Gehäuse aus Alu statt PLA', NULL, NULL, NULL, 0, 'ergebnis', NULL, NULL, '2026-11-04T10:21:00', 'lehrkraft', 'tst',
  NULL, 1),
 (4, 1, NULL, 'idee', 'Temperaturanzeige mit OLED?', NULL, 1, NULL, 1, NULL, NULL, NULL, '2026-11-05T09:30:00', 'team', 'Lena', NULL, NULL),
 (5, 1, 2, 'thema', 'Wie weiter ohne Lieferung?', NULL, NULL, NULL, 0, 'offen', 0.5, 0.5, '2026-11-10T08:00:00', 'team', 'Team', NULL, NULL),
 (6, 1, 1, 'meilenstein', 'Pflichtenheft abgegeben', '2026-11-23', NULL, NULL, 0, 'ergebnis', NULL, NULL, '2026-11-04T10:25:00', 'lehrkraft',
  'tst', NULL, NULL);

INSERT INTO datei (id, projekt_id, art, name, typ, titel, aufgabe_id, verworfen, erstellt, wer_art, wer) VALUES
 (1, 1, 'mindmap', 'd1d2d3d4d5d6d7d8d9d0d1d2', 'application/pdf', 'Mindmap', NULL, 0, '2026-10-27T10:00:00', 'team', 'Team'),
 (2, 1, 'foto', 'e1e2e3e4e5e6e7e8e9e0e1e2', 'image/jpeg', 'Erster Aufbau', 3, 0, '2026-11-02T12:00:00', 'team', 'Ben'),
 (3, 1, 'foto', 'f1f2f3f4f5f6f7f8f9f0f1f2', 'image/png', 'verworfen', NULL, 1, '2026-11-02T12:01:00', 'team', 'Ben');

INSERT INTO hilfe (id, projekt_id, wer, erstellt, kommt_id, kommt_zeit, erledigt, erledigt_von, zurueckgezogen) VALUES
 (1, 1, 'Lena', '2026-11-18T09:10:00', 1, '2026-11-18T09:12:00', '2026-11-18T09:20:00', 'tst', 0),
 (2, 2, '', '2026-11-18T10:00:00', NULL, NULL, NULL, NULL, 1);

INSERT INTO projektzeit (id, lehrkraft_id, klasse, wochentag, rhythmus, von, bis, fenster_von, fenster_bis, laenge, schluss_tage, schluss_zeit,
 gueltig_von, gueltig_bis, aktiv, erstellt) VALUES
 (1, 1, 'BSMT 22b', 2, 'jede', '07:45', '13:00', '09:00', '12:00', 15, 1, '18:00', '2026-10-26', '2027-01-04', 1, '2026-10-20T10:00:00');

INSERT INTO projekttag (projektzeit_id, datum, gestrichen, fenster_von, fenster_bis, laenge, grund) VALUES
 (1, '2026-11-25', 1, NULL, NULL, NULL, 'Klassenfahrt'), (1, '2026-12-02', 0, '10:00', '11:30', 10, 'Konferenz');

INSERT INTO buchung (id, projekt_id, projektzeit_id, datum, uhrzeit, woche, aktiv, zeit, wer_art, wer) VALUES
 (1, 1, 1, '2026-11-04', '09:00', '2026-11-02', 1, '2026-11-02T17:00:00', 'team', 'Team'),
 (2, 2, 1, '2026-11-04', '09:15', '2026-11-02', 0, '2026-11-02T17:05:00', 'team', 'Team');

INSERT INTO notiz (id, projekt_id, text, erstellt, geaendert, wer, verworfen) VALUES
 (1, 1, 'Lena arbeitet sehr selbstständig
Ben braucht Struktur', '2026-11-04T11:00:00', NULL, 'tst', 0);

INSERT INTO lehrernotiz (id, ueberschrift, text, dringend, projekt_id, lehrkraft_id, wer, erstellt, geaendert, verworfen) VALUES
 (1, 'Lena arbeitet sehr selbstständig', 'Lena arbeitet sehr selbstständig
Ben braucht Struktur', 0, 1, 1, 'tst', '2026-11-04T11:00:00', NULL, 0),
 (2, 'Raum 212 am Freitag belegt', '', 1, NULL, 2, 'abc', '2026-11-20T07:00:00', NULL, 0);

INSERT INTO lehrernotiz_gelesen (notiz_id, lehrkraft_id) VALUES (2, 1);

INSERT INTO ereignis (id, zeit, projekt_id, wer_art, wer, art, daten) VALUES
 (1, '2026-10-26T08:10:00', 1, 'team', 'Team', 'aufgabe_neu', '{"aufgabe_id": 1, "titel": "Datenblätter Peltier sichten"}'),
 (2, '2026-11-04T09:12:00', 1, 'team', 'Team', 'ampel', '{"aufgabe_id": 2, "woche": "2026-11-02", "ampel": "y"}'),
 (3, '2026-11-04T10:30:00', 1, 'lehrkraft', 'tst', 'besprechung_abgeschlossen', '{"besprechung_id": 1}'),
 (4, '2026-11-10T18:00:00', NULL, 'system', 'Takt', 'version', '{}');

INSERT INTO einstellung (schluessel, wert) VALUES ('schulname', 'David-Roentgen-Schule (Test)'), ('hilfe_aktiv', '1');

INSERT INTO ferien (id, von, bis, name, quelle, aktiv) VALUES (1, '2026-12-23', '2027-01-08', 'Weihnachtsferien', 'hand', 1);

INSERT INTO ausfall (id, lehrkraft_id, klasse, von, bis, grund, aktiv, erstellt) VALUES
 (1, 2, 'BSMT 22b', '2026-11-25', '2026-11-25', 'Fortbildung', 1, '2026-11-01T10:00:00');

INSERT INTO kalender_abo (id, art, lehrkraft_id, url, versuch, stand, fehler, anzahl) VALUES
 (1, 'dienst', 1, 'https://kalender.invalid/test.ics', NULL, NULL, NULL, 1);

INSERT INTO kalender_termin (abo_id, beginn, ende, ganztags, titel, ort) VALUES
 (1, '2026-11-25T08:00:00', '2026-11-25T15:00:00', 0, 'Fortbildung', 'Koblenz');

INSERT INTO abgemeldet (signatur, ablauf) VALUES ('signatur-test', 4102444800);
