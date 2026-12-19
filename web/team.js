// Team-Ansicht ueber den geheimen Link /t/<token>: Uebersicht (Startseite), Tracking-Sheet, Besprechung, Anfragen,
// Projekt.
// Uebersicht = Hinweise, Besprechungstermin der aktuellen Woche (buchen), Ampeln dieser Woche und "Demnaechst"
// (entfallende Projekttage, Meilensteine, Endtermine). Ueber dem Inhalt stehen die Warnungen und Hinweise.
// Die Reiter sind eine eigene Leiste mit Symbolen, die beim Scrollen oben bleibt (am Handy unten); neue Antworten der
// Lehrkraft zeigt ein roter Zaehler an "Anfragen", die Zahl im Browser-Tab und eine kurze Einblendung.
// Beim ersten Oeffnen traegt sich das Team selbst ein ("Wer ist im Team?"); vorher gibt es nichts anderes.
'use strict';
const { el } = T;
const inhalt = document.getElementById('inhalt');
const token = location.pathname.split('/')[2] || '';
const basis = '/api/t/' + encodeURIComponent(token);
const REITER = [['uebersicht', 'Übersicht', 'Start', 'start'], ['sheet', 'Tracking-Sheet', 'Sheet', 'sheet'],
  ['besprechung', 'Besprechung', 'Bespr.', 'bespr'], ['anfragen', 'Anfragen', 'Anfr.', 'anfr'],
  ['bestellung', 'Bestellung', 'Bestell.', 'wagen'], ['projekt', 'Projekt', 'Projekt', 'projekt']];
const U = { sheet: null, entfallen: [] };   // was "Demnaechst" braucht
let projekt = null;
const bereich = el('div', { class: 'stapel' });
const hinweise = el('div', { hidden: true });
const demOrt = el('div');
// Nachrichten der Lehrkraft (0.26.0): farbige Balken ganz oben auf der Startseite, bis das Team bestaetigt oder antwortet
const mittOrt = el('div', { class: 'mitt-balken-liste', 'aria-live': 'polite' });
let mittStand = '';
let zaehlerAbfragen = () => {};
let leiste = null;
// "?" zur Anleitung, passend zum gewaehlten Reiter (dieselbe Seite: der Zurueck-Knopf des Browsers fuehrt wieder her)
const anleitung = el('a', { class: 'reiter-hilfe', href: '/anleitung' });

function mitteilungenZeigen(liste) {
  const stand = JSON.stringify((liste || []).map(m => [m.id, m.titel, m.text, m.bild, m.anhang && m.anhang.id]));
  if (stand === mittStand) return;
  mittStand = stand;
  const M = Vorgang.MITT;
  T.setzen(mittOrt, (liste || []).map(m => el('section', { class: 'mitt-balken mitt-' + m.art, role: m.art === 'wichtig' ? 'alert' : null },
    el('span', { class: 'mitt-sym ' + m.art, 'aria-hidden': 'true', text: M[m.art].zeichen }),
    el('div', { class: 'mitt-inhalt' },
      el('div', { class: 'mitt-kopf', text: M[m.art].name + ' von ' + (m.name ? m.name + ' (' + m.von + ')' : m.von) + ' · ' + T.zeitText(m.zeit) }),
      el('h2', { text: m.titel }), T.md(m.text),
      m.bild ? el('button', { type: 'button', class: 'vg-bild-knopf', 'aria-label': 'Foto groß anzeigen', onclick: () => T.bildGross(basis + '/bild/' + m.bild, m.titel) },
        el('img', { class: 'vg-bild', src: basis + '/bild/' + m.bild, alt: 'Foto zur Nachricht' })) : null,
      m.anhang ? Vorgang.anhangLink(m.anhang, basis) : null),
    el('div', { class: 'mitt-aktionen' },
      M[m.art].ok ? el('button', { type: 'button', class: 'haupt', onclick: () => mitteilungBestaetigen(m) }, '✓ ' + M[m.art].ok)
        : el('button', { type: 'button', class: 'haupt', onclick: () => mitteilungAntworten(m) }, 'Antworten'),
      el('a', { class: 'knopf leicht', href: '#anfragen/' + m.id }, M[m.art].ok ? 'Nachfragen' : 'Gespräch öffnen')))));
}

