// Gemeinsame Hilfen fuer alle Seiten: Schnittstelle, DOM-Bau ohne innerHTML, Meldungen, Dialoge, Kalenderwochen.
'use strict';

// Schul-Logo im Kopf: ohne hinterlegtes Logo (404) verschwindet das Bild
document.querySelectorAll('img.logo').forEach(img => {
  const weg = () => img.remove();
  if (img.complete && img.naturalWidth === 0) weg(); else img.addEventListener('error', weg);
});

const T = {
  NAME: 'Projektarbeit MT',   // Name der Seite (Titel, Kopfzeile); intern heisst das System TrackingDRS

  async api(methode, url, daten) {
    const kopf = { 'X-TrackingDRS': '1' };
    if (daten !== undefined) kopf['Content-Type'] = 'application/json';
    let antwort;
    try {
      antwort = await fetch(url, { method: methode, headers: kopf, credentials: 'same-origin',
        body: daten !== undefined ? JSON.stringify(daten) : undefined });
    } catch (e) {
      throw new Error('Keine Verbindung zum Server.');
    }
    let inhalt = {};
    try { inhalt = await antwort.json(); } catch (e) { /* leer */ }
    if (!antwort.ok) {
      const f = new Error(inhalt.fehler || 'Fehler ' + antwort.status);
      f.status = antwort.status;
      throw f;
    }
    return inhalt;
  },

  // el('div', {class: 'karte', onclick: fn}, 'Text', kindElement, [weitere])
  el(tag, attribute, ...kinder) {
    const e = document.createElement(tag);
    for (const [name, wert] of Object.entries(attribute || {})) {
      if (wert === null || wert === undefined || wert === false) continue;
      if (name.startsWith('on')) e.addEventListener(name.slice(2), wert);
      else if (name === 'class') e.className = wert;
      else if (name === 'text') e.textContent = wert;
      else if (name === 'value') e.value = wert;
      else if (name === 'checked') e.checked = true;
      else e.setAttribute(name, wert === true ? '' : wert);
    }
    const anhaengen = k => {
      if (k === null || k === undefined || k === false) return;
      if (Array.isArray(k)) k.forEach(anhaengen);
      else e.appendChild(typeof k === 'string' || typeof k === 'number' ? document.createTextNode(String(k)) : k);
    };
    kinder.forEach(anhaengen);
    return e;
  },

  leeren(e) { while (e.firstChild) e.removeChild(e.firstChild); return e; },

  // Bild gross ueber der Seite: Klick/Tippen, Escape oder der Knopf schliessen; danach geht der Fokus zurueck
  bildGross(url, titel) {
    const vorher = document.activeElement;
    const zu = () => { huelle.remove(); document.removeEventListener('keydown', taste); if (vorher && vorher.focus) vorher.focus(); };
    const taste = ev => { if (ev.key === 'Escape') zu(); };
    const knopf = T.el('button', { type: 'button', class: 'bild-zu', 'aria-label': 'Bild schließen', onclick: ev => { ev.stopPropagation(); zu(); } }, '✕');
    const huelle = T.el('div', { class: 'tafel-ansicht bild', role: 'dialog', 'aria-modal': 'true', 'aria-label': titel || 'Foto', onclick: zu },
      T.el('img', { src: url, alt: titel || 'Foto' }), T.el('div', { class: 'tafel-leiste' }, (titel || 'Foto') + ' · antippen oder Esc zum Schließen', knopf));
    document.addEventListener('keydown', taste);
    document.body.appendChild(huelle);
    knopf.focus();
  },

  // Inhalt ersetzen; null/false werden uebersprungen (Element.append wuerde "null" als Text einfuegen)
  setzen(e, ...kinder) {
    T.leeren(e);
    kinder.flat(Infinity).forEach(k => { if (k !== null && k !== undefined && k !== false) e.append(k); });
    return e;
  },

  // Kurze Einblendung unten rechts; mit ziel (Adresse) ein Link, der laenger stehen bleibt (Neues bei Anfragen)
  meldung(text, fehler, ziel) {
    let ort = document.getElementById('meldungen');
    if (!ort) { ort = T.el('div', { id: 'meldungen', 'aria-live': 'polite' }); document.body.appendChild(ort); }
    const m = ziel ? T.el('a', { class: 'meldung hinweis', href: ziel, onclick: () => m.remove() }, text)
      : T.el('div', { class: 'meldung' + (fehler ? ' fehler' : ''), text });
    ort.appendChild(m);
    setTimeout(() => m.remove(), ziel ? 12000 : fehler ? 7000 : 3500);
  },

  // Seitentitel mit der Zahl des Ungelesenen davor ("(2) Cockpit · Projektarbeit MT"), damit es im Browser-Tab auffaellt
  titel(text) { T.titelText = text; T.titelZeigen(); },
  titelZahl(n) { T.titelN = n; T.titelZeigen(); },
  titelZeigen() { document.title = (T.titelN ? '(' + T.titelN + ') ' : '') + (T.titelText ? T.titelText + ' · ' + T.NAME : T.NAME); },

  // Neues beobachten: laden() liefert {neu: [{id, nid, ...}]}; was seit dem letzten Abruf dazugekommen ist, geht an
  // melden(v). Der erste Abruf merkt sich nur den Stand, sonst poppt nach dem Oeffnen der Seite alles auf einmal auf.
  // Rueckgabe: Funktion fuer einen Abruf sofort (z. B. nachdem etwas gelesen wurde).
  beobachten(laden, melden, alle = 60000) {
    let gesehen = null;
    const schluessel = v => v.id + ':' + v.nid;
    async function abfragen() {
      let z;
      try { z = await laden(); } catch (e) { return; }
      const liste = z.neu || [];
      if (gesehen) liste.filter(v => !gesehen.has(schluessel(v))).forEach(melden);
      else gesehen = new Set();
      liste.forEach(v => gesehen.add(schluessel(v)));
    }
    abfragen();
    setInterval(abfragen, alle);
    return abfragen;
  },

  // Strichsymbole (24er Raster) fuer die Team-Reiter
  SYMBOLE: {
    refresh: 'M21 12a9 9 0 0 1-15.5 6.2L3 16M3 12a9 9 0 0 1 15.5-6.2L21 8M21 3v5h-5M3 21v-5h5',
    start: 'M3 11.5 12 4l9 7.5M5.5 9.5V20h4.5v-6h4v6h4.5V9.5',
    sheet: 'M3.5 4.5h17v15h-17zM3.5 9.5h17M3.5 14.5h17M9 4.5v15',
    bespr: 'M4 5h16v10.5H10L5.5 19.5v-4H4zM8 9.5h8M8 12.5h5',
    anfr: 'M3.5 6h17v12h-17zM3.5 7l8.5 6.5L20.5 7',
    fotos: 'M3.5 8h4l1.8-2.5h5.4L16.5 8h4v11h-17zM12 10.5a3.25 3.25 0 1 0 0 6.5a3.25 3.25 0 1 0 0-6.5',
    projekt: 'M3.5 6h6l2 2.5h9v10.5h-17z',
    // Anfragen (Lucide-Formen, ISC-Lizenz)
    eingang: 'M22 12h-6l-2 3h-4l-2-3H2M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z',
    wagen: 'M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12M8 20a1 1 0 1 0 0 2a1 1 0 1 0 0-2M19 20a1 1 0 1 0 0 2a1 1 0 1 0 0-2',
    glocke: 'M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0',
    glocke_aus: 'M8.7 3A6 6 0 0 1 18 8a21.3 21.3 0 0 0 .6 5M17 17H3s3-2 3-9a4.67 4.67 0 0 1 .3-1.7M10.3 21a1.94 1.94 0 0 0 3.4 0M2 2l20 20',
    person: 'M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2M12 3a4 4 0 1 0 0 8a4 4 0 1 0 0-8',
    frage: 'M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0-20M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3M12 17h.01',
    liste: 'M3 17l2 2 4-4M3 7l2 2 4-4M13 6h8M13 12h8M13 18h8',
    material: 'M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73zM12 22V12M3.3 7l8.7 5 8.7-5',
    abnahme: 'M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0-20M9 12l2 2 4-4',
    hilfe: 'M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0-20M4.93 4.93l4.24 4.24M14.83 9.17l4.24-4.24M14.83 14.83l4.24 4.24M9.17 14.83l-4.24 4.24M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8',
    kalender: 'M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM16 2v4M8 2v4M3 10h18',
    // Tafel-Werkzeuge
    zeiger: 'M4.04 4.69a.5.5 0 0 1 .65-.65l16 6.5a.5.5 0 0 1-.06.95l-6.12 1.58a2 2 0 0 0-1.44 1.44l-1.58 6.12a.5.5 0 0 1-.95.06z',
    stift: 'M21.17 6.81a2.82 2.82 0 0 0-3.99-3.99L3.84 16.17a2 2 0 0 0-.5.83l-1.32 4.35a.5.5 0 0 0 .62.62l4.35-1.32a2 2 0 0 0 .83-.5zM15 5l4 4',
    marker: 'M9 11l-6 6v3h9l3-3M22 12l-4.6 4.6a2 2 0 0 1-2.8 0l-5.2-5.2a2 2 0 0 1 0-2.8L14 4',
    pfeil: 'M7 17 17 7M7 7h10v10',
    radierer: 'M7 21l-4.3-4.3c-1-1-1-2.5 0-3.4l9.6-9.6c1-1 2.5-1 3.4 0l5.6 5.6c1 1 1 2.5 0 3.4L13 21M22 21H7M5 11l9 9',
    postit: 'M16 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V8zM15 3v4a2 2 0 0 0 2 2h4',
    rahmen: 'M22 6H2M22 18H2M6 2v20M18 2v20',
    sticker: 'M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0-20M8 14s1.5 2 4 2 4-2 4-2M9 9h.01M15 9h.01',
    zurueck: 'M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11',
    vor: 'M15 14l5-5-5-5M20 9H9.5a5.5 5.5 0 0 0 0 11H13',
    laden: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3',
    bild: 'M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM9 7a2 2 0 1 0 0 4a2 2 0 1 0 0-4M21 15l-3.09-3.09a2 2 0 0 0-2.82 0L6 21',
    // Formatleiste (Lucide-Formen, ISC-Lizenz)
    md_fett: 'M6 12h9a4 4 0 0 1 0 8H7a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h7a4 4 0 0 1 0 8',
    md_kursiv: 'M19 4h-9M14 20H5M15 4 9 20',
    md_durch: 'M16 4H9a3 3 0 0 0-2.83 4M14 12a4 4 0 0 1 0 8H6M4 12h16',
    md_punkte: 'M3 12h.01M3 18h.01M3 6h.01M8 12h13M8 18h13M8 6h13',
    md_nummern: 'M10 12h11M10 18h11M10 6h11M4 10h2M4 6h1v4M6 18H4c0-1 2-2 2-3s-1-1.5-2-1',
    md_liste: 'M3 17l2 2 4-4M3 7l2 2 4-4M13 6h8M13 12h8M13 18h8',
    auge: 'M2.06 12.35a1 1 0 0 1 0-.7 10.75 10.75 0 0 1 19.88 0 1 1 0 0 1 0 .7 10.75 10.75 0 0 1-19.88 0M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6',
    // Sticker
    st_idee: 'M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5M9 18h6M10 22h4',
    st_problem: 'M21.73 18l-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3M12 9v4M12 17h.01',
    st_frage: 'M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0-20M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3M12 17h.01',
    st_ok: 'M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0-20M9 12l2 2 4-4',
    st_nein: 'M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0-20M15 9l-6 6M9 9l6 6',
    st_stern: 'M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01z',
    st_ziel: 'M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0-20M12 6a6 6 0 1 0 0 12a6 6 0 1 0 0-12M12 10a2 2 0 1 0 0 4a2 2 0 1 0 0-4',
    st_uhr: 'M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0-20M12 6v6l4 2',
    st_flagge: 'M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1zM4 22v-7',
    st_gut: 'M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88z',
    st_schlecht: 'M17 14V2M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88z',
    st_team: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 3a4 4 0 1 0 0 8a4 4 0 1 0 0-8M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75',
    st_fertigung: 'M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94z',
    st_elektrik: 'M13 2 3 14h9l-1 8 10-12h-9z',
    st_mechanik: 'M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6M12 5a7 7 0 1 0 0 14a7 7 0 1 0 0-14M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1',
    st_programm: 'M16 18l6-6-6-6M8 6l-6 6 6 6',
    st_material: 'M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73zM12 22V12M3.3 7l8.7 5 8.7-5',
    st_mass: 'M21.3 15.3a2.4 2.4 0 0 1 0 3.4l-2.6 2.6a2.4 2.4 0 0 1-3.4 0L2.7 8.7a2.41 2.41 0 0 1 0-3.4l2.6-2.6a2.41 2.41 0 0 1 3.4 0zM14.5 12.5l2-2M11.5 9.5l2-2M8.5 6.5l2-2M17.5 15.5l2-2',
  },
  // Reiterleiste (Team-Ansicht und Projektseite der Lehrkraft): klebt unter der Kopfzeile, am Handy feste Leiste unten.
  // eintraege: [{schluessel, ziel, lang, kurz, symbol, zahl}], zahl = Platz fuer einen roten Zaehler
  reiterleiste(eintraege) {
    document.body.classList.add('mit-unterleiste');
    return T.el('nav', { class: 'reiterleiste', 'aria-label': 'Bereiche' }, eintraege.map(r =>
      T.el('a', { href: r.ziel, 'data-reiter': r.schluessel, title: r.lang }, T.symbol(r.symbol), T.el('span', { class: 'lang', text: r.lang }),
        T.el('span', { class: 'kurz', text: r.kurz }), r.zahl ? T.el('span', { class: 'reiter-zahl', hidden: true }) : null)));
  },
  reiterAktiv(leiste, schluessel) {
    leiste.querySelectorAll('a').forEach(a => {
      a.classList.toggle('an', a.dataset.reiter === schluessel);
      if (a.dataset.reiter === schluessel) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
  },
  reiterZahl(leiste, n, titel, schluessel) {
    const b = leiste && leiste.querySelector(schluessel ? 'a[data-reiter="' + schluessel + '"] .reiter-zahl' : '.reiter-zahl');
    if (!b) return;
    b.textContent = String(n);
    b.hidden = !n;
    b.title = titel || '';
    const a = b.closest('a');   // Screenreader: die Zahl allein sagt nichts, der Link nennt sie mit
    if (a) { if (n) a.setAttribute('aria-label', a.title + ': ' + (titel || n)); else a.removeAttribute('aria-label'); }
  },
  // Hoehe von Kopfzeile und Reiterleiste, damit Klebendes (Reiter, Seitenleiste im Sheet) darunter bleibt
  hoehenMerken() {
    const kopf = document.querySelector('header.kopf'), leiste = document.querySelector('.reiterleiste');
    const wurzel = document.documentElement.style;
    if (kopf) wurzel.setProperty('--kopf-h', kopf.offsetHeight + 'px');
    if (leiste) wurzel.setProperty('--reiter-h', leiste.offsetHeight + 'px');
  },

  // Seite neu laden (0.30.1, wie im Lehrerkalender): Knopf in der installierten App, dort fehlt die Browserleiste.
  // Erst das gerade bearbeitete Feld verlassen, damit es wie gewohnt beim Verlassen speichert.
  async neuLaden() {
    const feld = document.activeElement;
    if (feld && feld !== document.body && typeof feld.blur === 'function') feld.blur();
    await new Promise(r => setTimeout(r, 400));
    location.reload();
  },
  // per CSS (Klasse nur-app) nur sichtbar, wenn die Seite als App im eigenen Fenster laeuft
  neuLadenKnopf(klasse) {
    return T.el('button', { type: 'button', class: (klasse ? klasse + ' ' : '') + 'nur-app neu-laden', title: 'Seite neu laden (F5)',
      'aria-label': 'Seite neu laden', onclick: () => T.neuLaden() }, T.symbol('refresh'));
  },

  // PDF in der App zeigen (0.30.3): als Ebene ueber der Seite mit "✕ Schließen", ohne neues Fenster – ein Fenster
  // der installierten App (iPhone, Android, Windows, Linux) hat weder Zurueck noch Schliessen. Am PC zeigt die Ebene
  // das PDF mit dem Betrachter des Browsers (drucken, speichern); am Handy/Tablet kann die App PDFs nicht einbetten,
  // dort gibt es "Teilen / Sichern" (Teilen-Menue: drucken, in Dateien sichern, weitergeben) und unter Android den
  // Download. ziel: Adresse oder async-Funktion, die nach einer Vorarbeit die Adresse liefert.
  pdfOeffnen(ziel, titel = 'PDF') {
    const el = T.el;
    const ios = /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    const vorschau = navigator.pdfViewerEnabled !== false && matchMedia('(pointer: fine)').matches && !ios;
    const knoepfe = el('span', { class: 'pdf-knoepfe' });
    const inhalt = el('div', { class: 'pdf-inhalt' }, el('p', { class: 'leise', text: 'PDF wird erstellt …' }));
    const zu = el('button', { type: 'button', class: 'haupt pdf-zu', onclick: () => schliessen() }, '✕ Schließen');
    const d = el('dialog', { class: 'pdf-ebene', 'aria-label': titel },
      el('div', { class: 'pdf-leiste' }, zu, el('strong', { class: 'pdf-titel', text: titel }), knoepfe), inhalt);
    let blobUrl = null;
    const schliessen = () => { d.close(); d.remove(); if (blobUrl) URL.revokeObjectURL(blobUrl); };
    d.addEventListener('cancel', ev => { ev.preventDefault(); schliessen(); });
    document.body.appendChild(d);
    d.showModal();
    zu.focus();
    return (async () => {
      try {
        const url = typeof ziel === 'string' ? ziel : await ziel();
        const antwort = await fetch(url, { credentials: 'same-origin' });
        if (!antwort.ok) {
          let text = 'Fehler ' + antwort.status;
          try { text = (await antwort.json()).fehler || text; } catch (e) { /* leer */ }
          throw new Error(text);
        }
        const name = decodeURIComponent(((antwort.headers.get('Content-Disposition') || '').match(/filename\*=UTF-8''(.+)$/) || [])[1] || 'datei.pdf');
        const blob = await antwort.blob();
        if (!d.isConnected) return;
        blobUrl = URL.createObjectURL(blob);
        const datei = new File([blob], name, { type: 'application/pdf' });
        const teilbar = !!(navigator.canShare && navigator.canShare({ files: [datei] }));
        if (teilbar && !vorschau) knoepfe.appendChild(el('button', { type: 'button', onclick: async () => {
          try { await navigator.share({ files: [datei], title: name }); } catch (e) { /* abgebrochen */ }
        } }, 'Teilen / Sichern'));
        if (!ios) knoepfe.appendChild(el('a', { class: 'knopf', href: blobUrl, download: name }, 'Herunterladen'));
        if (vorschau) {
          T.setzen(inhalt, el('iframe', { class: 'pdf-rahmen', title: name, src: url + (url.includes('?') ? '&' : '?') + 'ansehen=1' }));
        } else {
          T.setzen(inhalt, el('div', { class: 'pdf-hinweis' },
            el('p', {}, el('strong', { text: name }), ' ist fertig.'),
            el('p', { class: 'leise', text: teilbar
              ? '„Teilen / Sichern“ öffnet das Teilen-Menü: dort drucken, in Dateien sichern oder weitergeben.'
              : '„Herunterladen“ legt das PDF in deinen Downloads ab.' })));
        }
      } catch (e) {
        if (d.isConnected) T.setzen(inhalt, el('p', { class: 'fehlertext', role: 'alert', text: e.message }));
      }
    })();
  },

  symbol(name) {
    const ns = 'http://www.w3.org/2000/svg';
    const s = document.createElementNS(ns, 'svg');
    s.setAttribute('viewBox', '0 0 24 24');
    s.setAttribute('aria-hidden', 'true');
    s.setAttribute('class', 'symbol');
    const p = document.createElementNS(ns, 'path');
    p.setAttribute('d', T.SYMBOLE[name]);
    s.appendChild(p);
    return s;
  },

  // Dialog mit Formular. felder: Element(e) im Formular. Rueckgabe: Promise, das mit dem Ergebnis von speichern()
  // aufgeloest wird (oder null bei Abbrechen). speichern(form) darf einen Fehler werfen: er erscheint im Dialog.
  dialog({ titel, inhalt, knopf = 'Speichern', abbrechen = 'Abbrechen', speichern, gefaehrlich = false, fest = false }) {
    return new Promise(fertig => {
      const fehler = T.el('div', { class: 'fehlertext', role: 'alert' });
      const ok = T.el('button', { type: 'submit', class: gefaehrlich ? 'warnen' : 'haupt', text: knopf });
      const form = T.el('form', { method: 'dialog' },
        T.el('h2', { class: 'dreieck', text: titel }), inhalt, fehler,
        T.el('div', { class: 'knoepfe' },
          abbrechen && !fest ? T.el('button', { type: 'button', value: 'nein', text: abbrechen, onclick: () => schliessen(null) }) : null, ok));
      const d = T.el('dialog', {}, form);
      const schliessen = wert => { d.close(); d.remove(); fertig(wert); };
      d.addEventListener('cancel', ev => { ev.preventDefault(); if (!fest) schliessen(null); });
      form.addEventListener('submit', async ev => {
        ev.preventDefault();
        fehler.textContent = '';
        ok.disabled = true;
        try { schliessen(speichern ? await speichern(form) : true); }
        catch (e) { fehler.textContent = e.message; ok.disabled = false; }
      });
      document.body.appendChild(d);
      d.showModal();
      const erstes = form.querySelector('input:not([type=hidden]):not([readonly]), select, textarea');
      if (erstes) erstes.focus();
    });
  },

  feld(beschriftung, eingabe, hilfe) {
    if (eingabe && eingabe.mdHuelle) {   // Textfeld mit Formatleiste: kein <label> (sonst gehoerte es zum ersten Knopf der Leiste)
      eingabe.setAttribute('aria-label', beschriftung);
      return T.el('div', { class: 'feld', role: 'group', 'aria-label': beschriftung }, T.el('span', { text: beschriftung }), eingabe.mdHuelle,
        hilfe ? T.el('span', { class: 'hilfe', text: hilfe }) : null);
    }
    return T.el('label', { class: 'feld' }, beschriftung, eingabe, hilfe ? T.el('span', { class: 'hilfe', text: hilfe }) : null);
  },

  // --- Formatierter Text (kleine Markdown-Teilmenge, gleich wie app/md.py) ---
  // Zeilen: "- Punkt", "1. Schritt", "- [ ] offen" / "- [x] erledigt", Leerzeile = Absatz. In der Zeile: **fett**, *kursiv*,
  // ~~durchgestrichen~~, ==markiert==; \* zeigt ein Sternchen. Alles wird als DOM gebaut (kein innerHTML).
  mdBloecke(text) {
    const bloecke = [];
    for (const zeile of String(text || '').replace(/\r\n?/g, '\n').split('\n')) {
      let m;
      if ((m = /^\s*[-*•]\s+\[( |x|X)\]\s?(.*)$/.exec(zeile))) bloecke.push({ art: 'haken', an: m[1] !== ' ', text: m[2] });
      else if ((m = /^\s*[-*•]\s+(.*)$/.exec(zeile))) bloecke.push({ art: 'punkt', text: m[1] });
      else if ((m = /^\s*(\d{1,3})[.)]\s+(.*)$/.exec(zeile))) bloecke.push({ art: 'nummer', nr: Number(m[1]), text: m[2] });
      else if (!zeile.trim()) bloecke.push({ art: 'leer', text: '' });
      else bloecke.push({ art: 'zeile', text: zeile });
    }
    while (bloecke.length && bloecke[bloecke.length - 1].art === 'leer') bloecke.pop();
    while (bloecke.length && bloecke[0].art === 'leer') bloecke.shift();
    return bloecke;
  },
  // Text einer Zeile in Stuecke mit Auszeichnung: [{t, f: {b, i, s, m}}]
  mdTeile(text, f = {}) {
    const ZEICHEN = [['**', 'b'], ['~~', 's'], ['==', 'm'], ['*', 'i']];
    const aus = [];
    let puffer = '', i = 0;
    const leeren = () => { if (puffer) aus.push({ t: puffer, f }); puffer = ''; };
    while (i < text.length) {
      if (text[i] === '\\' && '*~=\\-'.includes(text[i + 1] || 'x')) { puffer += text[i + 1]; i += 2; continue; }
      let treffer = false;
      for (const [z, k] of ZEICHEN) {
        if (!text.startsWith(z, i) || f[k]) continue;
        const innen = i + z.length;
        if (innen >= text.length || text[innen] === ' ') continue;
        let j = text.indexOf(z, innen + 1);
        if (z === '**') while (j > 0 && text[j + 2] === '*') j += 1;   // "***" am Ende: das letzte Paar schliesst fett
        if (z === '*') while (j > 0 && (text[j + 1] === '*' || text[j - 1] === '*')) j = text.indexOf(z, j + 2);
        if (j < 0 || text[j - 1] === ' ') continue;
        leeren();
        aus.push(...T.mdTeile(text.slice(innen, j), Object.assign({}, f, { [k]: true })));
        i = j + z.length;
        treffer = true;
        break;
      }
      if (!treffer) { puffer += text[i]; i += 1; }
    }
    leeren();
    return aus;
  },
  mdZeile(text) {
    return T.mdTeile(text).map(s => {
      let k = document.createTextNode(s.t);
      if (s.f.m) k = T.el('mark', {}, k);
      if (s.f.s) k = T.el('s', {}, k);
      if (s.f.i) k = T.el('em', {}, k);
      if (s.f.b) k = T.el('strong', {}, k);
      return k;
    });
  },
  // Antworten der Lehrkraefte an einem Post-it (0.25.0): je Lehrkraft eine, "GOB: …"
  postitAntworten(liste, klasse) {
    if (!liste || !liste.length) return null;
    return T.el('div', { class: 'pi-antw' + (klasse ? ' ' + klasse : '') }, liste.map(a => T.el('div', { class: 'antw', title: T.zeitText(a.zeit) },
      T.el('b', { class: 'antw-wer', text: a.wer + ':' }), T.md(a.text, 'antw-text'))));
  },
  // Frage, Thema oder Idee, die eine Lehrkraft eingebracht hat (0.31.0): auf der Tafel, beim Team und in der Lehreransicht
  // erkennbar mit "von GOB". Auftraege, Absprachen und Meilensteine kommen ohnehin von der Lehrkraft.
  vonLehrkraft(e) {
    return !!e && e.wer_art === 'lehrkraft' && !!e.wer && ['frage', 'thema', 'idee'].includes(e.art);
  },
  lkMarke(e) {
    return T.vonLehrkraft(e) ? T.el('span', { class: 'chip lk-marke', title: 'von der Lehrkraft ' + e.wer.toUpperCase(),
      text: 'von ' + e.wer.toUpperCase() }) : null;
  },
  // Plakette zum Vorgang aus einem Post-it: Stand der Anfrage, antippbar (ziel: Adresse des Vorgangs)
  anfragePlakette(a, ziel) {
    if (!a) return null;
    const text = a.stand === 'erledigt' ? (a.status === 'zurueckgezogen' ? 'Anfrage zurückgezogen' : 'Anfrage erledigt ✓')
      : a.stand === 'bearbeitung' ? 'Anfrage läuft' : 'Anfrage neu';
    return T.el(ziel ? 'a' : 'span', { class: 'anfr-plakette st-' + a.stand, href: ziel || null, target: ziel && ziel.startsWith('/') ? '_blank' : null,
      rel: ziel && ziel.startsWith('/') ? 'noopener' : null, title: (a.angelegt_von ? 'von ' + a.angelegt_von + ' gestartet · ' : '') + 'Vorgang öffnen',
      onclick: ev => ev.stopPropagation(), onpointerdown: ev => ev.stopPropagation() }, '✉ ' + text);
  },
  // Formatierter Text als Element (div.md + klasse); leer -> leeres div. haken(nr, an): Kaestchen der Abhakliste werden
  // Knoepfe (nr zaehlt ab 0 in der Reihenfolge des Textes), sonst nur Anzeige.
  md(text, klasse, haken) {
    const aus = T.el('div', { class: 'md' + (klasse ? ' ' + klasse : '') });
    let liste = null, nr = 0;
    for (const b of T.mdBloecke(text)) {
      const listenArt = b.art === 'punkt' ? 'ul' : b.art === 'nummer' ? 'ol' : b.art === 'haken' ? 'ul.haken' : null;
      if (!listenArt) liste = null;
      if (b.art === 'leer') { aus.appendChild(T.el('div', { class: 'md-abstand' })); continue; }
      if (b.art === 'zeile') { aus.appendChild(T.el('div', { class: 'md-z' }, T.mdZeile(b.text))); continue; }
      if (!liste || liste.dataset.art !== listenArt) {
        liste = T.el(listenArt === 'ol' ? 'ol' : 'ul', { class: listenArt === 'ul.haken' ? 'md-haken' : null, 'data-art': listenArt,
          start: b.art === 'nummer' && b.nr !== 1 ? String(b.nr) : null });
        aus.appendChild(liste);
      }
      if (b.art === 'haken' && haken) {
        const n = nr++;
        liste.appendChild(T.el('li', { class: b.an ? 'an' : '' },
          T.el('button', { type: 'button', class: 'md-kasten knopf-kasten', role: 'checkbox', 'aria-checked': b.an ? 'true' : 'false',
            'aria-label': (b.an ? 'abgehakt: ' : 'offen: ') + T.mdTeile(b.text).map(s => s.t).join(''), 'data-nr': String(n), text: b.an ? '✓' : '',
            onclick: ev => { ev.stopPropagation(); haken(n, !b.an); } }), T.mdZeile(b.text)));
        continue;
      }
      liste.appendChild(b.art === 'haken'
        ? T.el('li', { class: b.an ? 'an' : '' }, T.el('span', { class: 'md-kasten', 'aria-hidden': 'true', text: b.an ? '✓' : '' }),
          T.el('span', { class: 'versteckt', text: b.an ? 'erledigt: ' : 'offen: ' }), T.mdZeile(b.text))
        : T.el('li', {}, T.mdZeile(b.text)));
    }
    return aus;
  },
  // Einzeiliger Klartext ohne Zeichen (Titel, Meldungen, Verlauf): Zeilen mit " · " verbunden
  mdKlar(text) {
    return T.mdBloecke(text).filter(b => b.art !== 'leer').map(b => (b.art === 'nummer' ? b.nr + '. ' : '') +
      T.mdTeile(b.text).map(s => s.t).join('')).join(' · ');
  },

  // Mehrzeiliges Textfeld mit kleiner Formatleiste und Vorschau. Gibt das <textarea> zurueck (value wie gewohnt);
  // eingabe.mdHuelle ist das, was in die Seite kommt (T.feld erkennt es). Strg+B/I formatieren, Strg+Enter schickt
  // das Formular ab (bzw. ruft absenden()), Enter in einer Liste setzt sie fort.
  mdText({ value = '', maxlength = '500', rows = '3', placeholder = '', required = false, klasse = '', absenden = null,
    hinweis = 'Enter: neue Zeile · Strg+Enter: speichern' } = {}) {
    const ta = T.el('textarea', { class: 'md-eingabe ' + klasse, rows, maxlength, placeholder, required, value });
    const vorschau = T.el('div', { class: 'md-vorschau', 'aria-live': 'off' });
    const zaehler = T.el('span', { class: 'md-zaehler' });
    const SPEICHER = 'tdrs-md-vorschau';
    let zeigen = true;
    try { zeigen = localStorage.getItem(SPEICHER) !== 'aus'; } catch (e) { /* Vorgabe: an */ }
    const auffrischen = () => {
      const hat = ta.value.trim() !== '';
      T.setzen(vorschau, hat ? T.md(ta.value) : null);
      vorschau.hidden = !zeigen || !hat;
      zaehler.textContent = ta.value.length + ' / ' + maxlength;
    };
    const geaendert = () => { ta.dispatchEvent(new Event('input', { bubbles: true })); };

    // markierten Text in Zeichen einschliessen (oder wieder herausnehmen)
    function umschliessen(z) {
      const a = ta.selectionStart, e = ta.selectionEnd, v = ta.value;
      const sel = v.slice(a, e);
      if (sel.startsWith(z) && sel.endsWith(z) && sel.length >= 2 * z.length) {
        ta.setRangeText(sel.slice(z.length, sel.length - z.length), a, e, 'select');
      } else if (v.slice(a - z.length, a) === z && v.slice(e, e + z.length) === z) {
        ta.setRangeText(sel, a - z.length, e + z.length, 'select');
      } else {
        ta.setRangeText(z + (sel || '') + z, a, e, 'end');
        if (!sel) ta.setSelectionRange(a + z.length, a + z.length);
        else ta.setSelectionRange(a + z.length, e + z.length);
      }
      ta.focus();
      geaendert();
    }
    // Zeilen der Markierung zu einer Liste machen (oder die Liste aufheben)
    function liste(art) {
      const v = ta.value;
      const a = v.lastIndexOf('\n', ta.selectionStart - 1) + 1;
      let e = v.indexOf('\n', Math.max(ta.selectionEnd - (ta.selectionEnd > ta.selectionStart ? 1 : 0), ta.selectionStart));
      if (e < 0) e = v.length;
      const zeilen = v.slice(a, e).split('\n');
      const muster = { punkt: /^\s*[-*•]\s+(?!\[[ xX]\])/, nummer: /^\s*\d{1,3}[.)]\s+/, haken: /^\s*[-*•]\s+\[[ xX]\]\s?/ };
      const alle = /^\s*(?:[-*•]\s+\[[ xX]\]\s?|[-*•]\s+|\d{1,3}[.)]\s+)/;
      const schon = zeilen.every(z => !z.trim() || muster[art].test(z));
      const neu = zeilen.map((z, i) => {
        const rein = z.replace(alle, '');
        if (schon) return rein;
        if (!z.trim() && zeilen.length > 1) return z;
        return (art === 'punkt' ? '- ' : art === 'nummer' ? (i + 1) + '. ' : '- [ ] ') + rein;
      }).join('\n');
      ta.setRangeText(neu, a, e, 'end');
      ta.focus();
      geaendert();
    }
    const KNOEPFE = [
      ['fett', 'Fett (Strg+B)', () => umschliessen('**')], ['kursiv', 'Kursiv (Strg+I)', () => umschliessen('*')],
      ['durch', 'Durchgestrichen', () => umschliessen('~~')], ['marker', 'Textmarker', () => umschliessen('==')], null,
      ['punkte', 'Aufzählung', () => liste('punkt')], ['nummern', 'Nummerierte Liste', () => liste('nummer')],
      ['liste', 'Abhakliste', () => liste('haken')]];
    const vorschauKnopf = T.el('button', { type: 'button', class: 'md-vk', 'aria-pressed': String(zeigen), title: 'Vorschau ein- oder ausblenden',
      onclick: () => {
        zeigen = !zeigen;
        vorschauKnopf.setAttribute('aria-pressed', String(zeigen));
        try { localStorage.setItem(SPEICHER, zeigen ? 'an' : 'aus'); } catch (e) { /* gilt bis zum Neuladen */ }
        auffrischen();
      } }, T.symbol('auge'), T.el('span', { text: 'Vorschau' }));
    const leiste = T.el('div', { class: 'md-leiste', role: 'toolbar', 'aria-label': 'Text formatieren' },
      KNOEPFE.map(k => k ? T.el('button', { type: 'button', class: 'md-k' + (k[0] === 'marker' ? ' marker' : ''), title: k[1], 'aria-label': k[1],
        onmousedown: ev => ev.preventDefault(), onclick: k[2] }, T.symbol(k[0] === 'marker' ? 'marker' : 'md_' + k[0]))
        : T.el('span', { class: 'md-trenner', 'aria-hidden': 'true' })),
      vorschauKnopf);

    ta.addEventListener('input', auffrischen);
    ta.addEventListener('keydown', ev => {
      const strg = ev.ctrlKey || ev.metaKey;
      if (strg && (ev.key === 'b' || ev.key === 'B')) { ev.preventDefault(); umschliessen('**'); return; }
      if (strg && (ev.key === 'i' || ev.key === 'I')) { ev.preventDefault(); umschliessen('*'); return; }
      if (strg && ev.key === 'Enter') {
        ev.preventDefault();
        if (absenden) absenden(); else if (ta.form) ta.form.requestSubmit();
        return;
      }
      if (ev.key === 'Enter' && !ev.shiftKey && ta.selectionStart === ta.selectionEnd) {   // Liste fortsetzen
        const v = ta.value, p = ta.selectionStart, anfang = v.lastIndexOf('\n', p - 1) + 1;
        const zeile = v.slice(anfang, p);
        const m = /^(\s*)(?:([-*•])\s+(\[[ xX]\]\s?)?|(\d{1,3})([.)])\s+)/.exec(zeile);
        if (!m) return;
        ev.preventDefault();
        if (zeile.trim() === m[0].trim()) { ta.setRangeText('', anfang, p, 'end'); geaendert(); return; }   // leerer Punkt beendet die Liste
        const weiter = m[4] ? m[1] + (Number(m[4]) + 1) + m[5] + ' ' : m[1] + m[2] + ' ' + (m[3] ? '[ ] ' : '');
        ta.setRangeText('\n' + weiter, p, p, 'end');
        geaendert();
      }
    });
    ta.mdHuelle = T.el('div', { class: 'md-huelle' }, leiste, ta,
      T.el('div', { class: 'md-fuss' }, T.el('span', { text: hinweis }), zaehler), vorschau);
    auffrischen();
    return ta;
  },

  // ISO-Kalenderwoche
  kw(datum) {
    const d = new Date(Date.UTC(datum.getFullYear(), datum.getMonth(), datum.getDate()));
    const tag = d.getUTCDay() || 7;
    d.setUTCDate(d.getUTCDate() + 4 - tag);
    const jahresanfang = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
    return Math.ceil(((d - jahresanfang) / 86400000 + 1) / 7);
  },
  datum(text) { return new Date(text.slice(0, 10) + 'T12:00:00'); },
  kwText(text) { return 'KW ' + T.kw(T.datum(text)); },
  // Besprechungsschluessel: eine Woche ('2026-11-02') oder eine Zusatzbesprechung ('2026-11-05T16:00', 0.27.0)
  istOnline(w) { return typeof w === 'string' && w.length > 10 && w[10] === 'T'; },
  besprechungName(w) { return T.istOnline(w) ? 'Zusatzbesprechung ' + T.kurzTag(w) + ', ' + w.slice(11, 16) : 'Besprechung ' + T.kwText(w); },
  wocheVon(text) {   // Montag der Woche als ISO-Datum
    const d = T.datum(text);
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return T.isoDatum(d);
  },
  // Knopf zum Link einer Online-Besprechung (oeffnet in einem neuen Tab); ohne Link nichts
  onlineKnopf(termin, klasse) {
    return termin && termin.link ? T.el('a', { class: 'knopf ' + (klasse || 'haupt'), href: termin.link, target: '_blank',
      rel: 'noopener noreferrer' }, '▶ Zur Online-Besprechung') : null;
  },
  zeitraum(start, ende) {
    const s = T.datum(start), e = T.datum(ende);
    return 'KW ' + T.kw(s) + '/' + s.getFullYear() + ' bis KW ' + T.kw(e) + '/' + e.getFullYear();
  },
  tagText(text) {
    const d = T.datum(text);
    return d.toLocaleDateString('de-DE', { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric' });
  },
  zeitText(text) {
    if (!text) return '';
    const d = new Date(text);
    return d.toLocaleDateString('de-DE', { weekday: 'short', day: '2-digit', month: '2-digit' }) + ' ' +
      d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  },
  // '2026-11-09T18:00:00' -> 'Mo 09.11., 18:00' (ohne Umrechnung: die Zeiten sind Schulzeit)
  zeitpunkt(text) {
    if (!text) return '';
    const d = T.datum(text);
    return T.TAGE[d.getDay()] + ' ' + text.slice(8, 10) + '.' + text.slice(5, 7) + '., ' + text.slice(11, 16);
  },
  // '2026-11-03' -> 'Di 03.11.'
  kurzTag(text) {
    const d = T.datum(text);
    return T.TAGE[d.getDay()] + ' ' + text.slice(8, 10) + '.' + text.slice(5, 7) + '.';
  },
  TAGE: ['So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa'],
  isoDatum(d) {
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  },

  // Chips eines Projekts: Test, Hauptbetreuung (★, nur wenn mehrere betreuen oder es jemand anderes ist), Tags.
  // p braucht test, haupt, haupt_id, tags; betreuende = Zahl der Lehrkraefte, ich = eigene Lehrkraft-ID.
  projektChips(p, betreuende, ich) {
    const chips = [];
    if (p.test) chips.push(T.el('span', { class: 'chip test', title: 'Testprojekt: im Cockpit ausgeblendet, ohne Warnungen, nicht in Sammelbestellungen', text: 'Test' }));
    if (p.haupt && (betreuende > 1 || p.haupt_id !== ich)) {
      chips.push(T.el('span', { class: 'chip haupt' + (p.haupt_id === ich ? ' ich' : ''),
        title: p.haupt_id === ich ? 'Du hast die Hauptbetreuung' : 'Hauptbetreuung: ' + p.haupt.toUpperCase(), text: '★ ' + p.haupt.toUpperCase() }));
    }
    (p.tags || []).forEach(t => chips.push(T.el('span', { class: 'chip tag', text: '#' + t })));
    return chips;
  },

  // Eingabe fuer Tags: Komma-getrennt, darunter vorhandene Tags zum Antippen
  tagEingabe(liste, alle) {
    const eingabe = T.el('input', { maxlength: '220', value: (liste || []).join(', '), placeholder: 'z. B. Robotik, 2. Lehrjahr' });
    const jetzt = () => eingabe.value.split(',').map(t => t.trim().replace(/^#+/, '')).filter(Boolean);
    const vorschlaege = T.el('div', { class: 'tag-vorschlaege' });
    const zeigen = () => {
      const da = new Set(jetzt().map(t => t.toLowerCase()));
      T.setzen(vorschlaege, (alle || []).filter(t => !da.has(t.toLowerCase())).map(t => T.el('button', { type: 'button', class: 'chip tag',
        onclick: () => { eingabe.value = jetzt().concat(t).join(', '); zeigen(); } }, '+ #' + t)));
    };
    eingabe.addEventListener('input', zeigen);
    zeigen();
    return { feld: T.el('div', { class: 'stapel-eng' }, T.feld('Tags', eingabe, 'Komma-getrennt, höchstens 8. Zum Filtern in Cockpit und Projektübersicht.'),
      vorschlaege), wert: jetzt };
  },

  // Ereignis aus dem Verlauf als Satz
  verlaufText(e) {
    const d = e.daten || {};
    const kw = w => w ? T.kwText(w) : 'keine';
    const ampel = a => ({ g: 'grün', y: 'gelb', r: 'rot' })[a] || 'leer';
    const tagKurz = t => t ? t.slice(8, 10) + '.' + t.slice(5, 7) + '.' : '–';
    const texte = {
      projekt_angelegt: () => 'Projekt angelegt',
      projekt_geaendert: () => 'Projekt geändert: ' + Object.keys(d).map(k => ({ titel: 'Titel', klasse: 'Klasse',
        schuljahr: 'Schuljahr', beschreibung: 'Beschreibung', start: 'Start', ende: 'Ende' })[k] || k).join(', '),
      lehrkraefte_geaendert: () => 'Betreuung jetzt: ' + d.lehrkraefte.map(k => k.toUpperCase()).join(', '),
      team_passwort: () => 'Gruppen-Passwort ' + d.aktion,
      hauptbetreuung_geaendert: () => d.kuerzel ? 'Hauptbetreuung jetzt: ' + d.kuerzel.toUpperCase() : 'Keine Hauptbetreuung mehr',
      tags_geaendert: () => (d.tags || []).length ? 'Tags jetzt: ' + d.tags.map(t => '#' + t).join(' ') : 'Alle Tags entfernt',
      test_geaendert: () => d.test ? 'Als Testprojekt markiert' : 'Kein Testprojekt mehr',
      mitglied_angelegt: () => 'Teammitglied ' + d.name + ' hinzugefügt',
      mitglied_geaendert: () => 'Teammitglied ' + d.name + (d.aktiv ? ' geändert' : ' deaktiviert'),
      link_erneuert: () => 'Team-Link erneuert, der alte gilt nicht mehr',
      archiviert: () => 'Projekt archiviert',
      reaktiviert: () => 'Projekt wieder aktiv',
      aufgabe_neu: () => 'Tätigkeit „' + d.titel + '“ angelegt (' + d.phase + ')' + (d.kuerzel ? ', verantwortlich ' + d.kuerzel : ''),
      titel: () => 'umbenannt: „' + d.alt + '“ → „' + d.titel + '“',
      verantwortlich: () => '„' + d.titel + '“: verantwortlich ' + (d.alt ? d.alt + ' → ' : '') + d.kuerzel,
      verworfen: () => '„' + d.titel + '“ verworfen',
      wiederhergestellt: () => '„' + d.titel + '“ wiederhergestellt',
      reihenfolge: () => '„' + d.titel + '“ verschoben',
      plan: () => '„' + d.titel + '“: ' + d.wochen.map(w => T.kwText(w)).join(', ') + (d.wert ? ' geplant' : ' nicht mehr geplant'),
      ende: () => '„' + d.titel + '“: Endtermin ' + (d.alt ? kw(d.alt) + ' → ' : '') + kw(d.woche),
      ampel: () => '„' + d.titel + '“: ' + T.kwText(d.woche) + ' ' + ampel(d.ampel) + (d.problem ? ' – ' + d.problem : ''),
      meilenstein_neu: () => 'Meilenstein „' + d.titel + '“ in ' + kw(d.woche),
      meilenstein_geaendert: () => d.titel_alt ? 'Meilenstein „' + d.titel_alt + '“ heißt jetzt „' + d.titel + '“'
        : 'Meilenstein „' + d.titel + '“: ' + kw(d.woche_alt) + ' → ' + kw(d.woche),
      problem_geaendert: () => '„' + d.titel + '“: Problem geändert – ' + d.problem + ' → ' + d.massnahme + ' (' + d.verantwortlich + ')' +
        ' · vorher: ' + d.problem_alt + ' → ' + d.massnahme_alt + (d.verantwortlich_alt ? ' (' + d.verantwortlich_alt + ')' : ''),
      meilenstein_verworfen: () => 'Meilenstein „' + d.titel + '“ verworfen',
      meilenstein_zurueck: () => 'Meilenstein „' + d.titel + '“ wiederhergestellt',
      erledigt: () => '„' + d.titel + '“ erledigt ✓',
      nicht_erledigt: () => '„' + d.titel + '“ doch nicht erledigt',
      termin_gebucht: () => (d.alt_datum ? 'Termin umgebucht: ' + T.kurzTag(d.alt_datum) + ' ' + d.alt_uhrzeit + ' → '
        : 'Termin gebucht: ') + T.kurzTag(d.datum) + ' ' + d.uhrzeit,
      termin_storniert: () => 'Termin ' + T.kurzTag(d.datum) + ' ' + d.uhrzeit + ' abgesagt',
      termin_entfallen: () => 'Termin ' + T.kurzTag(d.datum) + ' ' + d.uhrzeit + ' entfällt: ' + d.grund,
      vorbereitung: () => 'Stand für die ' + T.besprechungName(d.woche) + ' eingetragen',
      online_angelegt: () => 'Zusatzbesprechung angelegt: ' + T.kurzTag(d.datum) + ' ' + d.uhrzeit,
      online_verschoben: () => 'Zusatzbesprechung verschoben: ' + T.kurzTag(d.alt_datum) + ' ' + d.alt_uhrzeit + ' → ' + T.kurzTag(d.datum) + ' ' + d.uhrzeit,
      online_abgesagt: () => 'Zusatzbesprechung ' + T.kurzTag(d.datum) + ' ' + d.uhrzeit + ' abgesagt',
      eintrag_neu: () => ({ frage: 'Frage', thema: 'Thema', idee: 'Idee', auftrag: 'Auftrag', absprache: 'Absprache' })[d.eintragsart] +
        ': „' + T.mdKlar(d.text) + '“' + (d.frist ? ' bis ' + d.frist.slice(8, 10) + '.' + d.frist.slice(5, 7) + '.' : ''),
      eintrag_erledigt: () => (d.eintragsart === 'auftrag' ? 'Auftrag erledigt' : 'Geklärt') + ': „' + T.mdKlar(d.text) + '“' +
        (d.durch_anfrage ? ' (Anfrage erledigt)' : ''),
      eintrag_offen: () => 'Wieder offen: „' + T.mdKlar(d.text) + '“',
      eintrag_geaendert: () => ({ frage: 'Frage', thema: 'Thema', idee: 'Idee', auftrag: 'Auftrag', absprache: 'Absprache', meilenstein: 'Meilenstein' })[d.eintragsart] +
        ' geändert: „' + T.mdKlar(d.text) + '“' + (d.text !== d.text_alt ? ' (vorher „' + T.mdKlar(d.text_alt) + '“)' : '') +
        (d.frist_alt !== undefined ? ', Frist ' + tagKurz(d.frist_alt) + ' → ' + tagKurz(d.frist) : '') +
        (d.verantwortlich_alt !== undefined ? ', verantwortlich ' + (d.verantwortlich_alt || 'Team') + ' → ' + (d.verantwortlich || 'Team') : ''),
      eintrag_haken: () => (d.an ? 'Abgehakt: „' : 'Wieder offen: „') + d.punkt + '“',
      postit_antwort: () => (d.text ? 'Antwort am Post-it' : 'Antwort am Post-it zurückgenommen') + (d.titel ? ' („' + d.titel + '“)' : '') +
        (d.text ? ': ' + T.mdKlar(d.text) : '') + (d.text_alt ? ' (vorher: ' + T.mdKlar(d.text_alt) + ')' : ''),
      eintrag_verworfen: () => 'Verworfen: „' + T.mdKlar(d.text) + '“',
      eintrag_umgewandelt: () => '„' + T.mdKlar(d.text) + '“ an der Tafel: ' + ({ idee: 'Idee', auftrag: 'Auftrag', absprache: 'Absprache' })[d.eintragsart],
      besprechung_abgeschlossen: () => T.besprechungName(d.woche) + ' abgeschlossen (' + d.ergebnisse + ' Ergebnisse)',
      besprechung_wieder_aufgenommen: () => T.besprechungName(d.woche) + ' wieder aufgenommen',
      besprechung_nachgetragen: () => 'Protokoll ' + T.besprechungName(d.woche).replace(/^Besprechung /, '') + ' nachträglich ergänzt (' + d.ergebnisse + ' Ergebnisse)',
      anfrage_neu: () => ({ rueckfrage: 'Rückfrage', ausleihe: 'Ausleihe', abnahme: 'Abnahme' })[d.anfrageart] + ': „' + d.titel + '“' +
        (d.herkunft ? ' (aus einem Post-it)' : ''),
      anfrage_status: () => '„' + d.titel + '“: ' + ({ beantwortet: 'beantwortet', bereitgelegt: 'bereitgelegt', ausgegeben: 'ausgegeben',
        zurueck: 'zurückgegeben', abgelehnt: 'abgelehnt', freigegeben: 'freigegeben', nachbessern: 'nachbessern', zurueckgezogen: 'zurückgezogen',
        neu: 'erneut angefragt' })[d.status] + (d.antwort ? ' – ' + d.antwort : ''),
      anfrage_nachricht: () => ({ rueckfrage: 'Rückfrage', ausleihe: 'Ausleihe', abnahme: 'Abnahme', bestellung: 'Bestellliste' })[d.anfrageart] +
        ' „' + d.titel + '“: ' + T.mdKlar(d.text),
      mitteilung_neu: () => ({ hinweis: 'Hinweis', frage: 'Frage an das Team', wichtig: 'Wichtig' })[d.mitteilung] + ': „' + d.titel + '“',
      mitteilung_bestaetigt: () => '„' + d.titel + '“: ' + (d.mitteilung === 'wichtig' ? 'verstanden' : 'gelesen'),
      anfrage_wieder: () => '„' + d.titel + '“ wieder geöffnet: ' + T.mdKlar(d.text),
      phase_umbenannt: () => 'Oberpunkt „' + d.alt + '“ heißt jetzt „' + d.name + '“',
      phase_neu: () => 'Neuer Oberpunkt „' + d.name + '“',
      phase_verschoben: () => 'Oberpunkt „' + d.name + '“ an Stelle ' + d.pos + ' verschoben',
      phase_entfernt: () => 'Oberpunkt „' + d.name + '“ entfernt' + (d.anzahl ? ' (' + d.anzahl + ' Tätigkeiten nach „' + d.ziel + '“)' : ''),
      phasen_standard: () => 'Oberpunkte auf den Standard zurückgesetzt',
      oberpunkte_team: () => d.erlaubt ? 'Team darf die Oberpunkte ändern' : 'Oberpunkte für das Team gesperrt',
      hilfe_gerufen: () => 'Hilfe gerufen' + (d.name ? ' (' + d.name + ')' : ''),
      hilfe_zurueck: () => 'Hilfe-Meldung zurückgezogen',
      hilfe_erledigt: () => 'Hilfe-Meldung erledigt',
      sonderfenster: () => 'Sonderfenster für die Bestellliste bis ' + d.bis.slice(8, 10) + '.' + d.bis.slice(5, 7) + '., ' + d.bis.slice(11, 16),
      position_neu: () => 'Bestellliste: ' + d.menge + '× „' + d.artikel + '“' + (d.uebernommen ? ' (übernommen)' : ''),
      position_geaendert: () => 'Bestellliste: „' + d.artikel + '“ geändert',
      position_gestrichen: () => 'Bestellliste: „' + d.artikel + '“ gestrichen',
      position_zurueck: () => 'Bestellliste: „' + d.artikel + '“ wieder aufgenommen',
      liste_eingereicht: () => 'Bestellliste eingereicht (' + d.positionen + ' Positionen)',
      position_entschieden: () => '„' + d.artikel + '“: ' + ({ bestellen: 'wird bestellt', lager: 'aus dem SchulLager', firma: 'über die Firma',
        ersetzen: d.ersatz ? 'ersetzt durch ' + d.ersatz : 'Ersatz gesucht', ablehnen: 'abgelehnt' })[d.entscheidung] + (d.kommentar ? ' – ' + d.kommentar : ''),
      position_status: () => '„' + d.artikel + '“: ' + (d.status || 'Status zurückgesetzt'),
      firma_zugesagt: () => '„' + d.artikel + '“: ' + d.name + ' besorgt es über die Firma',
      firma_nein: () => '„' + d.artikel + '“: über die Firma nicht möglich',
      firma_besorgt: () => '„' + d.artikel + '“: über die Firma besorgt und mitgebracht',
      firma_nicht_besorgt: () => '„' + d.artikel + '“: Haken „besorgt“ zurückgenommen',
      foto_neu: () => 'Foto' + (d.titel ? ': „' + d.titel + '“' : ' hochgeladen'),
      foto_verworfen: () => 'Foto entfernt' + (d.titel ? ': „' + d.titel + '“' : ''),
      mindmap: () => 'Mindmap hochgeladen: ' + d.titel,
      lastenheft_neu: () => 'Lastenheft Version ' + d.version + ' hochgeladen: „' + d.titel + '“',
      lastenheft_umbenannt: () => 'Lastenheft Version ' + d.version + ' umbenannt: „' + d.alt + '“ → „' + d.titel + '“',
      lastenheft_geloescht: () => 'Lastenheft Version ' + d.version + ' gelöscht: „' + d.titel + '“',
      lastenheft_zurueck: () => 'Lastenheft Version ' + d.version + ' zurückgeholt: „' + d.titel + '“',
      dokument_neu: () => 'Dokument bereitgestellt: „' + d.titel + '“',
      dokument_entfernt: () => 'Dokument entfernt: „' + d.titel + '“',
      warnung_erledigt: () => 'Warnung als erledigt markiert: ' + d.text,
      version: () => (d.versionsart === 'basisplan' ? 'Basisplan festgelegt' : 'Version gespeichert') + ': ' + d.name,
    };
    try { return (texte[e.art] || (() => e.art))(); } catch (f) { return e.art; }
  },

  // Warnungen und Hinweise als Banner (stufe 'warnung' rot, 'hinweis' blau)
  // erledigen(w) (nur Lehrkraft): Warnungen der Woche mit schluessel bekommen rechts einen Knopf "Erledigt"
  warnungen(liste, erledigen) {
    if (!liste || !liste.length) return null;
    return T.el('div', { class: 'warnungen' }, liste.map(w =>
      T.el('div', { class: 'banner' + (w.stufe !== 'hinweis' ? ' warnung' : '') + (erledigen && w.schluessel ? ' mit-knopf' : '') },
        T.el('span', {}, w.stufe !== 'hinweis' ? '⚠ ' : '', w.text),
        erledigen && w.schluessel ? T.el('button', { type: 'button', class: 'klein banner-erledigt',
          title: 'Warnung ausblenden – für alle Lehrkräfte und das Team', onclick: ev => { ev.currentTarget.disabled = true; erledigen(w); } },
        '✓ Erledigt') : null)));
  },

  werText(e) { return e.wer_art === 'team' ? 'Team' : e.wer_art === 'system' ? 'System' : e.wer.toUpperCase(); },

  async kopieren(text) {
    try { await navigator.clipboard.writeText(text); T.meldung('Kopiert.'); }
    catch (e) { T.meldung('Kopieren ging nicht. Bitte den Text markieren und mit Strg+C kopieren.', true); }
  },
};