async function mitteilungBestaetigen(m) {
  try {
    await T.api('POST', basis + '/vorgaenge/' + m.id, { aktion: 'bestaetigen' });
    T.meldung('Danke! Die Lehrkraft sieht, dass ihr es ' + (m.art === 'wichtig' ? 'verstanden' : 'gelesen') + ' habt.');
  } catch (e) { T.meldung(e.message, true); }
  zaehlerAbfragen();
}

async function mitteilungAntworten(m) {
  const text = T.mdText({ required: true, maxlength: '4000', rows: '4', placeholder: 'Eure Antwort …' });
  const ok = await T.dialog({ titel: m.titel, knopf: 'Antwort senden', inhalt: el('div', { class: 'felder' },
    el('div', { class: 'mitt-zitat' }, T.md(m.text)), T.feld('Eure Antwort', text, 'Die Antwort steht danach unter „Anfragen“; dort geht das Gespräch weiter.')),
  speichern: () => T.api('POST', basis + '/vorgaenge/' + m.id, { aktion: 'nachricht', text: text.value }).then(() => true) });
  if (ok) { T.meldung('Antwort gesendet.'); zaehlerAbfragen(); }
}

function zaehlerZeigen(z) {
  mitteilungenZeigen(z.mitteilungen);
  T.reiterZahl(leiste, z.ungelesen, z.ungelesen === 1 ? '1 neue Antwort' : z.ungelesen + ' neue Antworten', 'anfragen');
  T.reiterZahl(leiste, z.bestellung || 0, 'Neues bei euren Bestelllisten', 'bestellung');
  T.titelZahl(z.ungelesen + (z.bestellung || 0));
}

function namenFelder(m) {
  return {
    vorname: el('input', { required: true, maxlength: '60', autocomplete: 'off', placeholder: 'Vorname', 'aria-label': 'Vorname', value: m ? m.vorname : null }),
    nachname: el('input', { required: true, maxlength: '60', autocomplete: 'off', placeholder: 'Nachname', 'aria-label': 'Nachname', value: m ? m.nachname : null }),
  };
}

// Erster Besuch: Solange niemand eingetragen ist, gibt es nur "Wer ist im Team?". Liefert das Projekt danach.
function eintragen() {
  return new Promise(fertig => {
    const zeilen = el('div', { class: 'stapel-eng' });
    const fehler = el('div', { class: 'fehlertext', role: 'alert' });
    const zeile = () => {
      const f = namenFelder();
      f.vorname.required = f.nachname.required = false;
      zeilen.appendChild(el('div', { class: 'felder zwei name-zeile' }, f.vorname, f.nachname));
      return f.vorname;
    };
    [1, 2, 3].forEach(zeile);
    const form = el('form', { class: 'karte stapel eintragen', onsubmit: async ev => {
      ev.preventDefault();
      const mitglieder = [...zeilen.querySelectorAll('.name-zeile')].map(z => ({ vorname: z.children[0].value.trim(), nachname: z.children[1].value.trim() }))
        .filter(m => m.vorname || m.nachname);
      try { fertig((await T.api('POST', basis + '/mitglieder', { mitglieder })).projekt); }
      catch (e) { fehler.textContent = e.message; }
    } },
      el('h2', { class: 'dreieck', text: 'Wer ist im Team?' }),
      el('p', { text: 'Bevor es losgeht: Tragt bitte alle Teammitglieder mit Vor- und Nachnamen ein. Daraus entstehen eure Kürzel im ' +
        'Tracking-Sheet. Wer fehlt, kann später unter „Projekt“ nachgetragen werden.' }),
      zeilen, fehler,
      el('div', { class: 'zeile' }, el('button', { type: 'button', class: 'leicht', onclick: () => zeile().focus() }, '+ Weitere Person'),
        el('span', { class: 'rechts' }, el('button', { type: 'submit', class: 'haupt' }, 'Eintragen und loslegen'))));
    T.setzen(inhalt, teamKopf(), form);
    zeilen.querySelector('input').focus();
  });
}

async function mitgliedDialog(m) {
  const f = namenFelder(m);
  const r = await T.dialog({
    titel: m ? 'Schreibweise korrigieren' : 'Person nachtragen', knopf: m ? 'Speichern' : 'Eintragen',
    inhalt: el('div', { class: 'felder' }, el('div', { class: 'felder zwei' }, T.feld('Vorname', f.vorname), T.feld('Nachname', f.nachname)),
      m ? el('p', { class: 'leise klein-text', text: 'Wer nicht mehr im Team ist, trägt die Lehrkraft aus.' }) : null),
    speichern: () => T.api('POST', basis + '/mitglieder' + (m ? '/' + m.id : ''),
      m ? { vorname: f.vorname.value, nachname: f.nachname.value } : { mitglieder: [{ vorname: f.vorname.value, nachname: f.nachname.value }] }),
  });
  if (r) { projekt = r.projekt; T.meldung('Gespeichert.'); zeigen(); }
}

function nachAenderung() { warnungenLaden(); zaehlerAbfragen(); }

function warnungenZeigen(liste) {
  T.setzen(hinweise, T.warnungen(liste));
  hinweise.hidden = !(liste && liste.length);
}

function termineGeladen(antwort) {
  warnungenZeigen(antwort.warnungen);
  U.entfallen = antwort.entfallen || [];
  demnaechst();
}

async function warnungenLaden() {
  try { termineGeladen(await T.api('GET', basis + '/termine')); } catch (e) { /* zeigt die Uebersicht */ }
}

function reiterWahl() {
  const h = location.hash.slice(1).split('/')[0];   // anfragen/<id>: Reiter Anfragen mit diesem Vorgang
  return REITER.some(([k]) => k === h) ? h : 'uebersicht';
}

function plusTage(text, n) { const d = T.datum(text); d.setDate(d.getDate() + n); return T.isoDatum(d); }

// Was in den naechsten zwei Wochen ansteht: entfallende Projekttage, Meilensteine, Endtermine
function demnaechst() {
  const s = U.sheet;
  if (!s) return;
  const jetzt = s.jetzt, naechste = plusTage(jetzt, 7);
  const kuerzel = id => (s.mitglieder.find(m => m.id === id) || {}).kuerzel;
  const ms = s.meilensteine.filter(m => !m.verworfen && m.woche >= jetzt).slice(0, 2);
  const enden = s.phasen.flatMap(p => p.aufgaben)
    .filter(a => !a.verworfen && !a.erledigt && a.ende && a.ende >= jetzt && a.ende <= naechste)
    .sort((a, b) => a.ende.localeCompare(b.ende));
  const gruppe = (titel, zeilen) => zeilen.length ? el('div', { class: 'dem-gruppe' }, el('div', { class: 'etikett', text: titel }), zeilen) : null;
  const teile = [
    gruppe('Projekttage entfallen', U.entfallen.map(t => el('div', { class: 'dem entfall' },
      el('span', { class: 'dem-m', text: '✕' }), el('b', { text: T.kurzTag(t.datum) }), ' entfällt: ' + t.grund))),
    gruppe('Meilensteine', ms.map(m => el('div', { class: 'dem' },
      el('span', { class: 'dem-m ms', text: '◆' }), m.titel, el('span', { class: 'leise', text: ' · ' + T.kwText(m.woche) })))),
    gruppe('Endtermine', enden.map(a => el('div', { class: 'dem' },
      el('span', { class: 'e-m', text: 'e' }), a.titel,
      el('span', { class: 'leise', text: ' · ' + T.kwText(a.ende) + (a.verantwortlich_id ? ' · ' + kuerzel(a.verantwortlich_id) : '') })))),
  ].filter(Boolean);
  T.setzen(demOrt, teile.length ? teile : el('p', { class: 'leise', text: 'In den nächsten zwei Wochen steht nichts Besonderes an.' }));
}

// Letzte abgeschlossene Besprechung mit PDF (Tafel und Ergebnis) und der Tafel als Bild
async function letzteBesprechung(ort) {
  try {
    const B = (await T.api('GET', basis + '/besprechung')).besprechung;
    const p = B.protokolle[0];
    if (!p) { ort.closest('section').remove(); return; }
    T.setzen(ort, el('p', { class: 'leise', text: (T.istOnline(p.woche) ? 'Zusatzbesprechung' : T.kwText(p.woche)) + (p.termin ? ' · ' + T.kurzTag(p.termin.datum) + ', ' + p.termin.uhrzeit : '') +
      ' · ' + (p.ergebnis || []).length + ((p.ergebnis || []).length === 1 ? ' Ergebnis' : ' Ergebnisse') }),
    Tafel.downloadKnoepfe(basis, p, B.projekt_titel));
  } catch (e) { ort.closest('section').remove(); }
}

function uebersicht() {
  const terminOrt = el('div'), ampelOrt = el('div'), letzteOrt = el('div');
  T.setzen(bereich, el('div', { class: 'uebersicht' },
    el('div', { class: 'stapel' },
      el('section', { class: 'karte' }, el('h2', { class: 'dreieck', text: 'Besprechungstermin' }), terminOrt),
      el('section', { class: 'karte' }, el('h2', { class: 'dreieck', text: 'Demnächst' }), demOrt),
      el('section', { class: 'karte stapel-eng' }, el('h2', { class: 'dreieck', text: 'Letzte Besprechung' }), letzteOrt)),
    el('section', { class: 'karte' }, el('h2', { class: 'dreieck', text: 'Diese Woche' }), ampelOrt)));
  letzteBesprechung(letzteOrt);
  Termine.erzeugen({ ort: terminOrt, basis, rolle: 'team', beiAenderung: termineGeladen }).laden();
  Raster.erzeugen({ ort: ampelOrt, basis, rolle: 'team', ansicht: 'woche', beiAenderung: warnungenLaden,
    beiLaden: sheet => { U.sheet = sheet; demnaechst(); } }).laden();
}

function projektSeite(p) {
  return [
    el('section', { class: 'karte' },
      el('div', { class: 'zeile' }, el('h2', { class: 'dreieck', text: 'Team' }),
        el('span', { class: 'rechts' }, el('button', { type: 'button', onclick: () => mitgliedDialog() }, '+ Person nachtragen'))),
      p.mitglieder.length ? el('div', { class: 'zeile' }, p.mitglieder.map(m => el('button', { type: 'button', class: 'chip team-name',
        title: 'Schreibweise korrigieren', onclick: () => mitgliedDialog(m) }, m.vorname + ' ' + m.nachname + ' · ' + m.kuerzel, ' ✎')))
        : el('p', { class: 'leise', text: 'Noch keine Teammitglieder eingetragen.' })),
    p.beschreibung ? el('section', { class: 'karte' }, el('h2', { class: 'dreieck', text: 'Projektbeschreibung' }), el('p', { text: p.beschreibung })) : null,
    el('section', { class: 'karte' }, el('h2', { class: 'dreieck', text: 'Betreuung' }),
      el('p', { text: p.lehrkraefte.map(l => l.name + ' (' + l.kuerzel + ')').join(', ') })),
  ];
}

function zeigen() {
  const wahl = reiterWahl();
  T.reiterAktiv(leiste, wahl);
  mittOrt.hidden = wahl !== 'uebersicht';   // Nachrichten der Lehrkraft ganz oben auf der Startseite
  const name = (REITER.find(([k]) => k === wahl) || [])[1] || 'Übersicht';
  anleitung.href = '/anleitung#' + wahl;
  T.setzen(anleitung, el('span', { class: 'reiter-hilfe-frage', text: '?', 'aria-hidden': 'true' }), 'So geht „' + name + '“');
  inhalt.classList.toggle('breit', wahl === 'sheet');
  if (wahl === 'projekt') {
    const seite = projektSeite(projekt);
    T.setzen(bereich, seite);
    Extras.teamKarten(basis).then(karten => {
      if (bereich.contains(seite[0])) karten.reverse().forEach(k => bereich.insertBefore(k, bereich.firstChild));
    });
    return;
  }
  if (wahl === 'uebersicht') { uebersicht(); return; }
  if (wahl === 'besprechung') {
    const ort = el('div');
    T.setzen(bereich, ort);
    Besprechung.teamErzeugen({ ort, basis, beiAenderung: warnungenLaden }).laden();
    return;
  }
  if (wahl === 'anfragen') {
    const ort = el('div');
    T.setzen(bereich, ort);
    Anfragen.teamErzeugen({ ort, basis, beiAenderung: nachAenderung, id: Number(location.hash.split('/')[1]) || null }).laden();
    return;
  }
  if (wahl === 'bestellung') {
    const ort = el('div');
    T.setzen(bereich, ort);
    Anfragen.teamBestellung({ ort, basis, beiAenderung: nachAenderung }).laden();
    return;
  }
  const ort = el('div');
  T.setzen(bereich, ort);
  Raster.erzeugen({ ort, basis, rolle: 'team', ansicht: 'raster', beiAenderung: warnungenLaden }).laden();
}

function teamKopf() {
  return el('div', { class: 'team-kopf' },
    el('div', { class: 'zeile' }, el('span', { class: 'chip blau', text: projekt.klasse }), el('span', { class: 'leise', text: projekt.schuljahr }),
      projekt.mit_passwort ? el('span', { class: 'rechts' }, el('button', { type: 'button', class: 'leicht', onclick: abmelden }, 'Abmelden')) : null),
    el('h1', { class: 'dreieck', text: projekt.titel }),
    el('div', { class: 'leise', text: T.zeitraum(projekt.start, projekt.ende) + ' · betreut von ' + projekt.lehrkraefte.map(l => l.name).join(', ') }));
}

// Sprunglink fuer Tastatur und Screenreader: am Kopf vorbei direkt in den Inhalt (ohne den Reiter in der Adresse zu aendern)
const springen = document.getElementById('springen');
if (springen) springen.addEventListener('click', ev => { ev.preventDefault(); inhalt.focus(); });

// Gruppen-Passwort: ohne Anmeldung auf diesem Geraet gibt es nur die Abfrage. Liefert, sobald das Passwort stimmt.
function passwortAbfrage() {
  return new Promise(fertig => {
    const pw = el('input', { type: 'password', required: true, autocomplete: 'current-password', 'aria-label': 'Gruppen-Passwort' });
    const merken = el('input', { type: 'checkbox' });
    const fehler = el('div', { class: 'fehlertext', role: 'alert' });
    const knopf = el('button', { type: 'submit', class: 'haupt', text: 'Weiter' });
    const form = el('form', { class: 'karte stapel eintragen', onsubmit: async ev => {
      ev.preventDefault();
      knopf.disabled = true;
      try {
        await T.api('POST', basis + '/anmelden', { passwort: pw.value, merken: merken.checked });
        fertig();
      } catch (e) { fehler.textContent = e.message; pw.select(); }
      knopf.disabled = false;
    } },
      el('h1', { class: 'dreieck', text: 'Gruppen-Passwort' }),
      el('p', { text: 'Euer Projekt ist mit einem Passwort geschützt. Ihr bekommt es von eurer Lehrkraft.' }),
      T.feld('Passwort', pw),
      el('label', { class: 'haken' }, merken, 'Auf diesem Gerät angemeldet bleiben (30 Tage)'),
      el('p', { class: 'leise klein-text', text: 'Nur auf dem eigenen Handy oder Tablet anhaken, nicht an Schul-PCs. Ohne Haken bleibt ihr angemeldet, bis der Browser geschlossen wird.' }),
      fehler, el('div', { class: 'zeile' }, knopf));
    T.setzen(inhalt, form);
    pw.focus();
  });
}

async function abmelden() {
  try { await T.api('POST', basis + '/abmelden', {}); } catch (e) { /* trotzdem neu laden */ }
  location.reload();
}

// Endet die Anmeldung der Gruppe unterwegs (Passwort geaendert, abgelaufen), wieder zur Abfrage
const apiOriginal = T.api;
let abgemeldet = false;
T.api = async (...args) => {
  try { return await apiOriginal(...args); } catch (e) {
    if (e.status === 401 && projekt && !abgemeldet) { abgemeldet = true; location.reload(); }
    throw e;
  }
};

async function start() {
  try {
    projekt = (await T.api('GET', basis)).projekt;
  } catch (e) {
    if (e.status === 401) { await passwortAbfrage(); return start(); }
    T.setzen(inhalt, el('div', { class: 'karte' },
      el('h1', { class: 'dreieck', text: 'Link nicht gültig' }),
      el('p', { text: e.message })));
    return;
  }
  document.getElementById('unter').textContent = projekt.titel;
  T.titel(projekt.titel);
  if (!projekt.mitglieder.length) projekt = await eintragen();
  leiste = T.reiterleiste(REITER.map(([k, lang, kurz, symbol]) => ({ schluessel: k, ziel: '#' + k, lang, kurz, symbol,
    zahl: k === 'anfragen' || k === 'bestellung' })));
  try { sessionStorage.setItem('trackingdrs-team', location.pathname); } catch (e) { /* ohne Speicher */ }   // fuer die Anleitung
  T.setzen(inhalt, teamKopf(), leiste, el('div', { class: 'reiter-hilfe-zeile' }, anleitung), mittOrt, hinweise, bereich);
  T.hoehenMerken();
  window.addEventListener('resize', T.hoehenMerken);
  window.addEventListener('hashchange', zeigen);
  Hilfe.teamKnopf(basis);
  zaehlerAbfragen = T.beobachten(async () => { const z = await T.api('GET', basis + '/zaehler'); zaehlerZeigen(z); return z; },
    v => T.meldung('Neue Antwort der Lehrkraft zu „' + v.titel + '“: ' + T.mdKlar(v.text), false, '#anfragen'));
  zeigen();
  if (reiterWahl() !== 'uebersicht') warnungenLaden();
}

start();
